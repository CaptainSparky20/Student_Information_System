import csv
from decimal import Decimal
from django.shortcuts import render, redirect, get_object_or_404
from django.contrib import messages
from django.db import transaction
from django.db.models import Q, Sum, Count, Prefetch
from django.http import HttpResponse, HttpResponseForbidden
from django.template.loader import render_to_string
from django.utils import timezone
from django.utils.text import slugify
from django.views.decorators.http import require_POST
from accounts.decorators import role_required
from accounts.models import CustomUser
from .forms import (
    LecturerCreationForm, LecturerUpdateForm, LecturerSubjectsForm,
    StudentUpdateForm, StudentProfileUpdateForm, StaffUpdateForm,
    CourseForm, DepartmentForm, AddStudentForm, AssignLecturersToClassGroupForm,
    ClassGroupForm, SubjectForm, CustomUserCreationForm,
    FeePlanCreateForm, FeePlanCreateForStudentForm, InstallmentUpdateForm,
    TimetableSlotForm,
)
from core.models import (
    Department, Course, Subject, Lecturer, Student, Enrollment, ClassGroup,
    StudentFeePlan, StudentFeeInstallment, TimetableSlot,
)
from core.utils import csv_safe_row, paginate_queryset


def _parse_int(value):
    try:
        return int(value) if value not in (None, "") else None
    except (TypeError, ValueError):
        return None


# ---------- LECTURERS ----------

@role_required(CustomUser.Role.ADMIN)
def lecturer_list(request):
    query = request.GET.get('q', '').strip()
    department_id = _parse_int(request.GET.get('department'))

    lecturers = (
        Lecturer.objects
        .select_related('user', 'user__department')
        .prefetch_related('subjects', 'classgroups')
        .order_by('user__full_name', 'id')
    )

    if query:
        lecturers = lecturers.filter(
            Q(user__full_name__icontains=query) |
            Q(user__short_name__icontains=query) |
            Q(user__email__icontains=query)
        )
    if department_id is not None:
        lecturers = lecturers.filter(user__department_id=department_id)

    page_obj = paginate_queryset(request, lecturers)
    departments = Department.objects.all()
    return render(request, 'adminportal/lecturer_part/lecturer_list.html', {
        'lecturers': page_obj,
        'page_obj': page_obj,
        'departments': departments,
        'q': query,
        'selected_department': str(department_id) if department_id is not None else '',
    })

@role_required(CustomUser.Role.ADMIN)
def add_lecturer(request):
    if request.method == 'POST':
        form = LecturerCreationForm(request.POST, request.FILES)
        if form.is_valid():
            with transaction.atomic():
                lecturer_user = form.save(commit=False)
                lecturer_user.role = CustomUser.Role.LECTURER
                lecturer_user.save()
                form.save_m2m()
                Lecturer.objects.get_or_create(user=lecturer_user)
            messages.success(request, "Lecturer added successfully.", extra_tags='lecturer')
            return redirect('adminportal:lecturer_list')
        else:
            messages.error(request, "Please correct the errors in the lecturer form.", extra_tags='lecturer')
    else:
        form = LecturerCreationForm()
    return render(request, 'adminportal/lecturer_part/add_lecturer.html', {
        'lecturer_form': form,
        'departments': Department.objects.all(),
        'courses': Course.objects.all(),
    })

@role_required(CustomUser.Role.ADMIN)
def edit_lecturer(request, pk):
    lecturer = get_object_or_404(
        Lecturer.objects.select_related('user', 'user__department').prefetch_related('subjects'),
        pk=pk,
    )
    if request.method == 'POST':
        user_form = LecturerUpdateForm(request.POST, request.FILES, instance=lecturer.user)
        subjects_form = LecturerSubjectsForm(request.POST, instance=lecturer)
        if user_form.is_valid() and subjects_form.is_valid():
            with transaction.atomic():
                user_form.save()
                subjects_form.save()
            messages.success(request, f"Lecturer {lecturer.user.get_full_name()} updated successfully.")
            return redirect('adminportal:lecturer_list')
    else:
        user_form = LecturerUpdateForm(instance=lecturer.user)
        subjects_form = LecturerSubjectsForm(instance=lecturer)
    return render(request, 'adminportal/lecturer_part/edit_lecturer.html', {
        'lecturer': lecturer,
        'user_form': user_form,
        'subjects_form': subjects_form,
    })

@require_POST
@role_required(CustomUser.Role.ADMIN)
def toggle_lecturer_active(request, pk):
    lecturer = get_object_or_404(Lecturer.objects.select_related('user'), pk=pk)
    user = lecturer.user
    user.is_active = not user.is_active
    user.save(update_fields=['is_active'])
    state = "activated" if user.is_active else "deactivated"
    messages.success(request, f"Lecturer {user.get_full_name()} {state}.")
    return redirect('adminportal:lecturer_list')

@role_required(CustomUser.Role.ADMIN)
def export_lecturers(request):
    lecturers = (
        Lecturer.objects
        .select_related('user__department')
        .prefetch_related('classgroups')
        .order_by('user__full_name', 'id')
    )
    response = HttpResponse(content_type='text/csv')
    response['Content-Disposition'] = 'attachment; filename="lecturers.csv"'

    writer = csv.writer(response)
    writer.writerow(['Name', 'Email', 'Phone', 'Department', 'Class Groups'])
    for lecturer in lecturers:
        user = lecturer.user
        name = user.get_full_name()
        email = user.email
        phone = user.phone_number or "-"
        department = user.department.name if user.department else "-"
        class_groups = ', '.join([cg.name for cg in lecturer.classgroups.all()])
        writer.writerow(csv_safe_row([name, email, phone, department, class_groups]))

    return response

# ---------- STUDENTS ----------

@role_required(CustomUser.Role.ADMIN)
def student_list(request):
    students = (
        CustomUser.objects.filter(role=CustomUser.Role.STUDENT)
        .select_related('department', 'student')
        .prefetch_related('student__enrollment_set__class_group__course')
        .order_by('full_name', 'id')
    )

    # GET parameters for filtering
    department_id = _parse_int(request.GET.get('department'))
    classgroup_id = _parse_int(request.GET.get('classgroup'))
    query = request.GET.get('q', '').strip()

    # Filter by department
    if department_id is not None:
        students = students.filter(department_id=department_id)

    # Filter by class group (through Enrollment relationship)
    if classgroup_id is not None:
        students = students.filter(student__enrollment__class_group_id=classgroup_id).distinct()

    # Search by name or email
    if query:
        students = students.filter(
            Q(full_name__icontains=query) |
            Q(short_name__icontains=query) |
            Q(email__icontains=query)
        )

    page_obj = paginate_queryset(request, students)

    # Get filter dropdown values
    departments = Department.objects.all()
    classgroups = ClassGroup.objects.all()

    return render(request, 'adminportal/student_part/student_list.html', {
        'students': page_obj,
        'page_obj': page_obj,
        'departments': departments,
        'classgroups': classgroups,
        'selected_department': str(department_id) if department_id is not None else '',
        'selected_classgroup': str(classgroup_id) if classgroup_id is not None else '',
    })


@role_required(CustomUser.Role.ADMIN)
def add_student(request):
    if request.method == "POST":
        form = AddStudentForm(request.POST, request.FILES)
        if form.is_valid():
            data = form.cleaned_data

            # Check for duplicates
            if CustomUser.objects.filter(email__iexact=data['email']).exists():
                form.add_error('email', "A user with this email already exists.")
            elif CustomUser.objects.filter(identity_card_number__iexact=data['identity_card_number']).exists():
                form.add_error('identity_card_number', "A user with this IC number already exists.")
            else:
                with transaction.atomic():
                    full_name = data['full_name'].strip()
                    short_name = (data.get('short_name') or '').strip() or (full_name.split()[0] if full_name else '')
                    user = CustomUser.objects.create_user(
                        email=data['email'],
                        password=data['password'],
                        identity_card_number=data['identity_card_number'],
                        full_name=full_name,
                        short_name=short_name,
                        role=CustomUser.Role.STUDENT,
                        phone_number=data.get('phone_number'),
                        address=data.get('address'),
                        department=data['department'],
                    )
                    if data.get('profile_picture'):
                        user.profile_picture = data['profile_picture']
                        user.save(update_fields=['profile_picture'])

                    # Get the created student profile (via signal)
                    student, _ = Student.objects.get_or_create(user=user)
                    student.date_of_birth = data.get('date_of_birth')
                    student.emergency_name = data.get('emergency_name') or ''
                    student.emergency_relation = data.get('emergency_relation') or ''
                    student.emergency_phone = data.get('emergency_phone') or ''
                    student.save()

                    # Create canonical enrollment record
                    Enrollment.objects.get_or_create(student=student, class_group=data['class_group'])

                messages.success(request, f"Student {user.full_name} added and enrolled successfully.")
                return redirect('adminportal:student_list')
    else:
        form = AddStudentForm()

    return render(request, 'adminportal/student_part/add_student.html', {'form': form})

@role_required(CustomUser.Role.ADMIN)
def student_detail(request, pk):
    student_user = get_object_or_404(CustomUser, pk=pk, role=CustomUser.Role.STUDENT)
    student_profile = get_object_or_404(
        Student.objects.select_related('user').prefetch_related(
            'parents', 'achievements', 'disciplinary_actions', 'fee_plans__installments'
        ),
        user=student_user,
    )
    enrollments = list(
        student_profile.enrollment_set
        .select_related('class_group__course', 'class_group__department')
        .prefetch_related('class_group__lecturers__user')
        .order_by('-date_enrolled', '-id')
    )
    student_profile.prefetched_enrollments = enrollments

    fee_plans = []
    for plan in sorted(student_profile.fee_plans.all(), key=lambda p: (p.created_at, p.id), reverse=True):
        insts = list(plan.installments.all())
        total_due = sum((i.amount for i in insts), Decimal('0.00')) if insts else plan.total_amount
        total_paid = sum((i.amount for i in insts if i.is_paid), Decimal('0.00')) if insts else Decimal('0.00')
        fee_plans.append({
            'plan': plan,
            'total_due': total_due,
            'total_paid': total_paid,
            'balance': total_due - total_paid,
        })

    return render(request, 'adminportal/student_part/student_detail.html', {
        'student_user': student_user,
        'student_profile': student_profile,
        'enrollments': enrollments,
        'fee_plans': fee_plans,
    })

@role_required(CustomUser.Role.ADMIN)
def student_edit(request, pk):
    student_user = get_object_or_404(CustomUser, pk=pk, role=CustomUser.Role.STUDENT)
    student_profile = get_object_or_404(Student, user=student_user)
    if request.method == 'POST':
        user_form = StudentUpdateForm(request.POST, request.FILES, instance=student_user)
        profile_form = StudentProfileUpdateForm(request.POST, instance=student_profile)
        if user_form.is_valid() and profile_form.is_valid():
            with transaction.atomic():
                user_form.save()
                profile_form.save()
            messages.success(request, "Student information updated successfully.")
            return redirect('adminportal:student_detail', pk=pk)
    else:
        user_form = StudentUpdateForm(instance=student_user)
        profile_form = StudentProfileUpdateForm(instance=student_profile)
    return render(request, 'adminportal/student_part/student_edit.html', {
        'user_form': user_form,
        'profile_form': profile_form,
        'student_user': student_user,
        'student_profile': student_profile,
    })

@role_required(CustomUser.Role.ADMIN)
def enroll_student(request, pk):
    student = get_object_or_404(Student, user_id=pk)
    classgroups = ClassGroup.objects.all()

    if request.method == "POST":
        classgroup_id = _parse_int(request.POST.get("class_group"))
        if classgroup_id is None:
            messages.error(request, "Please select a class group.")
            return redirect(request.path)
        classgroup = get_object_or_404(ClassGroup, id=classgroup_id)
        if Enrollment.objects.filter(student=student, class_group=classgroup).exists():
            messages.warning(request, f"{student.user.full_name} is already enrolled in {classgroup.name}.")
        else:
            Enrollment.objects.create(student=student, class_group=classgroup)
            messages.success(request, f"{student.user.full_name} enrolled in {classgroup.name} successfully.")
        return redirect('adminportal:student_list')

    return render(request, 'adminportal/student_part/enroll_student.html', {
        'student': student,
        'classgroups': classgroups,
    })

@require_POST
@role_required(CustomUser.Role.ADMIN)
def unenroll_student(request, pk, enrollment_id):
    student = get_object_or_404(Student.objects.select_related('user'), user_id=pk)
    enrollment = get_object_or_404(
        Enrollment.objects.select_related('class_group'),
        pk=enrollment_id,
        student=student,
    )
    cg_name = enrollment.class_group.name
    enrollment.delete()
    messages.success(request, f"Removed {student.user.get_full_name()} from {cg_name}.")
    return redirect('adminportal:student_detail', pk=pk)

@require_POST
@role_required(CustomUser.Role.ADMIN)
def toggle_student_active(request, pk):
    student_user = get_object_or_404(CustomUser, pk=pk, role=CustomUser.Role.STUDENT)
    student_user.is_active = not student_user.is_active
    student_user.save(update_fields=['is_active'])
    state = "activated" if student_user.is_active else "deactivated"
    messages.success(request, f"Student {student_user.get_full_name()} {state}.")
    return redirect('adminportal:student_detail', pk=pk)

@role_required(CustomUser.Role.ADMIN)
def export_students(request):
    students = (
        CustomUser.objects
        .filter(role=CustomUser.Role.STUDENT)
        .select_related('department')
        .order_by('full_name', 'id')
    )
    response = HttpResponse(content_type='text/csv')
    response['Content-Disposition'] = 'attachment; filename=students.csv'
    writer = csv.writer(response)
    writer.writerow(['Name', 'Email', 'Department', 'Date Joined', 'IC Number', 'Phone Number'])
    for student in students:
        department_name = student.department.name if student.department else '-'
        ic_number = student.identity_card_number or '-'
        phone = student.phone_number or '-'
        date_joined = student.date_joined.strftime('%Y-%m-%d') if student.date_joined else '-'
        writer.writerow(csv_safe_row([
            student.get_full_name(),
            student.email,
            department_name,
            date_joined,
            ic_number,
            phone,
        ]))
    return response

# ---------- STAFF (Admin) ----------

@role_required(CustomUser.Role.ADMIN)
def staff_list(request):
    staff_users = (
        CustomUser.objects
        .filter(role=CustomUser.Role.ADMIN)
        .select_related('department')
        .order_by('full_name', 'short_name', 'id')
    )
    page_obj = paginate_queryset(request, staff_users)
    return render(request, 'adminportal/staff_part/staff_list.html', {
        'staff_users': page_obj,
        'page_obj': page_obj,
    })

@role_required(CustomUser.Role.ADMIN)
def add_staff(request):
    if not request.user.is_superuser:
        messages.error(request, "You are not permitted to add staff. Only superusers can perform this action.", extra_tags='staff')
        return render(request, 'adminportal/staff_part/add_staff.html', {
            'form': None,  # Don't render form!
            'not_permitted': True
        })

    if request.method == 'POST':
        form = CustomUserCreationForm(request.POST, request.FILES)
        if form.is_valid():
            staff = form.save(commit=False)
            staff.role = CustomUser.Role.ADMIN
            staff.save()
            messages.success(request, "Staff added successfully.", extra_tags='staff')
            return redirect('adminportal:staff_list')
        else:
            messages.error(request, "Please correct the errors in the staff form.", extra_tags='staff')
    else:
        form = CustomUserCreationForm()
    return render(request, 'adminportal/staff_part/add_staff.html', {'form': form, 'not_permitted': False})

@role_required(CustomUser.Role.ADMIN)
def edit_staff(request, pk):
    if not request.user.is_superuser:
        return HttpResponseForbidden("Only superusers can edit staff accounts.")
    staff_user = get_object_or_404(CustomUser, pk=pk, role=CustomUser.Role.ADMIN)
    if request.method == 'POST':
        form = StaffUpdateForm(request.POST, request.FILES, instance=staff_user)
        if form.is_valid():
            form.save()
            messages.success(request, f"Staff member {staff_user.get_full_name()} updated successfully.")
            return redirect('adminportal:staff_list')
    else:
        form = StaffUpdateForm(instance=staff_user)
    return render(request, 'adminportal/staff_part/edit_staff.html', {
        'form': form,
        'staff_user': staff_user,
    })

@require_POST
@role_required(CustomUser.Role.ADMIN)
def toggle_staff_active(request, pk):
    if not request.user.is_superuser:
        return HttpResponseForbidden("Only superusers can change staff status.")
    staff_user = get_object_or_404(CustomUser, pk=pk, role=CustomUser.Role.ADMIN)
    if staff_user.pk == request.user.pk:
        messages.error(request, "You cannot deactivate your own account.")
        return redirect('adminportal:staff_list')
    staff_user.is_active = not staff_user.is_active
    staff_user.save(update_fields=['is_active'])
    state = "activated" if staff_user.is_active else "deactivated"
    messages.success(request, f"Staff member {staff_user.get_full_name()} {state}.")
    return redirect('adminportal:staff_list')


# ---------- COURSE MANAGEMENT ----------

@role_required(CustomUser.Role.ADMIN)
def course_list(request):
    courses = (
        Course.objects
        .prefetch_related('classgroups__lecturers__user')
        .order_by('name', 'id')
    )
    page_obj = paginate_queryset(request, courses)
    return render(request, 'adminportal/course_part/course_list.html', {
        'courses': page_obj,
        'page_obj': page_obj,
    })

@role_required(CustomUser.Role.ADMIN)
def add_course(request):
    if request.method == 'POST':
        form = CourseForm(request.POST)
        if form.is_valid():
            form.save()
            messages.success(request, "Course added successfully.")
            return redirect('adminportal:course_list')
    else:
        form = CourseForm()
    return render(request, 'adminportal/course_part/add_course.html', {'form': form})

@role_required(CustomUser.Role.ADMIN)
def edit_course(request, pk):
    course = get_object_or_404(
        Course.objects.prefetch_related('classgroups__lecturers__user', 'subjects'),
        pk=pk,
    )
    if request.method == 'POST':
        form = CourseForm(request.POST, instance=course)
        if form.is_valid():
            form.save()
            messages.success(request, "Course updated successfully.")
            return redirect('adminportal:course_list')
    else:
        form = CourseForm(instance=course)
    return render(request, 'adminportal/course_part/edit_course.html', {'form': form, 'course': course})

@require_POST
@role_required(CustomUser.Role.ADMIN)
def delete_course(request, pk):
    course = get_object_or_404(Course, pk=pk)
    name = course.name
    course.delete()
    messages.success(request, f"Course '{name}' deleted.")
    return redirect('adminportal:course_list')

@role_required(CustomUser.Role.ADMIN)
def assign_lecturer_classgroup(request, pk):
    classgroup = get_object_or_404(ClassGroup, pk=pk)
    if request.method == 'POST':
        form = AssignLecturersToClassGroupForm(request.POST, instance=classgroup)
        if form.is_valid():
            form.save()
            messages.success(request, "Lecturers assigned to class group successfully.")
            return redirect('adminportal:course_list')
    else:
        form = AssignLecturersToClassGroupForm(instance=classgroup)
    return render(request, 'adminportal/course_part/assign_lecturer_course.html', {
        'form': form,
        'classgroup': classgroup,
        'course': classgroup.course,
    })

@role_required(CustomUser.Role.ADMIN)
def export_courses(request):
    response = HttpResponse(content_type='text/csv')
    response['Content-Disposition'] = f'attachment; filename="courses_{slugify(str(request.user))}.csv"'

    writer = csv.writer(response)
    writer.writerow([
        'Course Name',
        'Course Code',
        'Subject(s)',
        'Class Group',
        'Academic Year',
        'Classroom',
        'Lecturers (names)',
        'Lecturers (emails)',
        'Number of Students'
    ])

    classgroups_qs = (
        ClassGroup.objects
        .prefetch_related('lecturers__user')
        .annotate(student_count=Count('enrollment', distinct=True))
        .order_by('name', 'id')
    )
    courses = (
        Course.objects
        .prefetch_related(
            'subjects',
            Prefetch('classgroups', queryset=classgroups_qs),
        )
        .order_by('name', 'id')
    )

    for course in courses:
        # Subjects info (comma-separated)
        subjects = list(course.subjects.all())
        subjects_str = ', '.join([f"{s.name} ({s.code})" for s in subjects]) if subjects else '-'

        classgroups = list(course.classgroups.all())
        if classgroups:
            for idx, cg in enumerate(classgroups):
                # Lecturer names and emails
                lecturers = list(cg.lecturers.all())
                lecturer_names = ', '.join([l.user.full_name for l in lecturers]) if lecturers else '-'
                lecturer_emails = ', '.join([l.user.email for l in lecturers]) if lecturers else '-'
                num_students = cg.student_count

                writer.writerow(csv_safe_row([
                    course.name if idx == 0 else '',     # Only show course name on first group
                    course.code if idx == 0 else '',     # Only show code on first group
                    subjects_str if idx == 0 else '',
                    cg.name,
                    cg.year,
                    cg.classroom or '-',
                    lecturer_names,
                    lecturer_emails,
                    num_students,
                ]))
        else:
            # No class groups
            writer.writerow(csv_safe_row([
                course.name,
                course.code,
                subjects_str,
                '-',
                '-',
                '-',
                '-',
                '-',
                '-',
            ]))
    return response


# ---------- DEPARTMENT MANAGEMENT ----------

@role_required(CustomUser.Role.ADMIN)
def department_list(request):
    departments = (
        Department.objects
        .annotate(course_count=Count('courses', distinct=True))
        .order_by('name', 'id')
    )
    page_obj = paginate_queryset(request, departments)
    return render(request, 'adminportal/department_part/department_list.html', {
        'departments': page_obj,
        'page_obj': page_obj,
    })

@role_required(CustomUser.Role.ADMIN)
def add_department(request):
    if request.method == 'POST':
        form = DepartmentForm(request.POST)
        if form.is_valid():
            form.save()
            messages.success(request, "Department added successfully.")
            return redirect('adminportal:department_list')
    else:
        form = DepartmentForm()
    return render(request, 'adminportal/department_part/add_department.html', {'form': form})

@role_required(CustomUser.Role.ADMIN)
def edit_department(request, pk):
    department = get_object_or_404(Department, pk=pk)
    if request.method == 'POST':
        form = DepartmentForm(request.POST, instance=department)
        if form.is_valid():
            form.save()
            messages.success(request, "Department updated successfully.")
            return redirect('adminportal:department_list')
    else:
        form = DepartmentForm(instance=department)
    return render(request, 'adminportal/department_part/edit_department.html', {
        'form': form,
        'department': department,
    })

@require_POST
@role_required(CustomUser.Role.ADMIN)
def delete_department(request, pk):
    department = get_object_or_404(Department, pk=pk)
    name = department.name
    department.delete()
    messages.success(request, f"Department '{name}' deleted.")
    return redirect('adminportal:department_list')

# ---------- ADD / EDIT / DELETE CLASSGROUP & SUBJECT ----------

@role_required(CustomUser.Role.ADMIN)
def add_classgroup(request):
    course_id = _parse_int(request.GET.get("course_id"))
    initial = {}
    if course_id is not None:
        course = Course.objects.filter(pk=course_id).first()
        if course:
            initial['course'] = course

    if request.method == "POST":
        form = ClassGroupForm(request.POST)
        if form.is_valid():
            classgroup = form.save()
            messages.success(request, f"Class group '{classgroup.name}' added successfully.")
            return redirect('adminportal:edit_course', pk=classgroup.course.pk)
    else:
        form = ClassGroupForm(initial=initial)
    return render(request, 'adminportal/course_part/add_classgroup.html', {'form': form})

@role_required(CustomUser.Role.ADMIN)
def add_subject(request):
    course_id = _parse_int(request.GET.get("course_id"))
    initial = {}
    if course_id is not None:
        course = Course.objects.filter(pk=course_id).first()
        if course:
            initial['course'] = course

    if request.method == "POST":
        form = SubjectForm(request.POST)
        if form.is_valid():
            subject = form.save()
            messages.success(request, f"Subject '{subject.name}' added successfully.")
            return redirect('adminportal:edit_course', pk=subject.course.pk)
    else:
        form = SubjectForm(initial=initial)
    return render(request, 'adminportal/course_part/add_subject.html', {'form': form})

@role_required(CustomUser.Role.ADMIN)
def edit_subject(request, pk):
    subject = get_object_or_404(Subject.objects.select_related('course'), pk=pk)
    if request.method == "POST":
        form = SubjectForm(request.POST, instance=subject)
        if form.is_valid():
            updated = form.save()
            messages.success(request, f"Subject '{updated.name}' updated successfully.")
            return redirect('adminportal:edit_course', pk=updated.course.pk)
    else:
        form = SubjectForm(instance=subject)
    return render(request, 'adminportal/course_part/edit_subject.html', {
        'form': form,
        'subject': subject,
    })

@require_POST
@role_required(CustomUser.Role.ADMIN)
def delete_subject(request, pk):
    subject = get_object_or_404(Subject.objects.select_related('course'), pk=pk)
    course_pk = subject.course.pk
    name = subject.name
    subject.delete()
    messages.success(request, f"Subject '{name}' deleted.")
    return redirect('adminportal:edit_course', pk=course_pk)


# ---------- CLASSGROUPS BY DEPARTMENT ----------
@role_required(CustomUser.Role.ADMIN)
def get_classgroups_by_department(request):
    department_id = _parse_int(request.GET.get("department"))
    if department_id is not None:
        classgroups = ClassGroup.objects.filter(department_id=department_id)
    else:
        classgroups = ClassGroup.objects.none()
    # Use the same form, but re-render just the class_group widget
    form = AddStudentForm(initial={"department": department_id})
    form.fields['class_group'].queryset = classgroups
    html = render_to_string('adminportal/student_part/_classgroup_dropdown.html', {'form': form})
    return HttpResponse(html)


@role_required(CustomUser.Role.ADMIN)
def edit_classgroup(request, pk):
    classgroup = get_object_or_404(ClassGroup, pk=pk)
    if request.method == "POST":
        form = ClassGroupForm(request.POST, instance=classgroup)
        if form.is_valid():
            form.save()
            messages.success(request, f"Class group '{classgroup.name}' updated successfully.")
            return redirect('adminportal:edit_course', pk=classgroup.course.pk)
    else:
        form = ClassGroupForm(instance=classgroup)
    return render(request, 'adminportal/course_part/edit_classgroup.html', {
        'form': form,
        'classgroup': classgroup,
        'course': classgroup.course,
    })

@require_POST
@role_required(CustomUser.Role.ADMIN)
def delete_classgroup(request, pk):
    classgroup = get_object_or_404(ClassGroup.objects.select_related('course'), pk=pk)
    course_pk = classgroup.course.pk
    name = classgroup.name
    classgroup.delete()
    messages.success(request, f"Class group '{name}' deleted.")
    return redirect('adminportal:edit_course', pk=course_pk)


# ---------- FEE MANAGEMENT ----------
@role_required(CustomUser.Role.ADMIN)
def fee_plan_list(request):
    q = request.GET.get("q", "").strip()
    raw_status = request.GET.get("status", "").strip()
    status = raw_status if raw_status in StudentFeePlan.Status.values else ""
    plans = (
        StudentFeePlan.objects
        .select_related("student__user")
        .all()
    )
    if q:
        plans = plans.filter(
            Q(student__user__full_name__icontains=q) |
            Q(student__user__email__icontains=q) |
            Q(description__icontains=q)
        )
    if status:
        plans = plans.filter(status=status)

    # quick aggregates for the page header
    aggregates = plans.aggregate(
        total=Sum("total_amount"),
        count=Count("id"),
    )

    page_obj = paginate_queryset(request, plans.order_by("-created_at", "-id"))

    context = {
        "plans": page_obj,
        "page_obj": page_obj,
        "q": q,
        "status": status,
        "aggregates": aggregates,
        "statuses": StudentFeePlan.Status.choices,
    }
    return render(request, "adminportal/student_part/fees/fee_plan_list.html", context)

@role_required(CustomUser.Role.ADMIN)
def export_fee_plans(request):
    q = request.GET.get("q", "").strip()
    raw_status = request.GET.get("status", "").strip()
    status = raw_status if raw_status in StudentFeePlan.Status.values else ""

    plans = (
        StudentFeePlan.objects
        .select_related("student__user")
        .prefetch_related("installments")
        .order_by("-created_at", "-id")
    )
    if q:
        plans = plans.filter(
            Q(student__user__full_name__icontains=q) |
            Q(student__user__email__icontains=q) |
            Q(description__icontains=q)
        )
    if status:
        plans = plans.filter(status=status)

    response = HttpResponse(content_type="text/csv")
    response["Content-Disposition"] = 'attachment; filename="fee_plans.csv"'
    writer = csv.writer(response)
    writer.writerow([
        "Student Name",
        "Email",
        "Description",
        "Start Date",
        "Months",
        "Total Amount (RM)",
        "Total Paid (RM)",
        "Balance (RM)",
        "Status",
    ])
    for plan in plans:
        insts = list(plan.installments.all())
        total_due = sum((i.amount for i in insts), Decimal("0.00")) if insts else plan.total_amount
        total_paid = sum((i.amount for i in insts if i.is_paid), Decimal("0.00")) if insts else Decimal("0.00")
        balance = total_due - total_paid
        writer.writerow(csv_safe_row([
            plan.student.user.get_full_name(),
            plan.student.user.email,
            plan.description or "-",
            plan.start_date.strftime("%Y-%m-%d") if plan.start_date else "-",
            plan.months,
            f"{total_due:.2f}",
            f"{total_paid:.2f}",
            f"{balance:.2f}",
            plan.get_status_display(),
        ]))
    return response

@role_required(CustomUser.Role.ADMIN)
def fee_plan_create(request):
    if request.method == "POST":
        form = FeePlanCreateForm(request.POST)
        if form.is_valid():
            plan = form.save()
            messages.success(request, "Fee plan created. You can now generate installments.")
            return redirect("adminportal:fee_plan_detail", plan_id=plan.id)
    else:
        form = FeePlanCreateForm()
    return render(request, "adminportal/student_part/fees/fee_plan_form.html", {
        "form": form,
        "creating_for_student": None,
        "editing_plan": None,
    })

@role_required(CustomUser.Role.ADMIN)
def fee_plan_create_for_student(request, student_id):
    student = get_object_or_404(Student.objects.select_related("user"), pk=student_id)
    if request.method == "POST":
        form = FeePlanCreateForStudentForm(request.POST)
        if form.is_valid():
            plan = form.save(commit=False)
            plan.student = student
            plan.save()
            messages.success(request, f"Fee plan created for {student.user.get_full_name()}.")
            return redirect("adminportal:fee_plan_detail", plan_id=plan.id)
    else:
        form = FeePlanCreateForStudentForm()
    return render(request, "adminportal/student_part/fees/fee_plan_form.html", {
        "form": form,
        "creating_for_student": student,
        "editing_plan": None,
    })

@role_required(CustomUser.Role.ADMIN)
def fee_plan_edit(request, plan_id):
    plan = get_object_or_404(StudentFeePlan.objects.select_related("student__user"), pk=plan_id)
    if request.method == "POST":
        form = FeePlanCreateForStudentForm(request.POST, instance=plan)
        if form.is_valid():
            form.save()
            messages.success(
                request,
                "Fee plan updated. Click 'Generate / Update Installments' if you changed amount, months, or start date.",
            )
            return redirect("adminportal:fee_plan_detail", plan_id=plan.id)
    else:
        form = FeePlanCreateForStudentForm(instance=plan)
    return render(request, "adminportal/student_part/fees/fee_plan_form.html", {
        "form": form,
        "creating_for_student": None,
        "editing_plan": plan,
    })

@require_POST
@role_required(CustomUser.Role.ADMIN)
def fee_plan_delete(request, plan_id):
    plan = get_object_or_404(StudentFeePlan, pk=plan_id)
    plan.delete()
    messages.success(request, "Fee plan deleted.")
    return redirect("adminportal:fee_plan_list")

@role_required(CustomUser.Role.ADMIN)
def fee_plan_detail(request, plan_id):
    plan = get_object_or_404(
        StudentFeePlan.objects.select_related("student__user").prefetch_related("installments"),
        pk=plan_id
    )

    # Inline update of a single installment (optional UX)
    if request.method == "POST":
        inst_id = _parse_int(request.POST.get("installment_id"))
        if inst_id is not None:
            inst = get_object_or_404(StudentFeeInstallment, pk=inst_id, plan=plan)
            form = InstallmentUpdateForm(request.POST, instance=inst)
            if form.is_valid():
                obj = form.save(commit=False)
                if obj.is_paid and not obj.paid_date:
                    obj.paid_date = timezone.localdate()
                obj.save()
                messages.success(request, f"Installment #{inst.sequence_no} updated.")
                return redirect("adminportal:fee_plan_detail", plan_id=plan.id)
        messages.error(request, "Invalid form submission.")

    # Derived amounts (computed in Python from prefetched installments)
    installments = list(plan.installments.all())
    total_due = sum(i.amount for i in installments)
    total_paid = sum(i.amount for i in installments if i.is_paid)
    balance = total_due - total_paid

    context = {
        "plan": plan,
        "installments": installments,
        "installment_form": InstallmentUpdateForm(),
        "total_due": total_due,
        "total_paid": total_paid,
        "balance": balance,
    }
    return render(request, "adminportal/student_part/fees/fee_plan_detail.html", context)

@require_POST
@role_required(CustomUser.Role.ADMIN)
def fee_plan_generate_installments(request, plan_id):
    plan = get_object_or_404(StudentFeePlan, pk=plan_id)
    created = plan.ensure_installments()
    messages.success(request, f"Installments generated/updated ({created} rows).")
    return redirect("adminportal:fee_plan_detail", plan_id=plan.id)

@require_POST
@role_required(CustomUser.Role.ADMIN)
def installment_toggle_paid(request, pk):
    inst = get_object_or_404(StudentFeeInstallment.objects.select_related("plan"), pk=pk)
    inst.is_paid = not inst.is_paid
    inst.paid_date = timezone.localdate() if inst.is_paid else None
    inst.save(update_fields=["is_paid", "paid_date"])
    messages.success(request, f"Installment #{inst.sequence_no} is now {'PAID' if inst.is_paid else 'UNPAID'}.")
    return redirect("adminportal:fee_plan_detail", plan_id=inst.plan_id)


# ---------- TIMETABLE MANAGEMENT ----------
@role_required(CustomUser.Role.ADMIN)
def timetable_list(request):
    classgroup_id = _parse_int(request.GET.get("classgroup"))
    day_val = _parse_int(request.GET.get("day"))
    if day_val is not None and day_val not in TimetableSlot.DayOfWeek.values:
        day_val = None

    slots = (
        TimetableSlot.objects
        .select_related("class_group__course", "subject", "lecturer__user")
        .order_by("day_of_week", "start_time", "class_group__name", "id")
    )
    if classgroup_id is not None:
        slots = slots.filter(class_group_id=classgroup_id)
    if day_val is not None:
        slots = slots.filter(day_of_week=day_val)

    page_obj = paginate_queryset(request, slots)
    return render(request, "adminportal/timetable_part/timetable_list.html", {
        "slots": page_obj,
        "page_obj": page_obj,
        "classgroups": ClassGroup.objects.select_related("course").order_by("course__code", "name"),
        "days": TimetableSlot.DayOfWeek.choices,
        "selected_classgroup": str(classgroup_id) if classgroup_id is not None else "",
        "selected_day": str(day_val) if day_val is not None else "",
    })


@role_required(CustomUser.Role.ADMIN)
def add_timetable_slot(request):
    initial = {}
    cg_id = _parse_int(request.GET.get("classgroup"))
    if cg_id is not None:
        cg = ClassGroup.objects.filter(pk=cg_id).first()
        if cg:
            initial["class_group"] = cg

    if request.method == "POST":
        form = TimetableSlotForm(request.POST)
        if form.is_valid():
            form.save()
            messages.success(request, "Timetable slot added successfully.")
            return redirect("adminportal:timetable_list")
    else:
        form = TimetableSlotForm(initial=initial)

    return render(request, "adminportal/timetable_part/timetable_form.html", {
        "form": form,
        "editing_slot": None,
    })


@role_required(CustomUser.Role.ADMIN)
def edit_timetable_slot(request, pk):
    slot = get_object_or_404(TimetableSlot, pk=pk)
    if request.method == "POST":
        form = TimetableSlotForm(request.POST, instance=slot)
        if form.is_valid():
            form.save()
            messages.success(request, "Timetable slot updated successfully.")
            return redirect("adminportal:timetable_list")
    else:
        form = TimetableSlotForm(instance=slot)

    return render(request, "adminportal/timetable_part/timetable_form.html", {
        "form": form,
        "editing_slot": slot,
    })


@require_POST
@role_required(CustomUser.Role.ADMIN)
def delete_timetable_slot(request, pk):
    slot = get_object_or_404(TimetableSlot, pk=pk)
    slot.delete()
    messages.success(request, "Timetable slot deleted.")
    return redirect("adminportal:timetable_list")