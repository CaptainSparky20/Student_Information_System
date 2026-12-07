import csv
import re
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation

from django.contrib import messages
from django.db import transaction
from django.db.models import Avg, Count, Q, Prefetch
from django.http import HttpResponse, HttpResponseForbidden
from django.shortcuts import render, redirect, get_object_or_404
from django.utils import timezone
from django.utils.dateparse import parse_date
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from accounts.decorators import role_required
from accounts.models import CustomUser
from core.forms import ParentForm
from core.models import (
    Assessment,
    Lecturer,
    ClassGroup,
    Enrollment,
    Attendance,
    Grade,
    Student,
    StudentAchievement,
    DisciplinaryAction,
    Parent,
    TimetableSlot,
)
from core.utils import csv_safe_row, paginate_queryset
from notifications.models import Notification
from .forms import (
    AssessmentForm,
    AttendanceForm,
    MessageForm,
    AttendanceHistoryFilterForm,
    DisciplinaryActionForm,
    StudentAchievementForm,
)


# ==============================================================
# AUTHORIZATION & PARSING HELPERS
# ==============================================================

def _parse_int(value):
    try:
        return int(value) if value not in (None, "") else None
    except (TypeError, ValueError):
        return None


def _get_lecturer_or_404(request):
    return get_object_or_404(Lecturer, user=request.user)


def _lecturer_can_access_student(lecturer, student) -> bool:
    return Enrollment.objects.filter(student=student, class_group__lecturers=lecturer).exists()


def _get_assigned_classgroup_or_403(lecturer, classgroup_id):
    classgroup = get_object_or_404(ClassGroup.objects.select_related("course", "department"), pk=classgroup_id)
    if not classgroup.lecturers.filter(pk=lecturer.pk).exists():
        return None
    return classgroup


# ==============================================================
# CLASS GROUP STUDENT LIST
# ==============================================================

@role_required(CustomUser.Role.LECTURER)
def classgroup_student_list(request, classgroup_id):
    lecturer = _get_lecturer_or_404(request)
    classgroup = _get_assigned_classgroup_or_403(lecturer, classgroup_id)
    if classgroup is None:
        return HttpResponseForbidden("You are not authorized to view this class group.")

    enrollments = (
        Enrollment.objects.filter(class_group=classgroup)
        .select_related('student__user')
        .prefetch_related('student__enrollment_set__class_group')
        .order_by('student__user__full_name', 'student__user__id')
    )

    q = request.GET.get("q", "").strip()
    if q:
        enrollments = enrollments.filter(
            Q(student__user__full_name__icontains=q) |
            Q(student__user__email__icontains=q)
        )
    page_obj = paginate_queryset(request, enrollments)
    students = [enrollment.student for enrollment in page_obj]

    return render(request, 'lecturer/student_list.html', {
        'classgroup': classgroup,
        'students': students,
        'page_obj': page_obj,
    })


# ==============================================================
# ATTENDANCE VIEWS (BULK & INDIVIDUAL)
# ==============================================================

@role_required(CustomUser.Role.LECTURER)
def take_attendance(request):
    """
    Take bulk attendance for a lecturer's assigned class group (by classgroup/date/session).
    """
    lecturer = _get_lecturer_or_404(request)
    classgroups = (
        ClassGroup.objects.filter(lecturers=lecturer)
        .select_related("course")
        .order_by("course__name", "name")
        .distinct()
    )
    if not classgroups.exists():
        messages.warning(request, "No class found for you.")
        return render(request, "lecturer/take_attendance.html", {"classgroups": classgroups})

    requested_cg_id = _parse_int(request.POST.get("classgroup") or request.GET.get("classgroup"))
    if requested_cg_id is not None:
        classgroup = classgroups.filter(pk=requested_cg_id).first()
        if classgroup is None:
            return HttpResponseForbidden("You are not authorized to take attendance for this class group.")
    else:
        classgroup = classgroups.first()

    course = classgroup.course
    today = timezone.localdate()
    selected_date = (
        request.POST.get("date")
        or request.GET.get("date")
        or today.isoformat()
    )
    try:
        selected_date_obj = datetime.strptime(selected_date, "%Y-%m-%d").date()
    except (TypeError, ValueError):
        selected_date_obj = today

    session_list = ["morning", "evening"]
    selected_session = (
        request.POST.get("session")
        or request.GET.get("session")
        or session_list[0]
    )
    if selected_session not in session_list:
        selected_session = session_list[0]

    enrollments = list(
        Enrollment.objects.filter(class_group=classgroup)
        .select_related("student__user")
        .order_by("student__user__full_name", "student__user__id")
    )
    attendance_qs = Attendance.objects.filter(
        enrollment__in=enrollments,
        date=selected_date_obj,
        session=selected_session,
    )
    att_map = {att.enrollment_id: att for att in attendance_qs}
    for enroll in enrollments:
        att = att_map.get(enroll.id)
        enroll.attendance_selected_date = att.status if att else None
        enroll.remarks = att.description if att else ""

    statuses = ["present", "late", "excused", "absent"]

    if request.method == "POST" and "save_attendance" in request.POST:
        updated = 0
        for enrollment in enrollments:
            status = request.POST.get(f"status_{enrollment.id}")
            remarks = request.POST.get(f"remarks_{enrollment.id}", "")
            if status in statuses:
                Attendance.objects.update_or_create(
                    enrollment=enrollment,
                    date=selected_date_obj,
                    session=selected_session,
                    defaults={"status": status, "description": remarks},
                )
                updated += 1
        messages.success(
            request,
            f"Attendance saved for {updated} students ({selected_session.capitalize()} session).",
        )
        return redirect(
            f"{request.path}?classgroup={classgroup.id}&date={selected_date_obj}&session={selected_session}"
        )

    context = {
        "course": course,
        "classgroup": classgroup,
        "classgroups": classgroups,
        "enrollments": enrollments,
        "today": today.isoformat(),
        "selected_date": selected_date_obj.isoformat(),
        "selected_session": selected_session,
        "session_list": session_list,
        "statuses": statuses,
    }
    return render(request, "lecturer/take_attendance.html", context)


@require_POST
@role_required(CustomUser.Role.LECTURER)
def mark_attendance(request):
    """
    Mark attendance (single submission).
    """
    lecturer = _get_lecturer_or_404(request)
    attendance_form = AttendanceForm(request.POST)
    if attendance_form.is_valid():
        enrollment = attendance_form.cleaned_data['enrollment']
        if not enrollment.class_group.lecturers.filter(pk=lecturer.pk).exists():
            return HttpResponseForbidden("You are not authorized to mark attendance for this student.")
        date_value = attendance_form.cleaned_data['date']
        session_value = attendance_form.cleaned_data['session']
        status = attendance_form.cleaned_data['status']
        remarks = attendance_form.cleaned_data.get('remarks', '')
        Attendance.objects.update_or_create(
            enrollment=enrollment,
            date=date_value,
            session=session_value,
            defaults={'status': status, 'description': remarks},
        )
        messages.success(request, f"Attendance updated for {enrollment.student.user.get_full_name()} on {date_value}.")
    else:
        messages.error(request, "Please correct the errors in the attendance form.")
    return redirect('dashboard:main_dashboard')


@role_required(CustomUser.Role.LECTURER)
def mark_individual_attendance(request, enrollment_id):
    """
    Mark individual student's attendance.
    """
    lecturer = _get_lecturer_or_404(request)
    enrollment = get_object_or_404(Enrollment.objects.select_related('student__user', 'class_group'), id=enrollment_id)
    if not enrollment.class_group.lecturers.filter(pk=lecturer.pk).exists():
        return HttpResponseForbidden("You are not authorized to mark attendance for this student.")

    if request.method == 'POST':
        form = AttendanceForm(request.POST)
        if form.is_valid():
            date_value = form.cleaned_data['date']
            session_value = form.cleaned_data['session']
            status = form.cleaned_data['status']
            remarks = form.cleaned_data.get('remarks', '')
            Attendance.objects.update_or_create(
                enrollment=enrollment,
                date=date_value,
                session=session_value,
                defaults={'status': status, 'description': remarks},
            )
            messages.success(request, f"Attendance recorded for {enrollment.student.user.get_full_name()} on {date_value}.")
            return redirect('lecturer:attendance_list')
    else:
        form = AttendanceForm(initial={'enrollment': enrollment, 'date': timezone.localdate(), 'session': 'morning'})

    return render(request, 'lecturer/mark_attendance.html', {
        'form': form,
        'enrollment': enrollment,
    })


# ==============================================================
# ATTENDANCE HISTORY (PAST ATTENDANCE VIEWS)
# ==============================================================

@role_required(CustomUser.Role.LECTURER)
def class_attendance(request, classgroup_id):
    lecturer = _get_lecturer_or_404(request)
    classgroup = _get_assigned_classgroup_or_403(lecturer, classgroup_id)
    if classgroup is None:
        return HttpResponseForbidden("You are not authorized to view attendance for this class group.")

    enrollments = (
        Enrollment.objects.filter(class_group=classgroup)
        .select_related('student__user')
        .prefetch_related('attendance_set')
    )

    # Build a list of enrollments with standardized attendance counts and percentage
    enrollments_with_percent = []
    for enrollment in enrollments:
        summary = Attendance.summarize(enrollment.attendance_set.all(), digits=1)
        enrollments_with_percent.append({
            'enrollment': enrollment,
            'user': enrollment.student.user,
            'email': enrollment.student.user.email,
            'present_count': summary['attended'],
            'absent_count': summary['absent'],
            'total_attendance': summary['total'],
            'attendance_percentage': summary['percentage'],
        })

    return render(request, 'lecturer/class_attendance.html', {
        'classgroup': classgroup,
        'enrollments': enrollments_with_percent,
    })


@role_required(CustomUser.Role.LECTURER)
def attendance_history(request):
    lecturer = _get_lecturer_or_404(request)

    classgroups = (
        ClassGroup.objects
        .filter(lecturers=lecturer)
        .select_related("course")
        .order_by("course__name", "name")
        .distinct()
    )

    period_list = ["day", "week", "month"]
    selected_period = request.GET.get("period", "day")
    if selected_period not in period_list:
        selected_period = "day"

    classgroup_id = _parse_int(request.GET.get("classgroup"))
    selected_date = parse_date(request.GET.get("date") or "") or timezone.localdate()

    if classgroup_id is None and classgroups.exists():
        classgroup_id = classgroups.first().id

    selected_classgroup = classgroups.filter(id=classgroup_id).first() if classgroup_id is not None else None

    attendance_list, days_range = None, []

    form = AttendanceHistoryFilterForm(
        initial={"class_group": classgroup_id or "", "date": selected_date},
        classgroups=classgroups,
    )

    if selected_classgroup:
        enrollments = (
            Enrollment.objects
            .filter(class_group=selected_classgroup)
            .select_related("student__user", "class_group")
            .order_by("student__user__full_name", "student__user__id")
        )

        if selected_period == "day":
            days_range = [selected_date]
        elif selected_period == "week":
            start = selected_date - timedelta(days=selected_date.weekday())
            days_range = [start + timedelta(days=i) for i in range(7)]
        else:  # month
            m1 = selected_date.replace(day=1)
            m2 = (
                m1.replace(year=m1.year + 1, month=1) if m1.month == 12
                else m1.replace(month=m1.month + 1)
            )
            days_range = [m1 + timedelta(days=i) for i in range((m2 - m1).days)]

        if days_range:
            records = (
                Attendance.objects
                .filter(enrollment__in=enrollments, date__range=[days_range[0], days_range[-1]])
                .select_related("enrollment__student__user")
                .only("enrollment_id", "date", "session", "status")
            )
            att = {(r.enrollment_id, r.date, r.session): r.status for r in records}

            attendance_list = []
            for e in enrollments:
                row, present, absent, late, excused, total = [], 0, 0, 0, 0, 0
                for d in days_range:
                    m = att.get((e.id, d, "morning"), "not marked")
                    v = att.get((e.id, d, "evening"), "not marked")
                    for s in (m, v):
                        if s in ("present", "absent", "late", "excused"):
                            total += 1
                        if s == "present":
                            present += 1
                        elif s == "absent":
                            absent += 1
                        elif s == "late":
                            late += 1
                        elif s == "excused":
                            excused += 1
                    row.append({"date": d, "morning": m, "evening": v})
                attended = present + late + excused
                pct = Attendance.calculate_percentage(attended, total, digits=1)
                attendance_list.append({
                    "student": e.student,
                    "statuses": row,
                    "present_count": present,
                    "absent_count": absent,
                    "late_count": late,
                    "excused_count": excused,
                    "total_marked": total,
                    "attendance_percentage": pct,
                })

    context = {
        "form": form,
        "classgroups": classgroups,
        "selected_classgroup": selected_classgroup,
        "attendance_list": attendance_list,
        "selected_date": selected_date,
        "selected_period": selected_period,
        "period_list": period_list,
        "days_range": days_range,
    }
    return render(request, "lecturer/attendance_history.html", context)


# ==============================================================
# STUDENT & ACHIEVEMENT / DISCIPLINARY RECORD VIEWS
# ==============================================================

@role_required(CustomUser.Role.LECTURER)
def student_achievements(request, student_id):
    """
    List and add achievements for an assigned student.
    """
    lecturer = _get_lecturer_or_404(request)
    student = get_object_or_404(Student.objects.select_related("user"), id=student_id)
    if not _lecturer_can_access_student(lecturer, student):
        return HttpResponseForbidden("You are not authorized to manage this student.")

    achievements = student.achievements.order_by('-date_awarded')

    if request.method == "POST":
        form = StudentAchievementForm(request.POST)
        if form.is_valid():
            achievement = form.save(commit=False)
            achievement.student = student
            achievement.save()
            messages.success(request, "Achievement added successfully.")
            return redirect('lecturer:student_achievements', student_id=student.id)
    else:
        form = StudentAchievementForm()

    return render(request, 'lecturer/add_student_achievements.html', {
        'student': student,
        'achievements': achievements,
        'form': form,
    })


@role_required(CustomUser.Role.LECTURER)
def edit_student_achievement(request, student_id, achievement_id):
    lecturer = _get_lecturer_or_404(request)
    student = get_object_or_404(Student.objects.select_related("user"), id=student_id)
    if not _lecturer_can_access_student(lecturer, student):
        return HttpResponseForbidden("You are not authorized to manage this student.")

    achievement = get_object_or_404(StudentAchievement, pk=achievement_id, student=student)
    if request.method == "POST":
        form = StudentAchievementForm(request.POST, instance=achievement)
        if form.is_valid():
            form.save()
            messages.success(request, "Achievement updated successfully.")
            return redirect('lecturer:student_achievements', student_id=student.id)
    else:
        form = StudentAchievementForm(instance=achievement)

    return render(request, 'lecturer/edit_student_achievement.html', {
        'student': student,
        'achievement': achievement,
        'form': form,
    })


@require_POST
@role_required(CustomUser.Role.LECTURER)
def delete_student_achievement(request, student_id, achievement_id):
    lecturer = _get_lecturer_or_404(request)
    student = get_object_or_404(Student.objects.select_related("user"), id=student_id)
    if not _lecturer_can_access_student(lecturer, student):
        return HttpResponseForbidden("You are not authorized to manage this student.")

    achievement = get_object_or_404(StudentAchievement, pk=achievement_id, student=student)
    achievement.delete()
    messages.success(request, "Achievement deleted.")
    return redirect('lecturer:student_achievements', student_id=student.id)


@role_required(CustomUser.Role.LECTURER)
def student_disciplinary_actions(request, student_id):
    """
    List disciplinary actions for an assigned student.
    """
    lecturer = _get_lecturer_or_404(request)
    student = get_object_or_404(Student.objects.select_related("user"), id=student_id)
    if not _lecturer_can_access_student(lecturer, student):
        return HttpResponseForbidden("You are not authorized to view this student.")

    disciplinary_actions = DisciplinaryAction.objects.filter(student=student).order_by('-date')
    return render(request, 'lecturer/student_disciplinary_actions.html', {
        'student': student,
        'disciplinary_actions': disciplinary_actions,
    })


@role_required(CustomUser.Role.LECTURER)
def take_disciplinary_action(request, student_id):
    lecturer = _get_lecturer_or_404(request)
    student = get_object_or_404(Student.objects.select_related("user"), id=student_id)
    if not _lecturer_can_access_student(lecturer, student):
        return HttpResponseForbidden("You are not authorized to manage this student.")

    if request.method == "POST":
        form = DisciplinaryActionForm(request.POST)
        if form.is_valid():
            action = form.save(commit=False)
            action.student = student
            action.save()
            messages.success(request, "Disciplinary action recorded successfully.")
            return redirect('lecturer:student_disciplinary_actions', student_id=student.id)
    else:
        form = DisciplinaryActionForm()

    return render(request, "lecturer/take_disciplinary_action.html", {
        "student": student,
        "form": form,
    })


@role_required(CustomUser.Role.LECTURER)
def edit_disciplinary_action(request, student_id, action_id):
    lecturer = _get_lecturer_or_404(request)
    student = get_object_or_404(Student.objects.select_related("user"), id=student_id)
    if not _lecturer_can_access_student(lecturer, student):
        return HttpResponseForbidden("You are not authorized to manage this student.")

    action = get_object_or_404(DisciplinaryAction, pk=action_id, student=student)
    if request.method == "POST":
        form = DisciplinaryActionForm(request.POST, instance=action)
        if form.is_valid():
            form.save()
            messages.success(request, "Disciplinary action updated successfully.")
            return redirect('lecturer:student_disciplinary_actions', student_id=student.id)
    else:
        form = DisciplinaryActionForm(instance=action)

    return render(request, "lecturer/edit_disciplinary_action.html", {
        "student": student,
        "action": action,
        "form": form,
    })


@require_POST
@role_required(CustomUser.Role.LECTURER)
def delete_disciplinary_action(request, student_id, action_id):
    lecturer = _get_lecturer_or_404(request)
    student = get_object_or_404(Student.objects.select_related("user"), id=student_id)
    if not _lecturer_can_access_student(lecturer, student):
        return HttpResponseForbidden("You are not authorized to manage this student.")

    action = get_object_or_404(DisciplinaryAction, pk=action_id, student=student)
    action.delete()
    messages.success(request, "Disciplinary action deleted.")
    return redirect('lecturer:student_disciplinary_actions', student_id=student.id)


@role_required(CustomUser.Role.LECTURER)
def student_full_details(request, student_id):
    """
    Show full student details for assigned lecturers.
    """
    lecturer = _get_lecturer_or_404(request)
    enrollments_qs = (
        Enrollment.objects
        .select_related("class_group__course", "class_group__department")
        .prefetch_related("class_group__lecturers__user")
        .order_by("-date_enrolled", "-id")
    )

    student = get_object_or_404(
        Student.objects
        .select_related("user")
        .prefetch_related(
            "parents",
            Prefetch("achievements", queryset=StudentAchievement.objects.order_by("-date_awarded")),
            Prefetch("disciplinary_actions", queryset=DisciplinaryAction.objects.order_by("-date")),
            Prefetch("enrollment_set", queryset=enrollments_qs, to_attr="prefetched_enrollments"),
        )
        .filter(user__role=CustomUser.Role.STUDENT),
        pk=student_id,
    )
    if not _lecturer_can_access_student(lecturer, student):
        return HttpResponseForbidden("You are not authorized to view this student.")

    return render(request, "lecturer/student_full_details.html", {
        "student_profile": student,
        "enrollments": getattr(student, "prefetched_enrollments", []),
    })


@require_POST
@role_required(CustomUser.Role.LECTURER)
def update_student_activity(request, student_id):
    """
    Update assigned student's latest activity timestamp.
    """
    lecturer = _get_lecturer_or_404(request)
    student = get_object_or_404(Student.objects.select_related("user"), id=student_id)
    if not _lecturer_can_access_student(lecturer, student):
        return HttpResponseForbidden("You are not authorized to update this student.")

    student.latest_activity = timezone.now()
    student.save(update_fields=['latest_activity'])
    messages.success(request, f"Updated latest activity for {student.user.get_full_name()}.")
    return redirect('lecturer:student_full_details', student_id=student.id)


# ==============================================================
# PARENT / GUARDIAN MANAGEMENT
# ==============================================================

@role_required(CustomUser.Role.LECTURER)
def add_parent_details(request, student_id):
    lecturer = _get_lecturer_or_404(request)
    student = get_object_or_404(Student, pk=student_id)

    if not _lecturer_can_access_student(lecturer, student):
        return HttpResponseForbidden("You are not authorized to manage this student.")

    if request.method == "POST":
        form = ParentForm(request.POST, request.FILES)
        if form.is_valid():
            full_name = (form.cleaned_data.get("full_name") or "").strip()
            phone = (form.cleaned_data.get("phone_number") or "").strip()
            qs = Parent.objects.filter(full_name__iexact=full_name)
            if phone:
                qs = qs.filter(phone_number__iexact=phone)
            parent = qs.first() or form.save()

            if not student.parents.filter(pk=parent.pk).exists():
                student.parents.add(parent)
                messages.success(request, "Parent/guardian saved and linked to the student.")
            else:
                messages.info(request, "This parent/guardian is already linked.")
            return redirect("lecturer:manage_parents", student_id=student.id)
        messages.error(request, "Please correct the errors below.")
    else:
        form = ParentForm()

    return render(request, "lecturer/add_parent_details.html", {"student": student, "form": form})


@role_required(CustomUser.Role.LECTURER)
def manage_parents(request, student_id):
    lecturer = _get_lecturer_or_404(request)
    student = get_object_or_404(Student, pk=student_id)

    if not _lecturer_can_access_student(lecturer, student):
        return HttpResponseForbidden("You are not authorized to view this page.")

    parents = student.parents.all()
    return render(request, "lecturer/manage_parents.html", {
        "student": student,
        "parents": parents,
    })


@require_POST
@role_required(CustomUser.Role.LECTURER)
def remove_parent(request, student_id, parent_id):
    """
    Unlink a parent/guardian from the student (doesn't delete the Parent profile).
    """
    lecturer = _get_lecturer_or_404(request)
    student = get_object_or_404(Student, pk=student_id)
    parent = get_object_or_404(Parent, pk=parent_id)

    if not _lecturer_can_access_student(lecturer, student):
        return HttpResponseForbidden("You are not authorized to perform this action.")

    student.parents.remove(parent)
    messages.success(request, "Parent/guardian unlinked from the student.")
    return redirect("lecturer:manage_parents", student_id=student.id)


# ==============================================================
# MESSAGING & EXPORTS
# ==============================================================

@require_POST
@role_required(CustomUser.Role.LECTURER)
def send_message(request):
    """
    Send notification to an assigned student.
    """
    lecturer = _get_lecturer_or_404(request)
    message_form = MessageForm(request.POST)
    if message_form.is_valid():
        student_email = message_form.cleaned_data['student_email']
        message_text = message_form.cleaned_data['message']
        student = (
            Student.objects.select_related('user')
            .filter(user__email__iexact=student_email, user__role=CustomUser.Role.STUDENT)
            .first()
        )
        if student is None:
            messages.error(request, "Student not found.")
        elif not _lecturer_can_access_student(lecturer, student):
            return HttpResponseForbidden("You are not authorized to message this student.")
        else:
            Notification.objects.create(
                recipient=student.user,
                message=f"From {request.user.get_full_name()}: {message_text}",
            )
            messages.success(request, "Message sent successfully.")
    else:
        messages.error(request, "Please correct the errors in the message form.")

    raw_next = (request.POST.get("next") or "").strip()
    if raw_next and url_has_allowed_host_and_scheme(
        raw_next,
        allowed_hosts={request.get_host()},
        require_https=request.is_secure(),
    ):
        return redirect(raw_next)
    return redirect('dashboard:main_dashboard')


def _parse_any_date(s: str | None) -> date:
    if not s:
        return timezone.localdate()
    d = parse_date(s)  # try ISO first
    if d:
        return d
    try:  # try DD-MM-YYYY
        return datetime.strptime(s, "%d-%m-%Y").date()
    except (TypeError, ValueError):
        return timezone.localdate()


@role_required(CustomUser.Role.LECTURER)
def export_attendance(request):
    lecturer = _get_lecturer_or_404(request)
    classgroup_id = _parse_int(request.GET.get("classgroup"))
    if classgroup_id is None:
        return HttpResponse("Missing or invalid ?classgroup", status=400)

    classgroup = (
        ClassGroup.objects.filter(id=classgroup_id, lecturers=lecturer)
        .select_related("course")
        .first()
    )
    if not classgroup:
        return HttpResponse("Class group not found or access denied.", status=403)

    period = request.GET.get("period", "day")
    period = period if period in {"day", "week", "month", "all"} else "day"
    ref_date = _parse_any_date(request.GET.get("date"))

    if period == "day":
        days_range = [ref_date]
    elif period == "week":
        start = ref_date - timedelta(days=ref_date.weekday())
        days_range = [start + timedelta(days=i) for i in range(7)]
    elif period == "month":
        m1 = ref_date.replace(day=1)
        m2 = m1.replace(year=m1.year + 1, month=1) if m1.month == 12 else m1.replace(month=m1.month + 1)
        days_range = [m1 + timedelta(days=i) for i in range((m2 - m1).days)]
    else:
        enrollments_qs = Enrollment.objects.filter(class_group=classgroup)
        att_qs = Attendance.objects.filter(enrollment__in=enrollments_qs).only("date")
        first = att_qs.order_by("date").first()
        last = att_qs.order_by("-date").first()
        if not first or not last:
            days_range = [timezone.localdate()]
        else:
            span = (last.date - first.date).days + 1
            days_range = [first.date + timedelta(days=i) for i in range(span)]

    enrollments = (
        Enrollment.objects
        .filter(class_group=classgroup)
        .select_related("student__user", "class_group")
        .order_by("student__user__full_name", "student__user__id")
    )

    sessions = ("morning", "evening")

    att_records = (
        Attendance.objects
        .filter(enrollment__in=enrollments, date__range=[days_range[0], days_range[-1]])
        .select_related("enrollment__student__user")
        .only("enrollment_id", "date", "session", "status", "description")
    )
    att_map = {(r.enrollment_id, r.date, r.session): r for r in att_records}

    # --- CSV response ---
    base = re.sub(r"[^A-Za-z0-9._-]+", "_", f"{classgroup.name}").strip("_") or "class"
    if period == "day":
        suffix = ref_date.strftime("%Y-%m-%d")
    elif period == "week":
        week_start = (ref_date - timedelta(days=ref_date.weekday())).strftime("%Y-%m-%d")
        week_end = (parse_date(week_start) + timedelta(days=6)).strftime("%Y-%m-%d")
        suffix = f"week_{week_start}_to_{week_end}"
    elif period == "month":
        suffix = ref_date.strftime("month_%Y-%m")
    else:
        suffix = "all"

    filename = f"attendance_{base}_{suffix}.csv"

    response = HttpResponse(content_type="text/csv")
    response["Content-Disposition"] = f'attachment; filename="{filename}"'
    writer = csv.writer(response)

    writer.writerow([
        "Student Name",
        "Email",
        "Class Group",
        "Date",
        "Session",
        "Status",
        "Notes",
    ])

    for e in enrollments:
        student_user = e.student.user
        for d in days_range:
            for s in sessions:
                rec = att_map.get((e.id, d, s))
                status = rec.status if rec else "not marked"
                notes = rec.description if rec and rec.description else ""
                writer.writerow(csv_safe_row([
                    student_user.get_full_name(),
                    student_user.email,
                    classgroup.name,
                    d.strftime("%d/%m/%y"),
                    s.title(),
                    status.title() if status != "not marked" else "n/a",
                    notes,
                ]))

    return response


@role_required(CustomUser.Role.LECTURER)
def export_class_students(request, classgroup_id):
    """
    Export the students of an assigned class group as CSV.
    """
    lecturer = _get_lecturer_or_404(request)
    classgroup = (
        ClassGroup.objects
        .filter(id=classgroup_id, lecturers=lecturer)
        .select_related("course", "department")
        .first()
    )
    if not classgroup:
        return HttpResponse("Class group not found or access denied.", status=403)

    enrollments = (
        Enrollment.objects
        .filter(class_group=classgroup)
        .select_related(
            "student__user",
            "class_group__course",
            "class_group__department",
        )
        .prefetch_related("student__parents")
        .order_by("student__user__full_name", "student__user__id")
    )

    base = re.sub(r"[^A-Za-z0-9._-]+", "_", classgroup.name).strip("_") or "class"
    today_str = timezone.localdate().strftime("%Y-%m-%d")
    filename = f"students_{base}_{today_str}.csv"

    response = HttpResponse(content_type="text/csv")
    response["Content-Disposition"] = f'attachment; filename="{filename}"'
    writer = csv.writer(response)

    writer.writerow([
        "Full Name",
        "Email",
        "IC Number",
        "Phone",
        "Active",
        "Class Group",
        "Course",
        "Department",
        "Date Enrolled (Class)",
        "User Date Joined",
        "Emergency Name",
        "Emergency Relation",
        "Emergency Phone",
        "Parent Names",
        "Parent Roles",
        "Parent Phones",
        "Parent Emails",
    ])

    dfmt = "%d/%m/%y"

    for e in enrollments:
        stu = e.student
        u = stu.user
        parents = list(stu.parents.all())

        parent_names = "; ".join(filter(None, [p.full_name for p in parents]))
        parent_roles = "; ".join(filter(None, [", ".join(p.get_roles_list()) for p in parents]))
        parent_phones = "; ".join(filter(None, [p.phone_number for p in parents]))
        parent_emails = "; ".join(filter(None, [p.email for p in parents]))

        writer.writerow(csv_safe_row([
            u.get_full_name(),
            u.email,
            u.identity_card_number,
            u.phone_number or "",
            "Yes" if u.is_active else "No",
            classgroup.name,
            classgroup.course.name if classgroup.course else "",
            classgroup.department.name if classgroup.department else "",
            e.date_enrolled.strftime(dfmt) if e.date_enrolled else "",
            u.date_joined.strftime(dfmt) if u.date_joined else "",
            stu.emergency_name or "",
            stu.emergency_relation or "",
            stu.emergency_phone or "",
            parent_names,
            parent_roles,
            parent_phones,
            parent_emails,
        ]))

    return response


# ==============================================================
# ASSESSMENTS & GRADING
# ==============================================================

@role_required(CustomUser.Role.LECTURER)
def classgroup_assessments(request, classgroup_id):
    lecturer = _get_lecturer_or_404(request)
    classgroup = _get_assigned_classgroup_or_403(lecturer, classgroup_id)
    if classgroup is None:
        return HttpResponseForbidden("You are not authorized to manage assessments for this class group.")

    if request.method == "POST":
        form = AssessmentForm(request.POST, classgroup=classgroup)
        if form.is_valid():
            assessment = form.save(commit=False)
            assessment.class_group = classgroup
            assessment.created_by = request.user
            assessment.save()
            messages.success(request, f"Assessment '{assessment.title}' created. You can now enter grades.")
            return redirect("lecturer:grade_assessment", assessment_id=assessment.id)
    else:
        form = AssessmentForm(classgroup=classgroup)

    assessments = (
        Assessment.objects
        .filter(class_group=classgroup)
        .select_related("subject")
        .annotate(graded_count=Count("grades", distinct=True), avg_score=Avg("grades__score"))
        .order_by("-date", "-id")
    )
    page_obj = paginate_queryset(request, assessments)
    enrolled_count = Enrollment.objects.filter(class_group=classgroup).count()

    return render(request, "lecturer/assessments.html", {
        "classgroup": classgroup,
        "form": form,
        "assessments": page_obj,
        "page_obj": page_obj,
        "enrolled_count": enrolled_count,
    })


@role_required(CustomUser.Role.LECTURER)
def grade_assessment(request, assessment_id):
    lecturer = _get_lecturer_or_404(request)
    assessment = get_object_or_404(
        Assessment.objects.select_related("class_group__course", "subject"),
        pk=assessment_id,
    )
    if not assessment.class_group.lecturers.filter(pk=lecturer.pk).exists():
        return HttpResponseForbidden("You are not authorized to grade this assessment.")

    enrollments = list(
        Enrollment.objects
        .filter(class_group=assessment.class_group)
        .select_related("student__user")
        .order_by("student__user__full_name", "student__user__id")
    )
    grade_map = {g.student_id: g for g in Grade.objects.filter(assessment=assessment)}

    if request.method == "POST":
        errors = []
        parsed_entries = []
        for enr in enrollments:
            stu = enr.student
            raw_score = (request.POST.get(f"score_{stu.id}") or "").strip()
            remarks = (request.POST.get(f"remarks_{stu.id}") or "").strip()[:255]
            if raw_score == "":
                continue
            try:
                score_val = Decimal(raw_score)
            except InvalidOperation:
                errors.append(f"Invalid score for {stu.user.get_full_name()}: '{raw_score}'.")
                continue
            if score_val < Decimal("0") or score_val > assessment.max_score:
                errors.append(
                    f"Score for {stu.user.get_full_name()} must be between 0 and {assessment.max_score}."
                )
                continue
            parsed_entries.append((stu, score_val, remarks))

        if errors:
            for err in errors:
                messages.error(request, err)
        else:
            with transaction.atomic():
                for stu, score_val, remarks in parsed_entries:
                    Grade.objects.update_or_create(
                        assessment=assessment,
                        student=stu,
                        defaults={
                            "score": score_val,
                            "remarks": remarks,
                            "graded_by": request.user,
                        },
                    )
            messages.success(request, f"Saved grades for {len(parsed_entries)} student{'s' if len(parsed_entries) != 1 else ''}.")
            return redirect("lecturer:grade_assessment", assessment_id=assessment.id)

    rows = []
    for enr in enrollments:
        grade = grade_map.get(enr.student_id)
        rows.append({
            "student": enr.student,
            "grade": grade,
        })

    return render(request, "lecturer/grade_assessment.html", {
        "assessment": assessment,
        "classgroup": assessment.class_group,
        "rows": rows,
    })


@role_required(CustomUser.Role.LECTURER)
def export_assessment_grades(request, assessment_id):
    lecturer = _get_lecturer_or_404(request)
    assessment = get_object_or_404(
        Assessment.objects.select_related("class_group__course", "subject"),
        pk=assessment_id,
    )
    if not assessment.class_group.lecturers.filter(pk=lecturer.pk).exists():
        return HttpResponseForbidden("You are not authorized to export grades for this assessment.")

    enrollments = (
        Enrollment.objects
        .filter(class_group=assessment.class_group)
        .select_related("student__user")
        .order_by("student__user__full_name", "student__user__id")
    )
    grade_map = {g.student_id: g for g in Grade.objects.filter(assessment=assessment)}

    safe_title = re.sub(r"[^A-Za-z0-9._-]+", "_", assessment.title).strip("_") or "assessment"
    response = HttpResponse(content_type="text/csv")
    response["Content-Disposition"] = f'attachment; filename="grades_{safe_title}.csv"'
    writer = csv.writer(response)
    writer.writerow(["Student Name", "Email", "Score", "Max Score", "Percentage (%)", "Grade", "Remarks"])

    for enr in enrollments:
        stu = enr.student
        g = grade_map.get(stu.id)
        writer.writerow(csv_safe_row([
            stu.user.get_full_name(),
            stu.user.email,
            f"{g.score:.2f}" if g else "-",
            f"{assessment.max_score:.2f}",
            f"{g.percentage:.2f}" if g else "-",
            g.letter_grade if g else "-",
            g.remarks if g and g.remarks else "",
        ]))
    return response


@require_POST
@role_required(CustomUser.Role.LECTURER)
def delete_assessment(request, assessment_id):
    lecturer = _get_lecturer_or_404(request)
    assessment = get_object_or_404(Assessment.objects.select_related("class_group"), pk=assessment_id)
    if not assessment.class_group.lecturers.filter(pk=lecturer.pk).exists():
        return HttpResponseForbidden("You are not authorized to delete this assessment.")
    cg_id = assessment.class_group_id
    title = assessment.title
    assessment.delete()
    messages.success(request, f"Assessment '{title}' deleted.")
    return redirect("lecturer:classgroup_assessments", classgroup_id=cg_id)


# ==============================================================
# LECTURER TIMETABLE
# ==============================================================

@role_required(CustomUser.Role.LECTURER)
def lecturer_timetable(request):
    from collections import defaultdict

    lecturer = _get_lecturer_or_404(request)
    slots = (
        TimetableSlot.objects
        .filter(Q(lecturer=lecturer) | Q(class_group__lecturers=lecturer))
        .select_related("class_group__course", "subject", "lecturer__user")
        .distinct()
        .order_by("day_of_week", "start_time", "id")
    )
    slots_by_day = defaultdict(list)
    for slot in slots:
        slots_by_day[slot.day_of_week].append(slot)

    schedule = [
        {"day_value": val, "day_name": label, "slots": slots_by_day.get(val, [])}
        for val, label in TimetableSlot.DayOfWeek.choices
    ]
    return render(request, "lecturer/timetable.html", {
        "lecturer": lecturer,
        "schedule": schedule,
        "has_slots": any(slots_by_day.values()),
    })