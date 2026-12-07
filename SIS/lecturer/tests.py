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

    def test_bulk_attendance_late_excused_and_wired_lecturer_links(self):
        self.client.force_login(self.lec_a_user)

        # Bulk attendance accepts late and excused statuses
        for day, status in ((date(2026, 5, 11), "late"), (date(2026, 5, 12), "excused")):
            resp = self.client.post(reverse("lecturer:attendance_list"), {
                "classgroup": self.cg_a.id,
                "date": day.isoformat(),
                "session": "morning",
                "save_attendance": "1",
                f"status_{self.enr_a.id}": status,
                f"remarks_{self.enr_a.id}": f"Marked {status}",
            })
            self.assertEqual(resp.status_code, 302)
            rec = Attendance.objects.get(enrollment=self.enr_a, date=day, session="morning")
            self.assertEqual(rec.status, status)

        # Dashboard exposes Message Student form and Class Attendance Summary link
        dash = self.client.get(reverse("dashboard:main_dashboard"))
        self.assertContains(dash, reverse("lecturer:send_message"))
        self.assertContains(dash, reverse("lecturer:class_attendance", args=[self.cg_a.id]))

        # class_attendance links to mark_individual_attendance
        summary_resp = self.client.get(reverse("lecturer:class_attendance", args=[self.cg_a.id]))
        self.assertContains(summary_resp, reverse("lecturer:mark_individual_attendance", args=[self.enr_a.id]))

        # student_full_details links to send_message & parent_update, and send_message respects safe next
        details_url = reverse("lecturer:student_full_details", args=[self.stu_a.id])
        details_resp = self.client.get(details_url)
        self.assertContains(details_resp, reverse("lecturer:send_message"))
        self.assertContains(details_resp, reverse("dashboard:parent_update", args=[self.parent.pk]))

        msg_resp = self.client.post(reverse("lecturer:send_message"), {
            "student_email": self.stu_a_user.email,
            "message": "Check your assignment",
            "next": details_url,
        })
        self.assertRedirects(msg_resp, details_url)

        # External next URL is ignored
        evil_resp = self.client.post(reverse("lecturer:send_message"), {
            "student_email": self.stu_a_user.email,
            "message": "Safe redirect test",
            "next": "https://evil.example/phish",
        })
        self.assertRedirects(evil_resp, reverse("dashboard:main_dashboard"))

    def test_achievement_and_disciplinary_edit_delete_and_idor(self):
        ach = StudentAchievement.objects.create(
            student=self.stu_a,
            title="Best Project",
            description="Original",
            date_awarded=date(2026, 5, 1),
        )
        disc = DisciplinaryAction.objects.create(
            student=self.stu_a,
            action="Verbal Warning",
            description="Late",
            date=date(2026, 5, 2),
        )

        # Unassigned Lecturer B is blocked (403)
        self.client.force_login(self.lec_b_user)
        for url in (
            reverse("lecturer:edit_student_achievement", args=[self.stu_a.id, ach.id]),
            reverse("lecturer:edit_disciplinary_action", args=[self.stu_a.id, disc.id]),
        ):
            self.assertEqual(self.client.get(url).status_code, 403)
        for url in (
            reverse("lecturer:delete_student_achievement", args=[self.stu_a.id, ach.id]),
            reverse("lecturer:delete_disciplinary_action", args=[self.stu_a.id, disc.id]),
        ):
            self.assertEqual(self.client.post(url).status_code, 403)

        # Assigned Lecturer A can edit and delete both
        self.client.force_login(self.lec_a_user)

        edit_ach_url = reverse("lecturer:edit_student_achievement", args=[self.stu_a.id, ach.id])
        self.assertEqual(self.client.get(edit_ach_url).status_code, 200)
        self.assertRedirects(
            self.client.post(edit_ach_url, {
                "title": "Best FYP Project",
                "description": "Updated",
                "date_awarded": "2026-05-03",
            }),
            reverse("lecturer:student_achievements", args=[self.stu_a.id]),
        )
        ach.refresh_from_db()
        self.assertEqual(ach.title, "Best FYP Project")

        del_ach_url = reverse("lecturer:delete_student_achievement", args=[self.stu_a.id, ach.id])
        self.assertEqual(self.client.get(del_ach_url).status_code, 405)
        self.assertRedirects(
            self.client.post(del_ach_url),
            reverse("lecturer:student_achievements", args=[self.stu_a.id]),
        )
        self.assertFalse(StudentAchievement.objects.filter(pk=ach.id).exists())

        # Disciplinary list renders fixed student name and back link
        disc_list_resp = self.client.get(reverse("lecturer:student_disciplinary_actions", args=[self.stu_a.id]))
        self.assertEqual(disc_list_resp.status_code, 200)
        self.assertContains(disc_list_resp, "Student A")
        self.assertContains(disc_list_resp, reverse("lecturer:student_full_details", args=[self.stu_a.id]))

        edit_disc_url = reverse("lecturer:edit_disciplinary_action", args=[self.stu_a.id, disc.id])
        self.assertEqual(self.client.get(edit_disc_url).status_code, 200)
        self.assertRedirects(
            self.client.post(edit_disc_url, {
                "action": "Written Warning",
                "description": "Updated reason",
                "date": "2026-05-04",
            }),
            reverse("lecturer:student_disciplinary_actions", args=[self.stu_a.id]),
        )
        disc.refresh_from_db()
        self.assertEqual(disc.action, "Written Warning")

        del_disc_url = reverse("lecturer:delete_disciplinary_action", args=[self.stu_a.id, disc.id])
        self.assertEqual(self.client.get(del_disc_url).status_code, 405)
        self.assertRedirects(
            self.client.post(del_disc_url),
            reverse("lecturer:student_disciplinary_actions", args=[self.stu_a.id]),
        )
        self.assertFalse(DisciplinaryAction.objects.filter(pk=disc.id).exists())

    def test_assessments_grading_csv_export_timetable_and_idor(self):
        import csv
        import io
        from datetime import time
        from decimal import Decimal
        from core.models import Assessment, Grade, Subject, TimetableSlot

        subj = Subject.objects.create(course=self.course, name="Software Design", code="SE201A")
        assess_url = reverse("lecturer:classgroup_assessments", args=[self.cg_a.id])

        # Assigned Lecturer A creates an assessment
        self.client.force_login(self.lec_a_user)
        self.assertEqual(self.client.get(assess_url).status_code, 200)
        create_resp = self.client.post(assess_url, {
            "subject": subj.id,
            "title": "Midterm Test",
            "assessment_type": Assessment.Type.EXAM,
            "max_score": "100.00",
            "weight": "40.00",
            "date": "2026-05-15",
        })
        assessment = Assessment.objects.get(class_group=self.cg_a, title="Midterm Test")
        grade_url = reverse("lecturer:grade_assessment", args=[assessment.id])
        export_url = reverse("lecturer:export_assessment_grades", args=[assessment.id])
        delete_url = reverse("lecturer:delete_assessment", args=[assessment.id])
        self.assertRedirects(create_resp, grade_url)

        # Unassigned Lecturer B is blocked across all assessment routes (IDOR)
        self.client.force_login(self.lec_b_user)
        for url in (assess_url, grade_url, export_url):
            self.assertEqual(self.client.get(url).status_code, 403)
        self.assertEqual(self.client.post(grade_url, {f"score_{self.stu_a.id}": "80"}).status_code, 403)
        self.assertEqual(self.client.post(delete_url).status_code, 403)

        # Lecturer A: out-of-range score rejected without saving
        self.client.force_login(self.lec_a_user)
        bad_grade = self.client.post(grade_url, {
            f"score_{self.stu_a.id}": "150",
            f"remarks_{self.stu_a.id}": "Too high",
        })
        self.assertEqual(bad_grade.status_code, 200)
        self.assertFalse(Grade.objects.filter(assessment=assessment, student=self.stu_a).exists())

        # Valid score + formula remark saved cleanly
        ok_grade = self.client.post(grade_url, {
            f"score_{self.stu_a.id}": "85.5",
            f"remarks_{self.stu_a.id}": "=CMD('calc')",
        })
        self.assertRedirects(ok_grade, grade_url)
        grade = Grade.objects.get(assessment=assessment, student=self.stu_a)
        self.assertEqual(grade.score, Decimal("85.50"))
        self.assertEqual(grade.letter_grade, "A")

        # CSV export sanitizes formula payloads
        csv_resp = self.client.get(export_url)
        self.assertEqual(csv_resp.status_code, 200)
        rows = list(csv.reader(io.StringIO(csv_resp.content.decode("utf-8"))))
        self.assertEqual(rows[1][2], "85.50")
        self.assertEqual(rows[1][5], "A")
        self.assertEqual(rows[1][6], "'=CMD('calc')")

        # Lecturer timetable displays scheduled slot
        TimetableSlot.objects.create(
            class_group=self.cg_a,
            subject=subj,
            lecturer=self.lec_a,
            day_of_week=TimetableSlot.DayOfWeek.MONDAY,
            start_time=time(10, 0),
            end_time=time(12, 0),
            room="Hall 2",
        )
        tt_resp = self.client.get(reverse("lecturer:timetable"))
        self.assertEqual(tt_resp.status_code, 200)
        self.assertContains(tt_resp, "SE201A")
        self.assertContains(tt_resp, "Hall 2")

        # Dashboard exposes Grades and My Timetable links
        dash_resp = self.client.get(reverse("dashboard:main_dashboard"))
        self.assertContains(dash_resp, assess_url)
        self.assertContains(dash_resp, reverse("lecturer:timetable"))

        # Delete assessment requires POST
        self.assertEqual(self.client.get(delete_url).status_code, 405)
        self.assertRedirects(self.client.post(delete_url), assess_url)
        self.assertFalse(Assessment.objects.filter(pk=assessment.id).exists())
