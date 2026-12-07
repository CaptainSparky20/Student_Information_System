from datetime import date

from django.test import TestCase, override_settings
from django.urls import reverse

from accounts.models import CustomUser
from core.models import Attendance, ClassGroup, Course, Department, Enrollment, Student, Subject


@override_settings(PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"])
class StudentPortalTests(TestCase):
    def setUp(self):
        self.dept = Department.objects.create(name="IT")
        self.course = Course.objects.create(name="Diploma in IT", code="DIT", department=self.dept)
        self.subject = Subject.objects.create(course=self.course, name="Web Dev", code="DIT101")
        self.cg = ClassGroup.objects.create(name="IT-1A", department=self.dept, course=self.course, year=2026)

        self.student_user = CustomUser.objects.create_user(
            email="student1@example.com",
            password="StudentPass!2026",
            identity_card_number="040101-14-0001",
            full_name="Nurul Huda",
            short_name="Nurul",
            role=CustomUser.Role.STUDENT,
            department=self.dept,
        )
        self.admin_user = CustomUser.objects.create_superuser(
            email="admin@example.com",
            password="AdminPass!2026",
            identity_card_number="800101-14-9999",
            full_name="Admin",
            short_name="Admin",
        )
        self.student = Student.objects.get(user=self.student_user)
        self.enrollment = Enrollment.objects.create(student=self.student, class_group=self.cg)
        Attendance.objects.create(enrollment=self.enrollment, date=date(2026, 5, 1), session="morning", status="present")
        Attendance.objects.create(enrollment=self.enrollment, date=date(2026, 5, 1), session="evening", status="late")
        Attendance.objects.create(enrollment=self.enrollment, date=date(2026, 5, 2), session="morning", status="excused")
        Attendance.objects.create(enrollment=self.enrollment, date=date(2026, 5, 2), session="evening", status="absent")

    def test_student_views_render_and_block_other_roles(self):
        student_urls = [
            reverse("student:class_overview"),
            reverse("student:attendance_overview"),
            reverse("student:attendance_detail", args=[self.cg.id]),
            reverse("student:achievements_list"),
            reverse("student:disciplinary_list"),
            reverse("student:classmates"),
            reverse("student:subjects"),
        ]

        self.client.force_login(self.student_user)
        for url in student_urls:
            resp = self.client.get(url)
            self.assertEqual(resp.status_code, 200, f"Expected 200 for student GET {url}")

        # class_overview links resolve properly
        overview = self.client.get(reverse("student:class_overview"))
        self.assertContains(overview, reverse("student:subjects"))
        self.assertContains(overview, reverse("student:attendance_overview"))
        self.assertContains(overview, reverse("student:achievements_list"))
        self.assertContains(overview, reverse("student:classmates"))

        # Standardized attendance math: 3/4 = 75.0% across overview, detail, and dashboard
        att_overview = self.client.get(reverse("student:attendance_overview"))
        att_detail = self.client.get(reverse("student:attendance_detail", args=[self.cg.id]))
        dashboard = self.client.get(reverse("dashboard:main_dashboard"))
        self.assertContains(att_overview, "75.0%")
        self.assertContains(att_detail, "75.0%")
        self.assertContains(dashboard, "75.0%")

        # attendance_detail handles malformed query params gracefully
        bad_params = self.client.get(
            reverse("student:attendance_detail", args=[self.cg.id]),
            {"mode": "calendar", "y": "notayear", "m": "99"},
        )
        self.assertEqual(bad_params.status_code, 200)

        # Admin gets 403 on student-only routes
        self.client.force_login(self.admin_user)
        for url in student_urls:
            resp = self.client.get(url)
            self.assertEqual(resp.status_code, 403, f"Expected 403 for admin GET {url}")
