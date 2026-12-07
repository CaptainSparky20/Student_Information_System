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
            reverse("student:fees_list"),
            reverse("student:grades_list"),
            reverse("student:timetable"),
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

    def test_student_fees_list_displays_plans_and_balances(self):
        from decimal import Decimal
        from core.models import StudentFeePlan

        plan = StudentFeePlan.objects.create(
            student=self.student,
            description="Semester 1 Tuition",
            total_amount=Decimal("600.00"),
            months=3,
            start_date=date(2026, 1, 1),
            status=StudentFeePlan.Status.ACTIVE,
        )
        plan.ensure_installments()
        first_inst = plan.installments.get(sequence_no=1)
        first_inst.is_paid = True
        first_inst.paid_date = date(2026, 1, 5)
        first_inst.save(update_fields=["is_paid", "paid_date"])

        # Cancelled plan should not inflate outstanding balance
        StudentFeePlan.objects.create(
            student=self.student,
            description="Cancelled Plan",
            total_amount=Decimal("999.00"),
            months=1,
            start_date=date(2026, 1, 1),
            status=StudentFeePlan.Status.CANCELLED,
        )

        self.client.force_login(self.student_user)
        resp = self.client.get(reverse("student:fees_list"))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "Semester 1 Tuition")
        self.assertEqual(resp.context["overall_due"], Decimal("600.00"))
        self.assertEqual(resp.context["overall_paid"], Decimal("200.00"))
        self.assertEqual(resp.context["overall_balance"], Decimal("400.00"))

        # Dashboard Quick Actions links to My Fees with live balance
        dash = self.client.get(reverse("dashboard:main_dashboard"))
        self.assertContains(dash, reverse("student:fees_list"))
        self.assertContains(dash, "RM 400.00")

    def test_student_grades_transcript_and_weekly_timetable(self):
        from datetime import time
        from decimal import Decimal
        from core.models import Assessment, Grade, TimetableSlot

        assessment = Assessment.objects.create(
            class_group=self.cg,
            subject=self.subject,
            title="Web Project",
            assessment_type=Assessment.Type.PROJECT,
            max_score=Decimal("100.00"),
            weight=Decimal("100.00"),
            date=date(2026, 5, 20),
        )
        Grade.objects.create(
            assessment=assessment,
            student=self.student,
            score=Decimal("82.00"),
            remarks="Great work",
        )
        TimetableSlot.objects.create(
            class_group=self.cg,
            subject=self.subject,
            day_of_week=TimetableSlot.DayOfWeek.THURSDAY,
            start_time=time(14, 0),
            end_time=time(16, 0),
            room="Lab 5",
        )

        self.client.force_login(self.student_user)

        grades_resp = self.client.get(reverse("student:grades_list"))
        self.assertEqual(grades_resp.status_code, 200)
        self.assertContains(grades_resp, "Web Project")
        self.assertContains(grades_resp, "DIT101")
        self.assertEqual(grades_resp.context["gpa"], Decimal("4.00"))

        tt_resp = self.client.get(reverse("student:timetable"))
        self.assertEqual(tt_resp.status_code, 200)
        self.assertContains(tt_resp, "Thursday")
        self.assertContains(tt_resp, "Lab 5")
        self.assertContains(tt_resp, "DIT101")

        # Dashboard displays live GPA and links to My Grades and My Timetable
        dash = self.client.get(reverse("dashboard:main_dashboard"))
        self.assertContains(dash, reverse("student:grades_list"))
        self.assertContains(dash, reverse("student:timetable"))
        self.assertContains(dash, "GPA 4.00")

