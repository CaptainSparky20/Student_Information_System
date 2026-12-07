# AGENTS.md — Student Information System (SIS)

Compact guide for AI agents working in this repository. Keep edits minimal, verified with tests, and avoid re-scanning unchanged files.

## Quick Commands

All Django commands run from `SIS/` (repo root only holds `README.md`, `AGENTS.md`, and `SIS/`).

```bash
# Run from SIS/
.venv/bin/python manage.py check
.venv/bin/python manage.py test --verbosity=2
.venv/bin/python manage.py makemigrations --check --dry-run
npm run build:css   # rebuild SIS/static/css/tailwind.css after editing Tailwind classes
```

If `.venv` is missing:
```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
```

## Directory & App Map

- `SIS/SIS/` — Project config (`settings.py`, `urls.py`, `wsgi.py`, `asgi.py`). Env-driven: SQLite by default, Postgres via `DATABASE_URL`, WhiteNoise static storage (`CompressedManifestStaticFilesStorage` when `DEBUG=False`), env-driven `SERVE_MEDIA` & `MEDIA_ROOT` for production persistent disks.
- `SIS/core/` — Domain models (`Department`, `Course`, `Subject`, `ClassGroup`, `Lecturer`, `Parent`, `Student`, `Enrollment`, `Attendance`, `StudentAchievement`, `DisciplinaryAction`, `StudentFeePlan`, `StudentFeeInstallment`, `Assessment`, `Grade`, `TimetableSlot`, `Announcement`), `signals.py` (auto-creates `core.Student`/`core.Lecturer` on `CustomUser` save & updates `latest_activity` on login), `utils.py` (`paginate_queryset`, `csv_safe`, `csv_safe_row`), shared forms (`ParentForm`, `EnrollmentForm`), and Django admin.
- `SIS/accounts/` — `CustomUser` (`AUTH_USER_MODEL`, login by email or IC number), `Role` enum (`STUDENT`, `LECTURER`, `ADMIN`), Django Admin proxy models (`LecturerUser`, `StudentUser`), `role_required` decorator, unified login & email password reset.
- `SIS/dashboard/` — Unified role-switched dashboard (`unified_dashboard`, passing `recent_announcements` for all roles & `current_gpa` for students), profile view/update (`profile_view`, `profile_update`), guardian update (`parent_update`), and role-scoped Announcements/Noticeboard (`announcement_list`, `announcement_create`, `announcement_delete`).
- `SIS/adminportal/` — Full Admin CRUD (create/edit/delete/toggle-active), paginated list views, & CSV exports for lecturers, students, staff (superuser-only edit/toggle), courses, class groups, subjects, departments, fee plans/installments, and weekly timetable slots (`timetable_list`, `add_timetable_slot`, `edit_timetable_slot`, `delete_timetable_slot`).
- `SIS/lecturer/` — Bulk & individual attendance (`take_attendance`, `mark_attendance`, `mark_individual_attendance`, `class_attendance`, `attendance_history`), assessments & bulk grading (`classgroup_assessments`, `grade_assessment`, `export_assessment_grades`, `delete_assessment`), weekly timetable (`lecturer_timetable`), paginated student lists, achievements & disciplinary CRUD, parent/guardian management, messaging, CSV exports.
- `SIS/student/` — Read-only student portal: `class_overview`, `attendance_overview`, `attendance_detail` (table + calendar), `grades_list` (weighted GPA transcript), `student_timetable`, `achievements_list`, `disciplinary_list`, `classmates_list`, `subjects_list`, `fees_list`.
- `SIS/notifications/` — `Notification(recipient, message, created_at, is_read)` model, `context_processors.unread_notifications` (global `unread_notifications_count` badge), & paginated views (`notifications:list`, `notifications:mark_as_read`, `notifications:mark_all_as_read`); templates live in `SIS/notifications/templates/notification/` (singular).
- `SIS/templates/` — Shared `base.html` (compiled `static/css/tailwind.css`, flash messages, `extra_head`, `content`, `extra_js`), `partials/_topbar.html` (notifications bell, dark-mode toggle, announcements & profile menu), `partials/_pagination.html`, Lucide SVGs, `registration/password_change_form.html`, `registration/password_change_done.html`.

## Canonical Data Model & Architecture Rules

1. **Single source of truth for user fields (`CustomUser`):**
   - `phone_number`, `address`, `profile_picture`, and `department` live **only** on `accounts.CustomUser`.
   - `core.Lecturer` holds only `user` + `subjects`; `core.Student` holds only `user`, `class_groups` (M2M via `Enrollment`), `parents`, `date_of_birth`, `latest_activity`, and `emergency_*`.
   - Proxy models in `accounts.models` are named `LecturerUser` and `StudentUser` (used only for Django Admin filtering in `adminportal/admin.py`).
2. **Single source of truth for class membership (`Enrollment`):**
   - `Student.class_groups` is `ManyToManyField(ClassGroup, through='Enrollment', related_name='students')`.
   - `Student.class_group` is a read-only `@property` returning the primary (most recent) enrolled `ClassGroup`. Never pass `'class_group'` to `Student.objects.filter(...)` or `select_related(...)`—query via `class_groups` or `enrollment`.
3. **Standardized attendance & grading calculations:**
   - `Attendance.ATTENDED_STATUSES = ('present', 'late', 'excused')`. Use `Attendance.summarize(records, digits=1)` or `Attendance.calculate_percentage(attended, total, digits=1)` everywhere so student, lecturer, and dashboard percentages always agree.
   - `Grade.summarize_transcript(grades)` computes weighted per-subject percentages, letter grades, grade points (`GRADE_SCALE` 4.00 scale), and overall GPA consistently across student transcript and dashboard views. `Assessment.clean()` ensures `subject.course == class_group.course`; `Grade.clean()` checks enrollment and `score <= max_score`.
4. **Fee plans, timetable slots, announcements & class groups:**
   - `StudentFeePlan` validates `total_amount >= 0.01` and `1 <= months <= 120`. `ensure_installments()` runs atomically, uses calendar months (`_add_months`), adjusts the final installment to match `total_amount` exactly, and prunes stale installments when `months` decreases.
   - `ClassGroup.clean()` enforces `department == course.department` (auto-filled on `save()` if omitted).
   - `TimetableSlot.clean()` enforces `end_time > start_time`, `subject.course == class_group.course`, and no overlapping slots for the same `class_group` & `day_of_week`.
   - `Announcement.notify_recipients()` bulk-creates `Notification` rows via `bulk_create` for matching active recipients (`ALL`, `STUDENTS`, `LECTURERS`, or enrolled `CLASS_GROUP` students), excluding the author.
5. **Security & export invariants:**
   - Every view in `adminportal/views.py` requires `@role_required(CustomUser.Role.ADMIN)`.
   - Every view in `lecturer/views.py` requires `@role_required(CustomUser.Role.LECTURER)` **plus** object-level ownership checks (`_get_assigned_classgroup_or_403` / `_lecturer_can_access_student`).
   - State-mutating actions (deletes, active-status toggles, unenroll, `fee_plan_generate_installments`, `installment_toggle_paid`, `mark_attendance`, `update_student_activity`, `remove_parent`, `send_message`, `announcement_delete`, `mark_all_as_read`) enforce `@require_POST`.
   - Immutable form fields (`email`, `identity_card_number`) must set `field.disabled = True` in `__init__`.
   - Never interpolate raw `request.GET` inside Alpine.js `x-data` strings; validate server-side and pipe through `|escapejs`.
   - Never add default fallback passwords; use Django `validate_password` on user creation forms.
   - Wrap CSV export data rows with `core.utils.csv_safe_row(...)` to prevent spreadsheet formula injection.
6. **Pagination, templates, static files & migrations:**
   - Paginate list views via `core.utils.paginate_queryset(request, qs)` with deterministic `.order_by(...)`, passing `page_obj` and rendering `{% include "partials/_pagination.html" %}`.
   - Role base templates (`base_adminportal.html`, `base_lecturer.html`, `base_student.html`, `base_profile.html`) extend `base.html` and define `{% block content_inner %}`.
   - Compiled Tailwind CSS v3 lives at `SIS/static/css/tailwind.css` (built from `SIS/static/css/input.css` via `SIS/tailwind.config.js` & `npm run build:css`); keep it committed so Python-only deploys need no Node.js, and keep `SIS/staticfiles/` and `SIS/node_modules/` gitignored.
   - Never reference nonexistent `{% static ... %}` files (`DEBUG=False` uses `CompressedManifestStaticFilesStorage`).
   - `add_student.html` uses HTMX in `{% block extra_js %}` targeting `_classgroup_dropdown.html` (which must keep `{% load widget_tweaks %}`).
   - Migrations are tracked in git (`manage.py test` and deterministic deploys depend on them).
