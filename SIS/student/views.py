import calendar
from collections import OrderedDict, defaultdict

from django.db.models import Prefetch
from django.shortcuts import get_object_or_404, render
from django.utils import timezone

from accounts.decorators import role_required
from accounts.models import CustomUser
from core.models import (
    Attendance,
    ClassGroup,
    DisciplinaryAction,
    Enrollment,
    Lecturer,
    Student,
    StudentAchievement,
)


@role_required(CustomUser.Role.STUDENT)
def class_overview(request):
    """Student view: show class meta, subjects, lecturers, and classmates."""
    student = get_object_or_404(Student.objects.select_related("user"), user=request.user)
    class_group = student.class_group

    if not class_group:
        return render(request, "student/class_overview.html", {
            "class_group": None,
            "subjects": [],
            "subj_to_lects": {},
            "classmates": [],
        })

    subjects = []
    subj_to_lects = {}
    if class_group.course_id:
        subjects = (
            class_group.course.subjects
            .select_related("course")
            .prefetch_related(
                Prefetch(
                    "lecturers",
                    queryset=Lecturer.objects.select_related("user__department"),
                )
            )
            .all()
        )
        for s in subjects:
            subj_to_lects[s.id] = list(s.lecturers.all())

    classmates = (
        Student.objects
        .filter(class_groups=class_group)
        .exclude(pk=student.pk)
        .select_related("user")
        .order_by("user__full_name", "user__email")
        .distinct()
    )

    context = {
        "class_group": class_group,
        "subjects": subjects,
        "subj_to_lects": subj_to_lects,
        "classmates": classmates,
    }
    return render(request, "student/class_overview.html", context)


@role_required(CustomUser.Role.STUDENT)
def attendance_overview(request):
    student = get_object_or_404(Student, user=request.user)
    enrollments = (
        Enrollment.objects
        .filter(student=student)
        .select_related("class_group")
        .prefetch_related("attendance_set")
    )

    per_class = []
    all_attended, all_total = 0, 0
    for enr in enrollments:
        summary = Attendance.summarize(enr.attendance_set.all(), digits=1)
        pct = summary["percentage"] if summary["percentage"] is not None else 0.0
        per_class.append({
            "class_group": enr.class_group,
            "present": summary["attended"],
            "total": summary["total"],
            "percentage": pct,
        })
        all_attended += summary["attended"]
        all_total += summary["total"]

    avg_pct = Attendance.calculate_percentage(all_attended, all_total, digits=1)
    avg_attendance = avg_pct if avg_pct is not None else 0.0

    context = {
        "student": student,
        "per_class": per_class,
        "avg_attendance": avg_attendance,
    }
    return render(request, "student/attendance.html", context)


@role_required(CustomUser.Role.STUDENT)
def achievements_list(request):
    student = get_object_or_404(Student, user=request.user)
    achievements = StudentAchievement.objects.filter(student=student).order_by("-date_awarded")
    return render(request, "student/achievements.html", {
        "student": student,
        "achievements": achievements,
        "total_achievements": achievements.count(),
    })


@role_required(CustomUser.Role.STUDENT)
def disciplinary_list(request):
    student = get_object_or_404(Student, user=request.user)
    actions = DisciplinaryAction.objects.filter(student=student).order_by("-date")
    return render(request, "student/disciplinary.html", {
        "student": student,
        "actions": actions,
        "total_actions": actions.count(),
    })


@role_required(CustomUser.Role.STUDENT)
def attendance_detail(request, class_group_id):
    student = get_object_or_404(Student, user=request.user)
    class_group = get_object_or_404(ClassGroup, id=class_group_id)
    enrollment = get_object_or_404(Enrollment, student=student, class_group=class_group)

    attendance_qs = (
        Attendance.objects
        .filter(enrollment=enrollment)
        .order_by("-date", "-session")
    )
    records = list(attendance_qs)

    summary = Attendance.summarize(records, digits=1)
    total_classes = summary["total"]
    absences = summary["absent"]
    attended_classes = summary["attended"]
    attendance_percentage = summary["percentage"] if summary["percentage"] is not None else 0

    daily_map = OrderedDict()
    for rec in records:
        d = rec.date
        if d not in daily_map:
            daily_map[d] = {"date": d, "morning": None, "evening": None}
        if rec.session == "morning":
            daily_map[d]["morning"] = rec
        elif rec.session == "evening":
            daily_map[d]["evening"] = rec
    daily_rows = list(daily_map.values())

    mode = request.GET.get("mode", "table")
    if mode not in ("table", "calendar"):
        mode = "table"
    today = timezone.localdate()
    try:
        y = int(request.GET.get("y", today.year))
        m = int(request.GET.get("m", today.month))
        if not (1 <= y <= 9999 and 1 <= m <= 12):
            raise ValueError
    except (TypeError, ValueError):
        y, m = today.year, today.month

    cal = calendar.Calendar(firstweekday=0)
    raw_weeks = cal.monthdatescalendar(y, m)

    by_date_sessions = defaultdict(lambda: {"morning": None, "evening": None})
    for r in records:
        if r.date.year == y and r.date.month == m:
            if r.session == "morning":
                by_date_sessions[r.date]["morning"] = r
            elif r.session == "evening":
                by_date_sessions[r.date]["evening"] = r

    weeks_data = []
    for wk in raw_weeks:
        row = []
        for d in wk:
            sess = by_date_sessions.get(d, {"morning": None, "evening": None})
            row.append({
                "date": d,
                "in_month": (d.month == m),
                "is_today": (d == today),
                "morning": sess["morning"],
                "evening": sess["evening"],
            })
        weeks_data.append(row)

    prev_y, prev_m = (y - 1, 12) if m == 1 else (y, m - 1)
    next_y, next_m = (y + 1, 1) if m == 12 else (y, m + 1)

    context = {
        "class_group": class_group,
        "attendance_records": records,
        "daily_rows": daily_rows,
        "total_classes": total_classes,
        "attended_classes": attended_classes,
        "attendance_percentage": attendance_percentage,
        "absences": absences,
        "mode": mode,
        "year": y,
        "month": m,
        "month_name": calendar.month_name[m],
        "weeks_data": weeks_data,
        "prev_y": prev_y, "prev_m": prev_m,
        "next_y": next_y, "next_m": next_m,
        "today": today,
    }

    return render(request, "student/attendance_details.html", context)


@role_required(CustomUser.Role.STUDENT)
def classmates_list(request):
    me = get_object_or_404(Student, user=request.user)
    class_group = me.class_group
    classmates = []
    if class_group is not None:
        classmates = (
            Student.objects.filter(class_groups=class_group)
            .select_related("user")
            .order_by("user__short_name", "user__full_name")
            .distinct()
        )
    return render(request, "student/classmates_list.html", {
        "me": me,
        "class_group": class_group,
        "classmates": classmates,
    })


@role_required(CustomUser.Role.STUDENT)
def subjects_list(request):
    me = get_object_or_404(Student, user=request.user)
    class_group = me.class_group
    subjects = []
    subj_to_lects = {}
    if class_group and class_group.course_id:
        subjects = (
            class_group.course.subjects
            .select_related("course")
            .prefetch_related(
                Prefetch("lecturers", queryset=Lecturer.objects.select_related("user"))
            )
            .order_by("code")
        )
        for s in subjects:
            subj_to_lects[s.id] = list(s.lecturers.all())
    return render(request, "student/subjects_list.html", {
        "me": me,
        "class_group": class_group,
        "subjects": subjects,
        "subj_to_lects": subj_to_lects,
    })