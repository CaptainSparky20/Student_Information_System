from datetime import date

from django.test import TestCase, override_settings
from django.urls import reverse

from accounts.models import CustomUser
from core.models import (
    Attendance,
    ClassGroup,
    Course,
    Department,
    DisciplinaryAction,
    Enrollment,
    Lecturer,
    Parent,
    Student,
    StudentAchievement,
)
from notifications.models import Notification


@override_settings(PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"])
class LecturerPortalTests(TestCase):
    def setUp(self):
        self.dept = Department.objects.create(name="Computing")
        self.course = Course.objects.create(name="Software Eng", code="SE201", department=self.dept)
        self.cg_a = ClassGroup.objects.create(name="SE-A", department=self.dept, course=self.course, year=2026)
        self.cg_b = ClassGroup.objects.create(name="SE-B", department=self.dept, course=self.course, year=2026)

        self.lec_a_user = CustomUser.objects.create_user(
            email="leca@example.com",
            password="LecAPass!2026",
            identity_card_number="810101-14-0001",
            full_name="Lecturer A",
            short_name="LecA",
            role=CustomUser.Role.LECTURER,
            department=self.dept,
        )
        self.lec_b_user = CustomUser.objects.create_user(
            email="lecb@example.com",
            password="LecBPass!2026",
            identity_card_number="820101-14-0002",
            full_name="Lecturer B",
            short_name="LecB",
            role=CustomUser.Role.LECTURER,
            department=self.dept,
        )
        self.lec_a = Lecturer.objects.get(user=self.lec_a_user)
        self.lec_b = Lecturer.objects.get(user=self.lec_b_user)
        self.cg_a.lecturers.add(self.lec_a)
        self.cg_b.lecturers.add(self.lec_b)

        self.stu_a_user = CustomUser.objects.create_user(
            email="stua@example.com",
            password="StuAPass!2026",
            identity_card_number="030101-14-0001",
            full_name="Student A",
            short_name="StuA",
            role=CustomUser.Role.STUDENT,
            department=self.dept,
        )
        self.stu_a = Student.objects.get(user=self.stu_a_user)
        self.enr_a = Enrollment.objects.create(student=self.stu_a, class_group=self.cg_a)

        self.parent = Parent.objects.create(full_name="Guardian A", phone_number="011-2223333", roles="father")
        self.stu_a.parents.add(self.parent)

    def test_idor_other_lecturer_blocked_from_unassigned_class_and_student(self):
        self.client.force_login(self.lec_b_user)

        forbidden_gets = [
            reverse("lecturer:classgroup_student_list", args=[self.cg_a.id]),
            reverse("lecturer:class_attendance", args=[self.cg_a.id]),
            reverse("lecturer:student_full_details", args=[self.stu_a.id]),
            reverse("lecturer:student_achievements", args=[self.stu_a.id]),
            reverse("lecturer:student_disciplinary_actions", args=[self.stu_a.id]),
            reverse("lecturer:take_disciplinary_action", args=[self.stu_a.id]),
            reverse("lecturer:mark_individual_attendance", args=[self.enr_a.id]),
            reverse("lecturer:manage_parents", args=[self.stu_a.id]),
            reverse("lecturer:add_parent_details", args=[self.stu_a.id]),
            f"{reverse('lecturer:attendance_list')}?classgroup={self.cg_a.id}",
            f"{reverse('lecturer:export_attendance')}?classgroup={self.cg_a.id}",
            reverse("lecturer:export_class_students", args=[self.cg_a.id]),
        ]
        for url in forbidden_gets:
            resp = self.client.get(url)
            self.assertEqual(resp.status_code, 403, f"Expected 403 for Lecturer B GET {url}")

        # Forbidden POST mutations
        self.assertEqual(
            self.client.post(reverse("lecturer:update_student_activity", args=[self.stu_a.id])).status_code,
            403,
        )
        self.assertEqual(
            self.client.post(reverse("lecturer:remove_parent", args=[self.stu_a.id, self.parent.id])).status_code,
            403,
        )
        self.assertEqual(
            self.client.post(
                reverse("lecturer:send_message"),
                {"student_email": self.stu_a_user.email, "message": "Unauthorized ping"},
            ).status_code,
            403,
        )
        self.assertEqual(
            self.client.post(
                reverse("lecturer:mark_attendance"),
                {
                    "enrollment": self.enr_a.id,
                    "date": "2026-05-01",
                    "session": "morning",
                    "status": "present",
                },
            ).status_code,
            403,
        )

    def test_take_attendance_supports_multiple_classes_and_get_does_not_overwrite(self):
        self.cg_b.lecturers.add(self.lec_a)
        self.client.force_login(self.lec_a_user)

        day1 = date(2026, 5, 1)
        day2 = date(2026, 5, 2)
        Attendance.objects.create(enrollment=self.enr_a, date=day1, session="morning", status="present")

        # Switching to day2 via GET must NOT overwrite day2 with day1's data
        resp_get = self.client.get(
            reverse("lecturer:attendance_list"),
            {"classgroup": self.cg_a.id, "date": day2.isoformat(), "session": "morning"},
        )
        self.assertEqual(resp_get.status_code, 200)
        self.assertFalse(Attendance.objects.filter(enrollment=self.enr_a, date=day2).exists())

        # Selecting second classgroup works cleanly
        resp_cg_b = self.client.get(reverse("lecturer:attendance_list"), {"classgroup": self.cg_b.id})
        self.assertEqual(resp_cg_b.status_code, 200)
        self.assertContains(resp_cg_b, "SE-B")

        # POST saves attendance cleanly for day2 evening
        resp_post = self.client.post(reverse("lecturer:attendance_list"), {
            "classgroup": self.cg_a.id,
            "date": day2.isoformat(),
            "session": "evening",
            "save_attendance": "1",
            f"status_{self.enr_a.id}": "absent",
            f"remarks_{self.enr_a.id}": "MC",
        })
        self.assertEqual(resp_post.status_code, 302)
        rec = Attendance.objects.get(enrollment=self.enr_a, date=day2, session="evening")
        self.assertEqual(rec.status, "absent")
        self.assertEqual(rec.description, "MC")

    def test_class_attendance_renders_standardized_counts_and_export_link(self):
        # 1 present + 1 late + 1 excused + 1 absent = 75.0% attended
        Attendance.objects.create(enrollment=self.enr_a, date=date(2026, 5, 1), session="morning", status="present")
        Attendance.objects.create(enrollment=self.enr_a, date=date(2026, 5, 1), session="evening", status="late")
        Attendance.objects.create(enrollment=self.enr_a, date=date(2026, 5, 2), session="morning", status="excused")
        Attendance.objects.create(enrollment=self.enr_a, date=date(2026, 5, 2), session="evening", status="absent")

        self.client.force_login(self.lec_a_user)
        resp = self.client.get(reverse("lecturer:class_attendance", args=[self.cg_a.id]))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "Student A")
        self.assertContains(resp, "75.0%")
        self.assertContains(resp, reverse("lecturer:export_attendance"))

    def test_assigned_lecturer_actions_and_post_only_guards(self):
        self.client.force_login(self.lec_a_user)

        # GET on POST-only endpoints returns 405
        self.assertEqual(self.client.get(reverse("lecturer:update_student_activity", args=[self.stu_a.id])).status_code, 405)
        self.assertEqual(self.client.get(reverse("lecturer:remove_parent", args=[self.stu_a.id, self.parent.id])).status_code, 405)
        self.assertEqual(self.client.get(reverse("lecturer:send_message")).status_code, 405)
        self.assertEqual(self.client.get(reverse("lecturer:mark_attendance")).status_code, 405)

        # Achievements & Disciplinary
        resp_ach = self.client.post(
            reverse("lecturer:student_achievements", args=[self.stu_a.id]),
            {"title": "Dean List", "date_awarded": "2026-05-01", "description": "Top GPA"},
        )
        self.assertRedirects(resp_ach, reverse("lecturer:student_achievements", args=[self.stu_a.id]))
        self.assertTrue(StudentAchievement.objects.filter(student=self.stu_a, title="Dean List").exists())

        resp_disc = self.client.post(
            reverse("lecturer:take_disciplinary_action", args=[self.stu_a.id]),
            {"action": "Warning", "date": "2026-05-01", "description": "Late arrival"},
        )
        self.assertRedirects(resp_disc, reverse("lecturer:student_disciplinary_actions", args=[self.stu_a.id]))
        self.assertTrue(DisciplinaryAction.objects.filter(student=self.stu_a, action="Warning").exists())

        # Individual attendance with session
        resp_ind = self.client.post(
            reverse("lecturer:mark_individual_attendance", args=[self.enr_a.id]),
            {
                "enrollment": self.enr_a.id,
                "date": "2026-05-03",
                "session": "evening",
                "status": "late",
                "remarks": "Traffic",
            },
        )
        self.assertRedirects(resp_ind, reverse("lecturer:attendance_list"))
        att = Attendance.objects.get(enrollment=self.enr_a, date=date(2026, 5, 3), session="evening")
        self.assertEqual(att.status, "late")
        self.assertEqual(att.description, "Traffic")

        # Send message delivers notification to the student (recipient)
        resp_msg = self.client.post(
            reverse("lecturer:send_message"),
            {"student_email": self.stu_a_user.email, "message": "Please see me after class"},
        )
        self.assertRedirects(resp_msg, reverse("dashboard:main_dashboard"))
        self.assertTrue(Notification.objects.filter(recipient=self.stu_a_user).exists())

        # History and exports return 200
        self.assertEqual(self.client.get(reverse("lecturer:attendance_history")).status_code, 200)
        self.assertEqual(
            self.client.get(reverse("lecturer:export_attendance"), {"classgroup": self.cg_a.id, "period": "all"}).status_code,
            200,
        )
        self.assertEqual(self.client.get(reverse("lecturer:export_class_students", args=[self.cg_a.id])).status_code, 200)

    def test_classgroup_student_list_pagination_and_csv_formula_sanitization(self):
        import csv
        import io

        self.client.force_login(self.lec_a_user)

        for i in range(26):
            u = CustomUser.objects.create_user(
                email=f"clsstu{i:02d}@example.com",
                password="ClsStuPass!2026",
                identity_card_number=f"0501{i:02d}-14-0001",
                full_name=f"Classmate {i:02d}",
                short_name=f"Cls{i:02d}",
                role=CustomUser.Role.STUDENT,
                department=self.dept,
            )
            Enrollment.objects.create(student=Student.objects.get(user=u), class_group=self.cg_a)

        list_url = reverse("lecturer:classgroup_student_list", args=[self.cg_a.id])
        resp_p1 = self.client.get(list_url, {"q": "Classmate"})
        self.assertEqual(resp_p1.status_code, 200)
        self.assertEqual(len(resp_p1.context["students"]), 25)
        self.assertContains(resp_p1, "q=Classmate")
        self.assertContains(resp_p1, "page=2")

        resp_p2 = self.client.get(list_url, {"q": "Classmate", "page": 2})
        self.assertEqual(resp_p2.status_code, 200)
        self.assertEqual(len(resp_p2.context["students"]), 1)

        # Attendance export sanitizes formula payloads in notes
        Attendance.objects.create(
            enrollment=self.enr_a,
            date=date(2026, 5, 10),
            session="morning",
            status="present",
            description="=HYPERLINK(\"http://evil.example\")",
        )
        csv_resp = self.client.get(
            reverse("lecturer:export_attendance"),
            {"classgroup": self.cg_a.id, "period": "day", "date": "2026-05-10"},
        )
        self.assertEqual(csv_resp.status_code, 200)
        rows = list(csv.reader(io.StringIO(csv_resp.content.decode("utf-8"))))
        notes = [r[6] for r in rows[1:] if r[6]]
        self.assertIn("'=HYPERLINK(\"http://evil.example\")", notes)

