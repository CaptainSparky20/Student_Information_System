from datetime import date
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.test import TestCase, override_settings

from accounts.models import CustomUser
from core.models import (
    Attendance,
    ClassGroup,
    Course,
    Department,
    Enrollment,
    Student,
    StudentFeePlan,
    _add_months,
)


@override_settings(PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"])
class CoreDomainModelTests(TestCase):
    def setUp(self):
        self.dept1 = Department.objects.create(name="CS")
        self.dept2 = Department.objects.create(name="Business")
        self.course = Course.objects.create(name="Computer Science", code="CS100", department=self.dept1)
        self.cg1 = ClassGroup.objects.create(name="CS-1A", department=self.dept1, course=self.course, year=2026)
        self.cg2 = ClassGroup.objects.create(name="CS-1B", department=self.dept1, course=self.course, year=2026)

        self.user = CustomUser.objects.create_user(
            email="corestu@example.com",
            password="CorePass!2026",
            identity_card_number="050505-14-0001",
            full_name="Core Student",
            short_name="Core",
            role=CustomUser.Role.STUDENT,
            phone_number="012-1112222",
            address="Selangor",
            department=self.dept1,
        )
        self.student = Student.objects.get(user=self.user)

    def test_classgroup_clean_rejects_mismatched_department_and_auto_fills_on_save(self):
        bad_cg = ClassGroup(name="Bad", department=self.dept2, course=self.course, year=2026)
        with self.assertRaises(ValidationError):
            bad_cg.full_clean()

        auto_cg = ClassGroup(name="AutoDept", course=self.course, year=2026)
        auto_cg.save()
        self.assertEqual(auto_cg.department, self.dept1)

    def test_student_enrollment_is_single_source_of_truth_for_class_membership(self):
        self.assertIsNone(self.student.class_group)
        Enrollment.objects.create(student=self.student, class_group=self.cg1)
        self.assertEqual(self.student.class_group, self.cg1)
        self.assertIn(self.student, self.cg1.students.all())

        Enrollment.objects.create(student=self.student, class_group=self.cg2)
        # Most recent enrollment becomes primary class_group
        self.assertEqual(self.student.class_group, self.cg2)
        self.assertEqual(self.student.class_groups.count(), 2)

        details = self.student.full_details()
        self.assertEqual(details["phone"], "012-1112222")
        self.assertEqual(details["address"], "Selangor")

    def test_attendance_summarize_is_consistent_across_all_statuses(self):
        enr = Enrollment.objects.create(student=self.student, class_group=self.cg1)
        recs = [
            Attendance.objects.create(enrollment=enr, date=date(2026, 5, 1), session="morning", status="present"),
            Attendance.objects.create(enrollment=enr, date=date(2026, 5, 1), session="evening", status="late"),
            Attendance.objects.create(enrollment=enr, date=date(2026, 5, 2), session="morning", status="excused"),
            Attendance.objects.create(enrollment=enr, date=date(2026, 5, 2), session="evening", status="absent"),
        ]
        summary = Attendance.summarize(recs, digits=1)
        self.assertEqual(summary["total"], 4)
        self.assertEqual(summary["attended"], 3)
        self.assertEqual(summary["absent"], 1)
        self.assertEqual(summary["percentage"], 75.0)

    def test_fee_plan_validators_calendar_months_and_stale_installment_pruning(self):
        # Month clamping (Jan 31 + 1 month -> Feb 28 in non-leap year 2026)
        self.assertEqual(_add_months(date(2026, 1, 31), 1), date(2026, 2, 28))
        self.assertEqual(_add_months(date(2026, 1, 31), 2), date(2026, 3, 31))

        bad_plan = StudentFeePlan(
            student=self.student,
            total_amount=Decimal("0.00"),
            months=0,
            start_date=date(2026, 1, 31),
        )
        with self.assertRaises(ValidationError):
            bad_plan.full_clean()

        plan = StudentFeePlan.objects.create(
            student=self.student,
            description="Semester Fee",
            total_amount=Decimal("1000.00"),
            months=6,
            start_date=date(2026, 1, 31),
        )
        plan.ensure_installments()
        self.assertEqual(plan.installments.count(), 6)
        self.assertEqual(plan.installments.get(sequence_no=2).due_date, date(2026, 2, 28))
        self.assertEqual(sum(i.amount for i in plan.installments.all()), Decimal("1000.00"))

        # Shrinking months prunes stale installments (> 3) and recalculates exact total
        plan.months = 3
        plan.save(update_fields=["months"])
        plan.ensure_installments()
        installments = list(plan.installments.order_by("sequence_no"))
        self.assertEqual([i.sequence_no for i in installments], [1, 2, 3])
        self.assertEqual(sum(i.amount for i in installments), Decimal("1000.00"))


class ProductionPolishTests(TestCase):
    def test_csv_safe_neutralizes_formulas_and_preserves_placeholders(self):
        from core.utils import csv_safe, csv_safe_row

        self.assertEqual(csv_safe("=SUM(A1:A2)"), "'=SUM(A1:A2)")
        self.assertEqual(csv_safe("+cmd|' /C calc'!A0"), "'+cmd|' /C calc'!A0")
        self.assertEqual(csv_safe("-2+3"), "'-2+3")
        self.assertEqual(csv_safe("@SUM(1+1)"), "'@SUM(1+1)")
        self.assertEqual(csv_safe("\t=1+1"), "'\t=1+1")
        self.assertEqual(csv_safe(" =1+1"), "' =1+1")
        # Plain '-' placeholder, normal text, numbers, and blanks remain untouched
        self.assertEqual(csv_safe("-"), "-")
        self.assertEqual(csv_safe("Alice Tan"), "Alice Tan")
        self.assertEqual(csv_safe(42), 42)
        self.assertEqual(csv_safe(None), "")
        self.assertEqual(csv_safe_row(["=1+1", "-", "ok"]), ["'=1+1", "-", "ok"])

    def test_production_media_serving_respects_serve_media_flag(self):
        import tempfile
        from pathlib import Path

        with tempfile.TemporaryDirectory() as tmpdir:
            sample = Path(tmpdir) / "sample.txt"
            sample.write_text("uploaded-media-ok", encoding="utf-8")

            with override_settings(DEBUG=False, SERVE_MEDIA=True, MEDIA_ROOT=tmpdir):
                resp = self.client.get("/media/sample.txt")
                self.assertEqual(resp.status_code, 200)
                self.assertEqual(b"".join(resp.streaming_content), b"uploaded-media-ok")

            with override_settings(DEBUG=False, SERVE_MEDIA=False, MEDIA_ROOT=tmpdir):
                resp_disabled = self.client.get("/media/sample.txt")
                self.assertEqual(resp_disabled.status_code, 404)

    def test_base_template_uses_compiled_tailwind_css_instead_of_cdn(self):
        from django.urls import reverse

        resp = self.client.get(reverse("accounts:login"))
        self.assertEqual(resp.status_code, 200)
        html = resp.content.decode("utf-8")
        self.assertIn("css/tailwind.css", html)
        self.assertNotIn("cdn.tailwindcss.com", html)

