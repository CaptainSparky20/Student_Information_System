from django.urls import path
from django.shortcuts import redirect
from . import views

app_name = 'adminportal'


def redirect_to_unified_login(request):
    return redirect('accounts:login')


urlpatterns = [
    # Redirect to unified login
    path('login/', redirect_to_unified_login, name='login'),

    # Lecturer management pages
    path('lecturers/', views.lecturer_list, name='lecturer_list'),
    path('lecturers/add/', views.add_lecturer, name='add_lecturer'),
    path('lecturers/<int:pk>/edit/', views.edit_lecturer, name='edit_lecturer'),
    path('lecturers/<int:pk>/toggle-active/', views.toggle_lecturer_active, name='toggle_lecturer_active'),
    path('lecturers/export/', views.export_lecturers, name='export_lecturers'),

    # Student management pages
    path('students/', views.student_list, name='student_list'),
    path('students/add/', views.add_student, name='add_student'),
    path('students/classgroups_by_department/', views.get_classgroups_by_department, name='get_classgroups_by_department'),
    path('students/export/', views.export_students, name='export_students'),
    path('students/<int:pk>/', views.student_detail, name='student_detail'),
    path('students/<int:pk>/edit/', views.student_edit, name='student_edit'),
    path('students/<int:pk>/enroll/', views.enroll_student, name='enroll_student'),
    path('students/<int:pk>/unenroll/<int:enrollment_id>/', views.unenroll_student, name='unenroll_student'),
    path('students/<int:pk>/toggle-active/', views.toggle_student_active, name='toggle_student_active'),

    # Staff management pages
    path('staff/', views.staff_list, name='staff_list'),
    path('staff/add/', views.add_staff, name='add_staff'),
    path('staff/<int:pk>/edit/', views.edit_staff, name='edit_staff'),
    path('staff/<int:pk>/toggle-active/', views.toggle_staff_active, name='toggle_staff_active'),

    # Course, ClassGroup & Subject management pages
    path('courses/', views.course_list, name='course_list'),
    path('courses/add/', views.add_course, name='add_course'),
    path('courses/<int:pk>/edit/', views.edit_course, name='edit_course'),
    path('courses/<int:pk>/delete/', views.delete_course, name='delete_course'),
    path('courses/export/', views.export_courses, name='export_courses'),

    path('classgroup/add/', views.add_classgroup, name='add_classgroup'),
    path('classgroup/<int:pk>/edit/', views.edit_classgroup, name='edit_classgroup'),
    path('classgroup/<int:pk>/delete/', views.delete_classgroup, name='delete_classgroup'),
    path('classgroup/<int:pk>/assign-lecturers/', views.assign_lecturer_classgroup, name='assign_lecturer_classgroup'),

    path('subject/add/', views.add_subject, name='add_subject'),
    path('subject/<int:pk>/edit/', views.edit_subject, name='edit_subject'),
    path('subject/<int:pk>/delete/', views.delete_subject, name='delete_subject'),

    # Department management pages
    path('departments/', views.department_list, name='department_list'),
    path('departments/add/', views.add_department, name='add_department'),
    path('departments/<int:pk>/edit/', views.edit_department, name='edit_department'),
    path('departments/<int:pk>/delete/', views.delete_department, name='delete_department'),

    # Fee management pages
    path("fees/", views.fee_plan_list, name="fee_plan_list"),
    path("fees/export/", views.export_fee_plans, name="export_fee_plans"),
    path("fees/new/", views.fee_plan_create, name="fee_plan_create"),
    path("fees/student/<int:student_id>/new/", views.fee_plan_create_for_student, name="fee_plan_create_for_student"),
    path("fees/plan/<int:plan_id>/", views.fee_plan_detail, name="fee_plan_detail"),
    path("fees/plan/<int:plan_id>/edit/", views.fee_plan_edit, name="fee_plan_edit"),
    path("fees/plan/<int:plan_id>/delete/", views.fee_plan_delete, name="fee_plan_delete"),
    path("fees/plan/<int:plan_id>/generate/", views.fee_plan_generate_installments, name="fee_plan_generate_installments"),
    path("fees/installment/<int:pk>/toggle/", views.installment_toggle_paid, name="installment_toggle_paid"),

    # Timetable management pages
    path("timetable/", views.timetable_list, name="timetable_list"),
    path("timetable/add/", views.add_timetable_slot, name="add_timetable_slot"),
    path("timetable/<int:pk>/edit/", views.edit_timetable_slot, name="edit_timetable_slot"),
    path("timetable/<int:pk>/delete/", views.delete_timetable_slot, name="delete_timetable_slot"),
]
