from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import HttpResponseForbidden
from django.shortcuts import render, redirect, get_object_or_404
from django.utils import timezone

from accounts.models import CustomUser
from core.forms import ParentForm
from core.models import (
    Course,
    ClassGroup,
    Enrollment,
    Attendance,
    Student,
    Lecturer,
    Parent,
    StudentAchievement,
    DisciplinaryAction,
)
from notifications.models import Notification


@login_required
def unified_dashboard(request):
    user = request.user

    # -------- Safe defaults used by dashboard.html for ALL roles --------
    context = {
        # admin defaults
        'total_lecturers': 0,
        'total_students': 0,
        'total_courses': 0,
        'total_users': 0,

        # lecturer defaults
        'lecturer': None,
        'classes_data': [],
        'notifications': [],
        'notifications_unread_count': 0,
        'average_attendance': 0,
        'todays_attendance_count': 0,

        # student defaults
        'subjects_count': 0,
        'attendance_streak': 0,
        'enrollments': [],
        'achievements': [],
        'disciplinary_actions': [],
        "profile_url_name": "dashboard:profile",

        # role switch for the template
        'dashboard_mode': None,
    }

    # ---------------- Admin ----------------
    if user.role == CustomUser.Role.ADMIN:
        context.update({
            'total_lecturers': CustomUser.objects.filter(role=CustomUser.Role.LECTURER).count(),
            'total_students': CustomUser.objects.filter(role=CustomUser.Role.STUDENT).count(),
            'total_courses': Course.objects.count(),
            'total_users': CustomUser.objects.count(),
            'dashboard_mode': 'admin',
        })

    # ---------------- Lecturer ----------------
    elif user.role == CustomUser.Role.LECTURER:
        lecturer = Lecturer.objects.filter(user=user).select_related('user__department').first()
        if not lecturer:
            messages.error(request, "Lecturer profile missing. Please contact admin.")
            return redirect('accounts:login')

        classgroups = ClassGroup.objects.filter(lecturers=lecturer).select_related('course')
        enrollments = (
            Enrollment.objects
            .filter(class_group__in=classgroups)
            .select_related('student__user', 'class_group')
            .prefetch_related('attendance_set')
        )

        today = timezone.localdate()
        todays_attendance_count = (
            Attendance.objects
            .filter(enrollment__in=enrollments, date=today)
            .values('enrollment__student').distinct().count()
        )

        enrollments_by_cg = {}
        for enr in enrollments:
            enrollments_by_cg.setdefault(enr.class_group_id, []).append(enr)

        classes_data, total_students, attendance_values = [], 0, []
        for cg in classgroups:
            students_info = []
            for enrollment in enrollments_by_cg.get(cg.id, []):
                student = enrollment.student
                summary = Attendance.summarize(enrollment.attendance_set.all(), digits=1)
                pct = summary['percentage'] if summary['percentage'] is not None else 0.0
                students_info.append({
                    'student': student,
                    'email': student.user.email,
                    'full_name': student.user.get_full_name(),
                    'date_enrolled': enrollment.date_enrolled,
                    'attendance_percentage': pct,
                    'enrollment': enrollment,
                })
                attendance_values.append(pct)

            total_students += len(students_info)
            classes_data.append({'classgroup': cg, 'students_info': students_info})

        avg_att = round(sum(attendance_values) / len(attendance_values), 1) if attendance_values else 0

        notifications = Notification.objects.filter(recipient=user, is_read=False)
        unread = notifications.count()

        context.update({
            'lecturer': lecturer,
            'classes_data': classes_data,
            'notifications': notifications,
            'notifications_unread_count': unread,
            'total_students': total_students,
            'average_attendance': avg_att,
            'todays_attendance_count': todays_attendance_count,
            'dashboard_mode': 'lecturer',
        })

    # ---------------- Student ----------------
    elif user.role == CustomUser.Role.STUDENT:
        try:
            student = Student.objects.select_related("user").get(user=user)
            student.latest_activity = timezone.now()
            student.save(update_fields=['latest_activity'])
        except Student.DoesNotExist:
            messages.error(request, "Student profile missing. Please contact admin.")
            return redirect('accounts:login')

        enrollments_qs = list(
            Enrollment.objects
            .filter(student=student)
            .select_related('class_group__course', 'class_group__department')
            .prefetch_related('class_group__lecturers__user', 'attendance_set')
            .order_by('-date_enrolled', '-id')
        )
        student.prefetched_enrollments = enrollments_qs

        enrollments_list = []
        for enrollment in enrollments_qs:
            summary = Attendance.summarize(enrollment.attendance_set.all(), digits=1)
            pct = summary['percentage'] if summary['percentage'] is not None else 0.0
            enrollments_list.append({
                'class_group': enrollment.class_group,
                'attendance_percentage': pct,
                'enrollment': enrollment,
            })

        primary_cg = student.class_group
        subjects_count = (
            primary_cg.course.subjects.count()
            if primary_cg and primary_cg.course_id
            else 0
        )

        streak = 0
        for status in (
            Attendance.objects
            .filter(enrollment__student=student)
            .order_by("-date", "-session")
            .values_list("status", flat=True)
        ):
            if status in Attendance.ATTENDED_STATUSES:
                streak += 1
            else:
                break

        achievements_qs = StudentAchievement.objects.filter(student=student).order_by("-date_awarded")
        disciplinary_qs = DisciplinaryAction.objects.filter(student=student).order_by('-date')

        context.update({
            'subjects_count': subjects_count,
            'attendance_streak': streak,
            'enrollments': enrollments_list,
            'achievements': achievements_qs,
            'disciplinary_actions': disciplinary_qs,
            'dashboard_mode': 'student',
        })

    else:
        messages.error(request, "Your account role isn’t recognized.")
        return redirect('accounts:login')

    return render(request, "dashboard/dashboard.html", context)


# ========== Unified Profile View ==========

@login_required
def profile_view(request):
    user = request.user
    context = {
        "profile_url_name": "dashboard:profile",
    }

    if user.role == user.Role.STUDENT:
        student = (
            Student.objects.select_related('user')
            .prefetch_related('parents', 'enrollment_set__class_group')
            .filter(user=user)
            .first()
        )
        context['student'] = student

    elif user.role == user.Role.LECTURER:
        lecturer = Lecturer.objects.select_related('user__department').filter(user=user).first()
        context['lecturer'] = lecturer

    return render(request, "dashboard/profile.html", context)


# ========== Unified Profile Update View ==========

@login_required
def profile_update(request):
    user = request.user
    lecturer = None
    student = None
    student_extra_form = None

    if user.role == CustomUser.Role.ADMIN:
        from .forms import AdminProfileForm
        form_class = AdminProfileForm
    elif user.role == CustomUser.Role.LECTURER:
        from .forms import LecturerProfileUpdateForm
        form_class = LecturerProfileUpdateForm
        lecturer = Lecturer.objects.select_related('user__department').filter(user=user).first()
    else:
        from .forms import StudentProfileUpdateForm, StudentExtraProfileForm
        form_class = StudentProfileUpdateForm
        student = Student.objects.select_related('user').prefetch_related('parents').filter(user=user).first()

    if request.method == 'POST':
        form = form_class(request.POST, request.FILES, instance=user)
        extra_valid = True
        if student is not None:
            from .forms import StudentExtraProfileForm
            student_extra_form = StudentExtraProfileForm(request.POST, instance=student)
            extra_valid = student_extra_form.is_valid()

        if form.is_valid() and extra_valid:
            form.save()
            if student_extra_form is not None:
                student_extra_form.save()
            if request.POST.get('remove_profile_picture') == "1" and user.profile_picture:
                user.profile_picture.delete(save=False)
                user.profile_picture = None
                user.save(update_fields=['profile_picture'])

            messages.success(request, "Profile updated successfully.")
            return redirect('dashboard:profile')
        else:
            messages.error(request, "Please correct the errors below.")
    else:
        form = form_class(instance=user)
        if student is not None:
            from .forms import StudentExtraProfileForm
            student_extra_form = StudentExtraProfileForm(instance=student)

    context = {
        "profile_url_name": "dashboard:profile",
        "form": form,
        "student_extra_form": student_extra_form,
        "lecturer": lecturer,
        "student": student,
    }
    return render(request, "dashboard/profile_update.html", context)


# ========== Parent Update View ==========

@login_required
def parent_update(request, pk):
    parent = get_object_or_404(Parent, pk=pk)
    allowed = request.user.is_superuser or request.user.role == CustomUser.Role.ADMIN
    if not allowed and request.user.role == CustomUser.Role.LECTURER:
        lecturer = Lecturer.objects.filter(user=request.user).first()
        if lecturer is not None:
            allowed = parent.children.filter(enrollment__class_group__lecturers=lecturer).exists()
    if not allowed:
        return HttpResponseForbidden("You are not allowed to edit this guardian.")

    if request.method == "POST":
        form = ParentForm(request.POST, request.FILES, instance=parent)
        if form.is_valid():
            form.save()
            messages.success(request, "Guardian profile updated successfully.")
            return redirect('dashboard:profile')
    else:
        form = ParentForm(instance=parent)
    return render(request, "dashboard/parent_profile_update.html", {"form": form, "parent": parent})
