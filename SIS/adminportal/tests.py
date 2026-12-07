from datetime import date
from decimal import Decimal

from django.test import TestCase, override_settings
from django.urls import reverse

from accounts.models import CustomUser
from core.models import (
    ClassGroup,
    Course,
    Department,
    Enrollment,
    Lecturer,
    Student,
    StudentFeePlan,
)


@override_settings(PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"])
class AdminPortalTests(TestCase):
    def setUp(self):
        self.dept = Department.objects.create(name="Engineering")
        self.course = Course.objects.create(name="Computer Science", code="CS101", department=self.dept)
        self.classgroup = ClassGroup.objects.create(name="CS4D", department=self.dept, course=self.course, year=2026)

        self.admin_user = CustomUser.objects.create_superuser(
            email="admin@example.com",
            password="AdminPass!2026",
            identity_card_number="800101-14-0001",
            full_name="Site Admin",
            short_name="Admin",
        )
        self.lecturer_user = CustomUser.objects.create_user(
            email="lec@example.com",
            password="LecPass!2026",
            identity_card_number="850101-14-0002",
            full_name="Dr Siti",
            short_name="Siti",
            role=CustomUser.Role.LECTURER,
            department=self.dept,
        )
        self.student_user = CustomUser.objects.create_user(
            email="stu@example.com",
            password="StuPass!2026",
            identity_card_number="020101-14-0003",
            full_name="Ahmad Ali",
            short_name="Ahmad",
            role=CustomUser.Role.STUDENT,
            department=self.dept,
        )
        self.student_profile = Student.objects.get(user=self.student_user)
        Enrollment.objects.create(student=self.student_profile, class_group=self.classgroup)

    def test_previously_unprotected_admin_routes_require_admin_role(self):
        protected_urls = [
            reverse("adminportal:lecturer_list"),
            reverse("adminportal:export_lecturers"),
            reverse("adminportal:enroll_student", args=[self.student_user.pk]),
            reverse("adminportal:export_students"),
            reverse("adminportal:student_list"),
            reverse("adminportal:fee_plan_list"),
        ]
        # Unauthenticated -> redirected to login
        for url in protected_urls:
            resp = self.client.get(url)
            self.assertEqual(resp.status_code, 302, f"Expected redirect for anonymous GET {url}")
            self.assertIn(reverse("accounts:login"), resp.url)

        # Student -> 403 Forbidden
        self.client.force_login(self.student_user)
        for url in protected_urls:
            resp = self.client.get(url)
            self.assertEqual(resp.status_code, 403, f"Expected 403 for student GET {url}")

        # Lecturer -> 403 Forbidden
        self.client.force_login(self.lecturer_user)
        for url in protected_urls:
            resp = self.client.get(url)
            self.assertEqual(resp.status_code, 403, f"Expected 403 for lecturer GET {url}")

    def test_add_lecturer_requires_strong_password_and_filters_by_department(self):
        self.client.force_login(self.admin_user)
        url = reverse("adminportal:add_lecturer")

        # Weak / missing password rejected
        resp = self.client.post(url, {
            "full_name": "Prof Weak",
            "short_name": "Weak",
            "identity_card_number": "860101-14-1111",
            "email": "weak@example.com",
            "password": "123",
            "confirm_password": "123",
            "department": self.dept.id,
            "date_joined": "2026-01-15",
        })
        self.assertEqual(resp.status_code, 200)
        self.assertFalse(CustomUser.objects.filter(email="weak@example.com").exists())

        # Valid submission succeeds and stores canonical fields on CustomUser
        resp = self.client.post(url, {
            "full_name": "Prof Strong",
            "short_name": "Strong",
            "identity_card_number": "860101-14-2222",
            "email": "strong@example.com",
            "password": "VeryStrongPassword!2026",
            "confirm_password": "VeryStrongPassword!2026",
            "department": self.dept.id,
            "phone_number": "012-3456789",
            "date_joined": "2026-01-15",
        })
        self.assertRedirects(resp, reverse("adminportal:lecturer_list"))
        lec_user = CustomUser.objects.get(email="strong@example.com")
        self.assertTrue(Lecturer.objects.filter(user=lec_user).exists())
        self.assertEqual(lec_user.department, self.dept)
        self.assertEqual(lec_user.phone_number, "012-3456789")

        # Department filter finds the new lecturer
        list_resp = self.client.get(reverse("adminportal:lecturer_list"), {"department": self.dept.id})
        self.assertEqual(list_resp.status_code, 200)
        self.assertContains(list_resp, "Prof Strong")

    def test_add_student_requires_strong_password_and_creates_enrollment(self):
        self.client.force_login(self.admin_user)
        url = reverse("adminportal:add_student")

        # Missing password rejected (no silent password123 fallback)
        resp = self.client.post(url, {
            "full_name": "Blank Pass Student",
            "identity_card_number": "030101-14-1111",
            "email": "blank@example.com",
            "department": self.dept.id,
            "class_group": self.classgroup.id,
        })
        self.assertEqual(resp.status_code, 200)
        self.assertFalse(CustomUser.objects.filter(email="blank@example.com").exists())

        # Valid student creation
        resp = self.client.post(url, {
            "full_name": "Nur Aina",
            "short_name": "Aina",
            "identity_card_number": "030101-14-2222",
            "email": "aina@example.com",
            "password": "StudentSecure!2026",
            "confirm_password": "StudentSecure!2026",
            "department": self.dept.id,
            "class_group": self.classgroup.id,
            "phone_number": "019-1112222",
        })
        self.assertRedirects(resp, reverse("adminportal:student_list"))
        user = CustomUser.objects.get(email="aina@example.com")
        stu = Student.objects.get(user=user)
        self.assertEqual(stu.class_group, self.classgroup)
        self.assertTrue(Enrollment.objects.filter(student=stu, class_group=self.classgroup).exists())

    def test_student_detail_and_edit_render_and_do_not_shadow_admin_user(self):
        self.client.force_login(self.admin_user)
        detail_resp = self.client.get(reverse("adminportal:student_detail", args=[self.student_user.pk]))
        self.assertEqual(detail_resp.status_code, 200)
        self.assertContains(detail_resp, "Admin Dashboard")
        self.assertContains(detail_resp, "Ahmad Ali")

        edit_url = reverse("adminportal:student_edit", args=[self.student_user.pk])
        edit_get = self.client.get(edit_url)
        self.assertEqual(edit_get.status_code, 200)
        self.assertContains(edit_get, "Edit Student")

        edit_post = self.client.post(edit_url, {
            "full_name": "Ahmad Ali Updated",
            "short_name": "Ahmad",
            "email": "stu@example.com",
            "department": self.dept.id,
            "phone_number": "012-9998888",
            "address": "Kuala Lumpur",
            "emergency_name": "Parent Name",
        })
        self.assertRedirects(edit_post, reverse("adminportal:student_detail", args=[self.student_user.pk]))
        self.student_user.refresh_from_db()
        self.student_profile.refresh_from_db()
        self.assertEqual(self.student_user.full_name, "Ahmad Ali Updated")
        self.assertEqual(self.student_user.phone_number, "012-9998888")
        self.assertEqual(self.student_profile.emergency_name, "Parent Name")

    def test_htmx_classgroup_dropdown_and_invalid_query_params(self):
        self.client.force_login(self.admin_user)
        resp = self.client.get(reverse("adminportal:get_classgroups_by_department"), {"department": self.dept.id})
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "CS4D")

        # Invalid non-integer filters should not 500 or inject raw XSS into x-data
        xss_payload = "'+alert(1)+'"
        resp_bad_htmx = self.client.get(reverse("adminportal:get_classgroups_by_department"), {"department": xss_payload})
        self.assertEqual(resp_bad_htmx.status_code, 200)

        resp_list = self.client.get(reverse("adminportal:student_list"), {"department": xss_payload, "classgroup": xss_payload})
        self.assertEqual(resp_list.status_code, 200)
        self.assertNotIn("alert(1)", resp_list.content.decode())

        resp_fees = self.client.get(reverse("adminportal:fee_plan_list"), {"status": xss_payload})
        self.assertEqual(resp_fees.status_code, 200)
        self.assertNotIn("alert(1)", resp_fees.content.decode())

    def test_fee_plan_mutations_require_post_and_generate_installments(self):
        self.client.force_login(self.admin_user)
        plan = StudentFeePlan.objects.create(
            student=self.student_profile,
            description="Tuition Fee",
            total_amount=Decimal("1000.00"),
            months=3,
            start_date=date(2026, 1, 1),
            status=StudentFeePlan.Status.ACTIVE,
        )

        gen_url = reverse("adminportal:fee_plan_generate_installments", args=[plan.id])
        self.assertEqual(self.client.get(gen_url).status_code, 405)

        resp = self.client.post(gen_url)
        self.assertRedirects(resp, reverse("adminportal:fee_plan_detail", args=[plan.id]))
        installments = list(plan.installments.order_by("sequence_no"))
        self.assertEqual(len(installments), 3)
        self.assertEqual(sum(i.amount for i in installments), Decimal("1000.00"))

        toggle_url = reverse("adminportal:installment_toggle_paid", args=[installments[0].id])
        self.assertEqual(self.client.get(toggle_url).status_code, 405)

        resp_toggle = self.client.post(toggle_url)
        self.assertRedirects(resp_toggle, reverse("adminportal:fee_plan_detail", args=[plan.id]))
        installments[0].refresh_from_db()
        self.assertTrue(installments[0].is_paid)

    def test_csv_exports_and_admin_search(self):
        self.client.force_login(self.admin_user)
        # Ensure null date_joined doesn't crash export_students
        self.student_user.date_joined = None
        self.student_user.save(update_fields=["date_joined"])

        for name in ("adminportal:export_students", "adminportal:export_lecturers", "adminportal:export_courses"):
            resp = self.client.get(reverse(name))
            self.assertEqual(resp.status_code, 200)
            self.assertIn("text/csv", resp["Content-Type"])

        # Django Admin LecturerUser search works via department__name
        admin_search = self.client.get(reverse("admin:accounts_lectureruser_changelist"), {"q": "Engineering"})
        self.assertEqual(admin_search.status_code, 200)
        self.assertContains(admin_search, "Dr Siti")

    def test_export_courses_avoids_n_plus_one_and_sanitizes_csv(self):
        import csv
        import io
        from django.db import connection
        from django.test.utils import CaptureQueriesContext
        from core.models import Subject

        self.client.force_login(self.admin_user)
        lec = Lecturer.objects.get(user=self.lecturer_user)
        self.classgroup.lecturers.add(lec)
        Subject.objects.create(course=self.course, name="Algorithms", code="CS101A")

        url = reverse("adminportal:export_courses")
        with CaptureQueriesContext(connection) as baseline_queries:
            resp1 = self.client.get(url)
        self.assertEqual(resp1.status_code, 200)

        # Add 5 more courses with subjects, classgroups, lecturers, and enrollments
        for idx in range(5):
            course = Course.objects.create(
                name=f"=FormulaCourse{idx}" if idx == 0 else f"Extra Course {idx}",
                code=f"EX{idx:03d}",
                department=self.dept,
            )
            Subject.objects.create(course=course, name=f"Sub {idx}", code=f"SUB{idx}")
            cg = ClassGroup.objects.create(
                name=f"CG-{idx}",
                department=self.dept,
                course=course,
                year=2026,
            )
            cg.lecturers.add(lec)
            Enrollment.objects.create(student=self.student_profile, class_group=cg)

        with CaptureQueriesContext(connection) as scaled_queries:
            resp2 = self.client.get(url)
        self.assertEqual(resp2.status_code, 200)
        # Constant query count regardless of number of courses/classgroups
        self.assertEqual(len(scaled_queries), len(baseline_queries))

        rows = list(csv.reader(io.StringIO(resp2.content.decode("utf-8"))))
        course_names = [row[0] for row in rows[1:]]
        self.assertIn("'=FormulaCourse0", course_names)
        self.assertNotIn("=FormulaCourse0", course_names)

    def test_admin_list_views_paginate_and_preserve_query_params(self):
        self.client.force_login(self.admin_user)

        # Create 27 additional students (28 total -> 2 pages of 25 and 3)
        for i in range(27):
            CustomUser.objects.create_user(
                email=f"paged{i:02d}@example.com",
                password="PagedPass!2026",
                identity_card_number=f"0401{i:02d}-14-0001",
                full_name=f"Paged Student {i:02d}",
                short_name=f"Paged{i:02d}",
                role=CustomUser.Role.STUDENT,
                department=self.dept,
            )

        resp_p1 = self.client.get(reverse("adminportal:student_list"), {"q": "Paged"})
        self.assertEqual(resp_p1.status_code, 200)
        self.assertEqual(len(resp_p1.context["page_obj"]), 25)
        self.assertEqual(resp_p1.context["page_obj"].paginator.num_pages, 2)
        self.assertContains(resp_p1, "q=Paged")
        self.assertContains(resp_p1, "page=2")

        resp_p2 = self.client.get(reverse("adminportal:student_list"), {"q": "Paged", "page": 2})
        self.assertEqual(resp_p2.status_code, 200)
        self.assertEqual(len(resp_p2.context["page_obj"]), 2)

        # Verify other paginated admin list views render with page_obj
        for name in (
            "adminportal:lecturer_list",
            "adminportal:staff_list",
            "adminportal:course_list",
            "adminportal:department_list",
            "adminportal:fee_plan_list",
        ):
            resp = self.client.get(reverse(name))
            self.assertEqual(resp.status_code, 200, f"Expected 200 for {name}")
            self.assertIn("page_obj", resp.context)

    def test_lecturer_filter_bar_and_student_detail_fee_plans_and_emergency(self):
        self.client.force_login(self.admin_user)
        lec_resp = self.client.get(
            reverse("adminportal:lecturer_list"),
            {"q": "Siti", "department": self.dept.id},
        )
        self.assertEqual(lec_resp.status_code, 200)
        self.assertContains(lec_resp, 'name="department"')
        self.assertContains(lec_resp, "Dr Siti")

        self.student_profile.emergency_name = "Ibu Ahmad"
        self.student_profile.emergency_relation = "Mother"
        self.student_profile.emergency_phone = "019-9990000"
        self.student_profile.save()
        plan = StudentFeePlan.objects.create(
            student=self.student_profile,
            description="Registration Fee",
            total_amount=Decimal("250.00"),
            months=1,
            start_date=date(2026, 2, 1),
            status=StudentFeePlan.Status.ACTIVE,
        )

        detail_resp = self.client.get(reverse("adminportal:student_detail", args=[self.student_user.pk]))
        self.assertEqual(detail_resp.status_code, 200)
        self.assertContains(detail_resp, "Ibu Ahmad")
        self.assertContains(detail_resp, "Registration Fee")
        self.assertContains(detail_resp, reverse("adminportal:fee_plan_detail", args=[plan.id]))
        self.assertContains(detail_resp, "No parent/guardian linked.")

    def test_lecturer_edit_assign_subjects_and_toggle_active(self):
        from core.models import Subject

        self.client.force_login(self.admin_user)
        lec = Lecturer.objects.get(user=self.lecturer_user)
        subj = Subject.objects.create(course=self.course, name="Databases", code="CS202")

        edit_url = reverse("adminportal:edit_lecturer", args=[lec.pk])
        self.assertEqual(self.client.get(edit_url).status_code, 200)

        post_resp = self.client.post(edit_url, {
            "full_name": "Dr Siti Updated",
            "short_name": "Siti",
            "email": self.lecturer_user.email,
            "department": self.dept.id,
            "phone_number": "012-7778888",
            "address": "Putrajaya",
            "is_active": "on",
            "subjects": [subj.id],
        })
        self.assertRedirects(post_resp, reverse("adminportal:lecturer_list"))
        self.lecturer_user.refresh_from_db()
        self.assertEqual(self.lecturer_user.full_name, "Dr Siti Updated")
        self.assertIn(subj, lec.subjects.all())

        # Toggle active requires POST
        toggle_url = reverse("adminportal:toggle_lecturer_active", args=[lec.pk])
        self.assertEqual(self.client.get(toggle_url).status_code, 405)
        self.assertRedirects(self.client.post(toggle_url), reverse("adminportal:lecturer_list"))
        self.lecturer_user.refresh_from_db()
        self.assertFalse(self.lecturer_user.is_active)

    def test_student_unenroll_and_toggle_active(self):
        self.client.force_login(self.admin_user)
        enr = Enrollment.objects.get(student=self.student_profile, class_group=self.classgroup)

        unenroll_url = reverse("adminportal:unenroll_student", args=[self.student_user.pk, enr.id])
        self.assertEqual(self.client.get(unenroll_url).status_code, 405)
        self.assertRedirects(
            self.client.post(unenroll_url),
            reverse("adminportal:student_detail", args=[self.student_user.pk]),
        )
        self.assertFalse(Enrollment.objects.filter(pk=enr.id).exists())

        toggle_url = reverse("adminportal:toggle_student_active", args=[self.student_user.pk])
        self.assertEqual(self.client.get(toggle_url).status_code, 405)
        self.assertRedirects(
            self.client.post(toggle_url),
            reverse("adminportal:student_detail", args=[self.student_user.pk]),
        )
        self.student_user.refresh_from_db()
        self.assertFalse(self.student_user.is_active)

    def test_staff_crud_enforces_superuser_and_prevents_self_deactivate(self):
        staff = CustomUser.objects.create_user(
            email="staff2@example.com",
            password="Staff2Pass!2026",
            identity_card_number="800202-14-0009",
            full_name="Regular Admin",
            short_name="RegAdmin",
            role=CustomUser.Role.ADMIN,
            department=self.dept,
        )
        # Non-superuser admin cannot edit or toggle staff
        self.client.force_login(staff)
        self.assertEqual(self.client.get(reverse("adminportal:edit_staff", args=[staff.pk])).status_code, 403)
        self.assertEqual(self.client.post(reverse("adminportal:toggle_staff_active", args=[self.admin_user.pk])).status_code, 403)

        # Superuser can edit & toggle other staff, but cannot deactivate themselves
        self.client.force_login(self.admin_user)
        edit_url = reverse("adminportal:edit_staff", args=[staff.pk])
        self.assertEqual(self.client.get(edit_url).status_code, 200)
        resp = self.client.post(edit_url, {
            "full_name": "Regular Admin Updated",
            "short_name": "RegAdmin",
            "email": staff.email,
            "department": self.dept.id,
            "phone_number": "011-0001111",
        })
        self.assertRedirects(resp, reverse("adminportal:staff_list"))
        staff.refresh_from_db()
        self.assertEqual(staff.full_name, "Regular Admin Updated")

        self.assertRedirects(
            self.client.post(reverse("adminportal:toggle_staff_active", args=[staff.pk])),
            reverse("adminportal:staff_list"),
        )
        staff.refresh_from_db()
        self.assertFalse(staff.is_active)

        # Self-deactivation blocked
        self.client.post(reverse("adminportal:toggle_staff_active", args=[self.admin_user.pk]))
        self.admin_user.refresh_from_db()
        self.assertTrue(self.admin_user.is_active)

    def test_department_course_classgroup_subject_and_fee_plan_crud(self):
        import csv
        import io
        from core.models import Subject

        self.client.force_login(self.admin_user)

        # Department edit & delete
        dept2 = Department.objects.create(name="Arts")
        edit_dept_url = reverse("adminportal:edit_department", args=[dept2.pk])
        self.assertEqual(self.client.get(edit_dept_url).status_code, 200)
        self.assertRedirects(self.client.post(edit_dept_url, {"name": "Fine Arts"}), reverse("adminportal:department_list"))
        dept2.refresh_from_db()
        self.assertEqual(dept2.name, "Fine Arts")

        del_dept_url = reverse("adminportal:delete_department", args=[dept2.pk])
        self.assertEqual(self.client.get(del_dept_url).status_code, 405)
        self.assertRedirects(self.client.post(del_dept_url), reverse("adminportal:department_list"))
        self.assertFalse(Department.objects.filter(pk=dept2.pk).exists())

        # Subject edit & delete
        subj = Subject.objects.create(course=self.course, name="Intro", code="CS100")
        edit_subj_url = reverse("adminportal:edit_subject", args=[subj.pk])
        self.assertEqual(self.client.get(edit_subj_url).status_code, 200)
        self.assertRedirects(
            self.client.post(edit_subj_url, {"name": "Intro Updated", "code": "CS100", "course": self.course.id, "description": "Core"}),
            reverse("adminportal:edit_course", args=[self.course.pk]),
        )
        subj.refresh_from_db()
        self.assertEqual(subj.name, "Intro Updated")

        del_subj_url = reverse("adminportal:delete_subject", args=[subj.pk])
        self.assertEqual(self.client.get(del_subj_url).status_code, 405)
        self.assertRedirects(self.client.post(del_subj_url), reverse("adminportal:edit_course", args=[self.course.pk]))
        self.assertFalse(Subject.objects.filter(pk=subj.pk).exists())

        # ClassGroup delete & Course delete
        course2 = Course.objects.create(name="Temp Course", code="TMP1", department=self.dept)
        cg2 = ClassGroup.objects.create(name="TMP-1A", department=self.dept, course=course2, year=2026)
        del_cg_url = reverse("adminportal:delete_classgroup", args=[cg2.pk])
        self.assertEqual(self.client.get(del_cg_url).status_code, 405)
        self.assertRedirects(self.client.post(del_cg_url), reverse("adminportal:edit_course", args=[course2.pk]))
        self.assertFalse(ClassGroup.objects.filter(pk=cg2.pk).exists())

        del_course_url = reverse("adminportal:delete_course", args=[course2.pk])
        self.assertEqual(self.client.get(del_course_url).status_code, 405)
        self.assertRedirects(self.client.post(del_course_url), reverse("adminportal:course_list"))
        self.assertFalse(Course.objects.filter(pk=course2.pk).exists())

        # Fee plan edit, CSV export, and delete
        plan = StudentFeePlan.objects.create(
            student=self.student_profile,
            description="=TuitionPlan",
            total_amount=Decimal("600.00"),
            months=3,
            start_date=date(2026, 1, 1),
            status=StudentFeePlan.Status.DRAFT,
        )
        plan.ensure_installments()
        edit_plan_url = reverse("adminportal:fee_plan_edit", args=[plan.id])
        self.assertEqual(self.client.get(edit_plan_url).status_code, 200)
        self.assertRedirects(
            self.client.post(edit_plan_url, {
                "description": "=TuitionPlanUpdated",
                "total_amount": "900.00",
                "months": "3",
                "start_date": "2026-01-01",
                "status": StudentFeePlan.Status.ACTIVE,
            }),
            reverse("adminportal:fee_plan_detail", args=[plan.id]),
        )
        plan.refresh_from_db()
        self.assertEqual(plan.status, StudentFeePlan.Status.ACTIVE)

        csv_resp = self.client.get(reverse("adminportal:export_fee_plans"), {"status": "active"})
        self.assertEqual(csv_resp.status_code, 200)
        rows = list(csv.reader(io.StringIO(csv_resp.content.decode("utf-8"))))
        self.assertEqual(rows[1][2], "'=TuitionPlanUpdated")

        del_plan_url = reverse("adminportal:fee_plan_delete", args=[plan.id])
        self.assertEqual(self.client.get(del_plan_url).status_code, 405)
        self.assertRedirects(self.client.post(del_plan_url), reverse("adminportal:fee_plan_list"))
        self.assertFalse(StudentFeePlan.objects.filter(pk=plan.id).exists())

    def test_timetable_crud_filtering_overlap_and_role_guards(self):
        from core.models import Subject, TimetableSlot

        subj = Subject.objects.create(course=self.course, name="Operating Systems", code="CS301")
        lec = Lecturer.objects.get(user=self.lecturer_user)
        list_url = reverse("adminportal:timetable_list")
        add_url = reverse("adminportal:add_timetable_slot")

        # Non-admin roles blocked with 403
        for non_admin in (self.student_user, self.lecturer_user):
            self.client.force_login(non_admin)
            self.assertEqual(self.client.get(list_url).status_code, 403)
            self.assertEqual(self.client.get(add_url).status_code, 403)

        self.client.force_login(self.admin_user)
        self.assertEqual(self.client.get(add_url).status_code, 200)

        # Create slot
        create_resp = self.client.post(add_url, {
            "class_group": self.classgroup.id,
            "subject": subj.id,
            "lecturer": lec.id,
            "day_of_week": TimetableSlot.DayOfWeek.TUESDAY,
            "start_time": "09:00",
            "end_time": "11:00",
            "room": "Lab 3",
        })
        self.assertRedirects(create_resp, list_url)
        slot = TimetableSlot.objects.get(class_group=self.classgroup, subject=subj)
        self.assertEqual(slot.room, "Lab 3")

        # Overlapping slot rejected with 200 & error
        overlap_resp = self.client.post(add_url, {
            "class_group": self.classgroup.id,
            "subject": subj.id,
            "lecturer": lec.id,
            "day_of_week": TimetableSlot.DayOfWeek.TUESDAY,
            "start_time": "10:00",
            "end_time": "12:00",
            "room": "Lab 4",
        })
        self.assertEqual(overlap_resp.status_code, 200)
        self.assertContains(overlap_resp, "overlaps")
        self.assertEqual(TimetableSlot.objects.count(), 1)

        # Filtering & malformed query params
        filtered = self.client.get(list_url, {"classgroup": self.classgroup.id, "day": TimetableSlot.DayOfWeek.TUESDAY})
        self.assertEqual(filtered.status_code, 200)
        self.assertIn("page_obj", filtered.context)
        self.assertContains(filtered, "CS301")
        self.assertContains(filtered, "Lab 3")

        bad_filter = self.client.get(list_url, {"classgroup": "bad", "day": "99"})
        self.assertEqual(bad_filter.status_code, 200)

        # Edit slot
        edit_url = reverse("adminportal:edit_timetable_slot", args=[slot.id])
        self.assertEqual(self.client.get(edit_url).status_code, 200)
        edit_resp = self.client.post(edit_url, {
            "class_group": self.classgroup.id,
            "subject": subj.id,
            "lecturer": lec.id,
            "day_of_week": TimetableSlot.DayOfWeek.WEDNESDAY,
            "start_time": "14:00",
            "end_time": "16:00",
            "room": "Room A-101",
        })
        self.assertRedirects(edit_resp, list_url)
        slot.refresh_from_db()
        self.assertEqual(slot.day_of_week, TimetableSlot.DayOfWeek.WEDNESDAY)
        self.assertEqual(slot.room, "Room A-101")

        # Delete slot requires POST
        del_url = reverse("adminportal:delete_timetable_slot", args=[slot.id])
        self.assertEqual(self.client.get(del_url).status_code, 405)
        self.assertRedirects(self.client.post(del_url), list_url)
        self.assertFalse(TimetableSlot.objects.filter(pk=slot.id).exists())
