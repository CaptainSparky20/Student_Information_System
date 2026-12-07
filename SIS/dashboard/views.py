from decimal import Decimal

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db.models import Q
from django.http import HttpResponseForbidden
from django.shortcuts import render, redirect, get_object_or_404
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from accounts.models import CustomUser
from core.forms import ParentForm
from core.models import (
    Announcement,
    Course,
    ClassGroup,
    Enrollment,
    Attendance,
    Grade,
    Student,
    Lecturer,
    Parent,
    StudentAchievement,
    DisciplinaryAction,
    StudentFeePlan,
)
from core.utils import paginate_queryset
from notifications.models import Notification


def _visible_announcements_for_user(user):
    base_qs = Announcement.objects.select_related("author", "class_group")
    if user.role == CustomUser.Role.ADMIN or user.is_superuser:
        return base_qs.order_by("-is_pinned", "-created_at", "-id")
    if user.role == CustomUser.Role.LECTURER:
        return (
            base_qs.filter(
                Q(audience__in=[Announcement.Audience.ALL, Announcement.Audience.LECTURERS])
                | Q(audience=Announcement.Audience.CLASS_GROUP, class_group__lecturers__user=user)
                | Q(author=user)
            )
            .distinct()
            .order_by("-is_pinned", "-created_at", "-id")
        )
    return (
        base_qs.filter(
            Q(audience__in=[Announcement.Audience.ALL, Announcement.Audience.STUDENTS])
            | Q(audience=Announcement.Audience.CLASS_GROUP, class_group__enrollment__student__user=user)
        )
        .distinct()
        .order_by("-is_pinned", "-created_at", "-id")
    )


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
        'assigned_students': [],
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
        'fee_balance': Decimal('0.00'),
        'fee_plans_count': 0,
        'current_gpa': None,
        "profile_url_name": "dashboard:profile",

        # shared announcements
        'recent_announcements': list(_visible_announcements_for_user(user)[:3]),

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
        assigned_students_map = {}
        for enr in enrollments:
            enrollments_by_cg.setdefault(enr.class_group_id, []).append(enr)
            stu_user = enr.student.user
            if stu_user.email not in assigned_students_map:
                assigned_students_map[stu_user.email] = {
                    'email': stu_user.email,
                    'full_name': stu_user.get_full_name() or stu_user.email,
                }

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
        assigned_students = sorted(assigned_students_map.values(), key=lambda s: s['full_name'].lower())

        context.update({
            'lecturer': lecturer,
            'classes_data': classes_data,
            'assigned_students': assigned_students,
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

        active_plans = list(
            StudentFeePlan.objects
            .filter(student=student)
            .exclude(status=StudentFeePlan.Status.CANCELLED)
            .prefetch_related('installments')
        )
        fee_balance = Decimal('0.00')
        for plan in active_plans:
            insts = list(plan.installments.all())
            if insts:
                fee_balance += sum((i.amount for i in insts if not i.is_paid), Decimal('0.00'))
            else:
                fee_balance += plan.total_amount

        student_grades = list(
            Grade.objects.filter(student=student).select_related("assessment__subject")
        )
        transcript = Grade.summarize_transcript(student_grades)

        context.update({
            'subjects_count': subjects_count,
            'attendance_streak': streak,
            'enrollments': enrollments_list,
            'achievements': achievements_qs,
            'disciplinary_actions': disciplinary_qs,
            'fee_balance': fee_balance,
            'fee_plans_count': len(active_plans),
            'current_gpa': transcript['gpa'],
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

    raw_next = (request.POST.get("next") or request.GET.get("next") or "").strip()
    next_url = (
        raw_next
        if raw_next and url_has_allowed_host_and_scheme(raw_next, allowed_hosts={request.get_host()}, require_https=request.is_secure())
        else ""
    )

    if request.method == "POST":
        form = ParentForm(request.POST, request.FILES, instance=parent)
        if form.is_valid():
            form.save()
            messages.success(request, "Guardian profile updated successfully.")
            return redirect(next_url or 'dashboard:profile')
    else:
        form = ParentForm(instance=parent)
    return render(request, "dashboard/parent_profile_update.html", {
        "form": form,
        "parent": parent,
        "next_url": next_url,
    })


# ========== Announcements / Noticeboard Views ==========

@login_required
def announcement_list(request):
    announcements = _visible_announcements_for_user(request.user)
    page_obj = paginate_queryset(request, announcements)
    can_post = request.user.role in (CustomUser.Role.ADMIN, CustomUser.Role.LECTURER) or request.user.is_superuser
    return render(request, "dashboard/announcements.html", {
        "announcements": page_obj,
        "page_obj": page_obj,
        "can_post": can_post,
    })


@login_required
def announcement_create(request):
    from .forms import AnnouncementForm

    user = request.user
    is_admin = user.role == CustomUser.Role.ADMIN or user.is_superuser
    is_lecturer = user.role == CustomUser.Role.LECTURER
    if not (is_admin or is_lecturer):
        return HttpResponseForbidden("You are not authorized to post announcements.")

    allowed_cgs = None
    if is_lecturer and not is_admin:
        lecturer = get_object_or_404(Lecturer, user=user)
        allowed_cgs = ClassGroup.objects.filter(lecturers=lecturer).select_related("course").order_by("course__code", "name").distinct()

    if request.method == "POST":
        form = AnnouncementForm(request.POST, user=user, allowed_classgroups=allowed_cgs)
        if form.is_valid():
            ann = form.save(commit=False)
            ann.author = user
            if is_lecturer and not is_admin:
                ann.audience = Announcement.Audience.CLASS_GROUP
                ann.is_pinned = False
                if not ann.class_group_id or not allowed_cgs.filter(pk=ann.class_group_id).exists():
                    return HttpResponseForbidden("You can only post announcements to your assigned class groups.")
            ann.save()
            sent = 0
            if form.cleaned_data.get("send_notifications"):
                sent = ann.notify_recipients()
            if sent:
                messages.success(request, f"Announcement published and {sent} notification{'s' if sent != 1 else ''} sent.")
            else:
                messages.success(request, "Announcement published.")
            return redirect("dashboard:announcements")
    else:
        form = AnnouncementForm(user=user, allowed_classgroups=allowed_cgs)

    return render(request, "dashboard/announcement_form.html", {
        "form": form,
        "is_lecturer_only": is_lecturer and not is_admin,
    })


@require_POST
@login_required
def announcement_delete(request, pk):
    ann = get_object_or_404(Announcement, pk=pk)
    is_admin = request.user.role == CustomUser.Role.ADMIN or request.user.is_superuser
    if not is_admin and ann.author_id != request.user.id:
        return HttpResponseForbidden("You are not authorized to delete this announcement.")
    ann.delete()
    messages.success(request, "Announcement deleted.")
    return redirect("dashboard:announcements")
