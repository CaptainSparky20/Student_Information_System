from datetime import date, time
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.test import TestCase, override_settings

from accounts.models import CustomUser
from core.models import (
    Announcement,
    Assessment,
    Attendance,
    ClassGroup,
    Course,
    Department,
    Enrollment,
    Grade,
    Lecturer,
    Student,
    StudentFeePlan,
    Subject,
    TimetableSlot,
    _add_months,
)
from notifications.models import Notification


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

    def test_assessment_and_grade_validation_and_weighted_transcript_gpa(self):
        other_course = Course.objects.create(name="Accounting", code="ACC101", department=self.dept2)
        other_subj = Subject.objects.create(course=other_course, name="Taxation", code="ACC101A")
        subj1 = Subject.objects.create(course=self.course, name="Algorithms", code="CS101")
        subj2 = Subject.objects.create(course=self.course, name="Databases", code="CS102")

        # Assessment rejects subject from another course
        bad_assessment = Assessment(class_group=self.cg1, subject=other_subj, title="Wrong Course Exam")
        with self.assertRaises(ValidationError):
            bad_assessment.full_clean()

        a1 = Assessment.objects.create(
            class_group=self.cg1,
            subject=subj1,
            title="Assignment 1",
            assessment_type=Assessment.Type.ASSIGNMENT,
            max_score=Decimal("50.00"),
            weight=Decimal("40.00"),
            date=date(2026, 5, 1),
        )
        a2 = Assessment.objects.create(
            class_group=self.cg1,
            subject=subj1,
            title="Final Exam",
            assessment_type=Assessment.Type.EXAM,
            max_score=Decimal("100.00"),
            weight=Decimal("60.00"),
            date=date(2026, 6, 1),
        )
        a3 = Assessment.objects.create(
            class_group=self.cg1,
            subject=subj2,
            title="DB Quiz",
            assessment_type=Assessment.Type.QUIZ,
            max_score=Decimal("100.00"),
            weight=Decimal("100.00"),
            date=date(2026, 5, 15),
        )

        # Unenrolled student rejected
        with self.assertRaises(ValidationError):
            Grade(assessment=a1, student=self.student, score=Decimal("40.00")).full_clean()

        Enrollment.objects.create(student=self.student, class_group=self.cg1)

        # Score exceeding max_score rejected
        with self.assertRaises(ValidationError):
            Grade(assessment=a1, student=self.student, score=Decimal("55.00")).full_clean()

        g1 = Grade.objects.create(assessment=a1, student=self.student, score=Decimal("40.00"))  # 80% * 40
        g2 = Grade.objects.create(assessment=a2, student=self.student, score=Decimal("90.00"))  # 90% * 60 -> 86% (A, 4.00)
        g3 = Grade.objects.create(assessment=a3, student=self.student, score=Decimal("65.00"))  # 65% (B, 3.00)

        transcript = Grade.summarize_transcript([g1, g2, g3])
        self.assertEqual(len(transcript["subjects"]), 2)
        self.assertEqual(transcript["subjects"][0]["percentage"], Decimal("86.00"))
        self.assertEqual(transcript["subjects"][0]["letter_grade"], "A")
        self.assertEqual(transcript["subjects"][0]["grade_points"], Decimal("4.00"))
        self.assertEqual(transcript["subjects"][1]["percentage"], Decimal("65.00"))
        self.assertEqual(transcript["subjects"][1]["letter_grade"], "B")
        self.assertEqual(transcript["subjects"][1]["grade_points"], Decimal("3.00"))
        self.assertEqual(transcript["gpa"], Decimal("3.50"))
        self.assertEqual(transcript["overall_average"], Decimal("75.50"))

    def test_timetable_slot_validation_rejects_bad_time_wrong_subject_and_overlap(self):
        other_course = Course.objects.create(name="Marketing", code="MKT101", department=self.dept2)
        other_subj = Subject.objects.create(course=other_course, name="Branding", code="MKT101A")
        subj = Subject.objects.create(course=self.course, name="Networking", code="CS105")

        # End time <= start time
        with self.assertRaises(ValidationError):
            TimetableSlot(
                class_group=self.cg1,
                subject=subj,
                day_of_week=TimetableSlot.DayOfWeek.MONDAY,
                start_time=time(11, 0),
                end_time=time(10, 0),
            ).full_clean()

        # Wrong course subject
        with self.assertRaises(ValidationError):
            TimetableSlot(
                class_group=self.cg1,
                subject=other_subj,
                day_of_week=TimetableSlot.DayOfWeek.MONDAY,
                start_time=time(9, 0),
                end_time=time(11, 0),
            ).full_clean()

        TimetableSlot.objects.create(
            class_group=self.cg1,
            subject=subj,
            day_of_week=TimetableSlot.DayOfWeek.MONDAY,
            start_time=time(9, 0),
            end_time=time(11, 0),
            room="Lab 1",
        )

        # Overlapping slot on same class_group rejected
        with self.assertRaises(ValidationError):
            TimetableSlot(
                class_group=self.cg1,
                subject=subj,
                day_of_week=TimetableSlot.DayOfWeek.MONDAY,
                start_time=time(10, 30),
                end_time=time(12, 0),
            ).full_clean()

        # Adjacent slot & same-time slot in another class group are allowed
        TimetableSlot(
            class_group=self.cg1,
            subject=subj,
            day_of_week=TimetableSlot.DayOfWeek.MONDAY,
            start_time=time(11, 0),
            end_time=time(12, 30),
        ).full_clean()
        TimetableSlot(
            class_group=self.cg2,
            subject=subj,
            day_of_week=TimetableSlot.DayOfWeek.MONDAY,
            start_time=time(9, 0),
            end_time=time(11, 0),
        ).full_clean()

    def test_announcement_validation_and_bulk_notification_fanout(self):
        admin = CustomUser.objects.create_superuser(
            email="annadmin@example.com",
            password="AdminPass!2026",
            identity_card_number="800101-14-8888",
            full_name="Ann Admin",
            short_name="Admin",
        )
        lec_user = CustomUser.objects.create_user(
            email="annlec@example.com",
            password="LecPass!2026",
            identity_card_number="850101-14-8888",
            full_name="Ann Lecturer",
            short_name="Lec",
            role=CustomUser.Role.LECTURER,
            department=self.dept1,
        )
        Enrollment.objects.create(student=self.student, class_group=self.cg1)

        # CLASS_GROUP audience requires class_group
        with self.assertRaises(ValidationError):
            Announcement(
                title="Missing CG",
                body="Needs class group",
                audience=Announcement.Audience.CLASS_GROUP,
            ).full_clean()

        # Non-CLASS_GROUP audience clears class_group on clean
        ann_all = Announcement(
            title="Campus Holiday",
            body="Closed Monday",
            audience=Announcement.Audience.ALL,
            class_group=self.cg1,
            author=admin,
        )
        ann_all.full_clean()
        self.assertIsNone(ann_all.class_group)
        ann_all.save()

        # ALL fan-out notifies student and lecturer, excluding author (admin)
        sent_all = ann_all.notify_recipients()
        self.assertEqual(sent_all, 2)
        self.assertEqual(Notification.objects.filter(recipient=admin).count(), 0)
        self.assertEqual(Notification.objects.filter(recipient=self.user).count(), 1)
        self.assertEqual(Notification.objects.filter(recipient=lec_user).count(), 1)

        # LECTURERS fan-out notifies lecturer only
        ann_lec = Announcement.objects.create(
            title="Faculty Meeting",
            body="2pm",
            audience=Announcement.Audience.LECTURERS,
            author=admin,
        )
        self.assertEqual(ann_lec.notify_recipients(), 1)
        self.assertEqual(Notification.objects.filter(recipient=lec_user).count(), 2)

        # CLASS_GROUP fan-out notifies enrolled students in cg1 only
        ann_cg = Announcement.objects.create(
            title="Lab Moved",
            body="Room 302",
            audience=Announcement.Audience.CLASS_GROUP,
            class_group=self.cg1,
            author=lec_user,
        )
        self.assertEqual(ann_cg.notify_recipients(), 1)
        self.assertEqual(Notification.objects.filter(recipient=self.user).count(), 2)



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

