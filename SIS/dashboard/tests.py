from django.test import TestCase, override_settings
from django.urls import reverse

from accounts.models import CustomUser
from core.models import ClassGroup, Course, Department, Enrollment, Lecturer, Parent, Student


@override_settings(PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"])
class DashboardAndProfileTests(TestCase):
    def setUp(self):
        self.dept1 = Department.objects.create(name="Science")
        self.dept2 = Department.objects.create(name="Math")
        self.course = Course.objects.create(name="Physics", code="PHY101", department=self.dept1)
        self.cg = ClassGroup.objects.create(name="PHY-1", department=self.dept1, course=self.course, year=2026)

        self.admin_user = CustomUser.objects.create_superuser(
            email="admin@example.com",
            password="AdminPass!2026",
            identity_card_number="800101-14-0001",
            full_name="Admin User",
            short_name="Admin",
        )
        self.lec_user = CustomUser.objects.create_user(
            email="lec@example.com",
            password="LecPass!2026",
            identity_card_number="850101-14-0002",
            full_name="Dr Lee",
            short_name="Lee",
            role=CustomUser.Role.LECTURER,
            department=self.dept1,
        )
        self.other_lec_user = CustomUser.objects.create_user(
            email="otherlec@example.com",
            password="OtherPass!2026",
            identity_card_number="850101-14-0099",
            full_name="Dr Tan",
            short_name="Tan",
            role=CustomUser.Role.LECTURER,
            department=self.dept1,
        )
        self.stu_user = CustomUser.objects.create_user(
            email="stu@example.com",
            password="StuPass!2026",
            identity_card_number="050101-14-0003",
            full_name="Farah",
            short_name="Farah",
            role=CustomUser.Role.STUDENT,
            department=self.dept1,
        )
        self.lec = Lecturer.objects.get(user=self.lec_user)
        self.cg.lecturers.add(self.lec)
        self.stu = Student.objects.get(user=self.stu_user)
        Enrollment.objects.create(student=self.stu, class_group=self.cg)

        self.parent = Parent.objects.create(full_name="Encik Rahim", phone_number="013-5556666", roles="father")
        self.stu.parents.add(self.parent)

    def test_dashboards_render_with_compiled_tailwind_css(self):
        from django.contrib.staticfiles import finders

        self.assertIsNotNone(finders.find("css/tailwind.css"))
        for user in (self.admin_user, self.lec_user, self.stu_user):
            self.client.force_login(user)
            resp = self.client.get(reverse("dashboard:main_dashboard"))
            self.assertEqual(resp.status_code, 200)
            self.assertContains(resp, "css/tailwind.css")
            self.assertNotContains(resp, "cdn.tailwindcss.com")

        self.client.force_login(self.admin_user)
        admin_resp = self.client.get(reverse("dashboard:main_dashboard"))
        self.assertContains(admin_resp, reverse("adminportal:fee_plan_list"))

    def test_student_profile_update_saves_extra_fields_and_blocks_immutable_tampering(self):
        self.client.force_login(self.stu_user)
        resp = self.client.post(reverse("dashboard:profile_update"), {
            "full_name": "Farah Updated",
            "short_name": "Farah",
            "email": "hijacked@example.com",
            "identity_card_number": "999999-99-9999",
            "phone_number": "017-1234567",
            "address": "Penang",
            "date_of_birth": "2005-03-14",
            "emergency_name": "Encik Rahim",
            "emergency_relation": "Father",
            "emergency_phone": "013-5556666",
        })
        self.assertRedirects(resp, reverse("dashboard:profile"))

        self.stu_user.refresh_from_db()
        self.stu.refresh_from_db()
        # Immutable fields must remain unchanged despite forged POST
        self.assertEqual(self.stu_user.email, "stu@example.com")
        self.assertEqual(self.stu_user.identity_card_number, "050101-14-0003")
        # Canonical CustomUser + Student-only fields persisted cleanly
        self.assertEqual(self.stu_user.phone_number, "017-1234567")
        self.assertEqual(self.stu.emergency_name, "Encik Rahim")

        profile_resp = self.client.get(reverse("dashboard:profile"))
        self.assertContains(profile_resp, "017-1234567")
        self.assertContains(profile_resp, "Penang")

    def test_lecturer_profile_update_updates_canonical_user_fields(self):
        self.client.force_login(self.lec_user)
        resp = self.client.post(reverse("dashboard:profile_update"), {
            "full_name": "Dr Lee",
            "short_name": "Lee",
            "phone_number": "016-7778888",
            "department": self.dept2.id,
            "address": "Johor",
        })
        self.assertRedirects(resp, reverse("dashboard:profile"))
        self.lec_user.refresh_from_db()
        self.assertEqual(self.lec_user.department, self.dept2)
        self.assertEqual(self.lec_user.phone_number, "016-7778888")

    def test_parent_update_authorization_and_rendering(self):
        url = reverse("dashboard:parent_update", args=[self.parent.pk])

        # Student & unassigned lecturer get 403
        self.client.force_login(self.stu_user)
        self.assertEqual(self.client.get(url).status_code, 403)

        self.client.force_login(self.other_lec_user)
        self.assertEqual(self.client.get(url).status_code, 403)

        # Assigned lecturer can view and update
        self.client.force_login(self.lec_user)
        get_resp = self.client.get(url)
        self.assertEqual(get_resp.status_code, 200)
        post_resp = self.client.post(url, {
            "full_name": "Encik Rahim Updated",
            "phone_number": "013-9990000",
            "roles": "father",
        })
        self.assertRedirects(post_resp, reverse("dashboard:profile"))
        self.parent.refresh_from_db()
        self.assertEqual(self.parent.full_name, "Encik Rahim Updated")

    def test_parent_update_safe_next_and_password_change_done_template(self):
        self.client.force_login(self.lec_user)
        safe_next = reverse("lecturer:manage_parents", args=[self.stu.id])
        url = reverse("dashboard:parent_update", args=[self.parent.pk])

        post_safe = self.client.post(url, {
            "full_name": "Encik Rahim Next",
            "phone_number": "013-8880000",
            "roles": "father",
            "next": safe_next,
        })
        self.assertRedirects(post_safe, safe_next)

        post_evil = self.client.post(url, {
            "full_name": "Encik Rahim Evil",
            "phone_number": "013-8880000",
            "roles": "father",
            "next": "https://evil.example/bounce",
        })
        self.assertRedirects(post_evil, reverse("dashboard:profile"))

        # Branded password_change_done renders with SIS topbar and dashboard link
        done_resp = self.client.get(reverse("password_change_done"))
        self.assertEqual(done_resp.status_code, 200)
        self.assertContains(done_resp, "Password Changed Successfully")
        self.assertContains(done_resp, reverse("dashboard:main_dashboard"))

    def test_announcements_visibility_posting_notifications_and_deletion(self):
        from core.models import Announcement
        from notifications.models import Notification

        list_url = reverse("dashboard:announcements")
        create_url = reverse("dashboard:announcement_create")

        # Student cannot post announcements
        self.client.force_login(self.stu_user)
        self.assertEqual(self.client.get(create_url).status_code, 403)
        self.assertEqual(self.client.post(create_url, {"title": "Hack", "body": "Nope"}).status_code, 403)

        # Admin publishes pinned campus-wide announcement + lecturer-only announcement
        self.client.force_login(self.admin_user)
        self.assertEqual(self.client.get(create_url).status_code, 200)
        resp_all = self.client.post(create_url, {
            "title": "Orientation Week",
            "body": "Starts Monday 9am.",
            "audience": Announcement.Audience.ALL,
            "is_pinned": "on",
            "send_notifications": "on",
        })
        self.assertRedirects(resp_all, list_url)
        ann_all = Announcement.objects.get(title="Orientation Week")
        self.assertTrue(ann_all.is_pinned)
        # All 3 other active users (lec, other_lec, stu) received notification, admin did not
        self.assertEqual(Notification.objects.count(), 3)
        self.assertFalse(Notification.objects.filter(recipient=self.admin_user).exists())

        self.client.post(create_url, {
            "title": "Lecturers Briefing",
            "body": "Staff room at 3pm.",
            "audience": Announcement.Audience.LECTURERS,
        })

        # Unassigned lecturer cannot post to self.cg
        self.client.force_login(self.other_lec_user)
        bad_lec_post = self.client.post(create_url, {
            "title": "Unauthorized Class Notice",
            "body": "Should fail",
            "audience": Announcement.Audience.CLASS_GROUP,
            "class_group": self.cg.id,
        })
        self.assertIn(bad_lec_post.status_code, (200, 403))
        self.assertFalse(Announcement.objects.filter(title="Unauthorized Class Notice").exists())

        # Assigned lecturer posts class-group notice (is_pinned forced False, student notified)
        self.client.force_login(self.lec_user)
        self.assertEqual(self.client.get(create_url).status_code, 200)
        resp_cg = self.client.post(create_url, {
            "title": "Physics Lab Reminder",
            "body": "Bring lab coat.",
            "audience": Announcement.Audience.CLASS_GROUP,
            "class_group": self.cg.id,
            "is_pinned": "on",
            "send_notifications": "on",
        })
        self.assertRedirects(resp_cg, list_url)
        ann_cg = Announcement.objects.get(title="Physics Lab Reminder")
        self.assertFalse(ann_cg.is_pinned)
        self.assertEqual(Notification.objects.filter(recipient=self.stu_user).count(), 2)

        # Student sees ALL and assigned CLASS_GROUP announcements, but NOT LECTURERS-only
        self.client.force_login(self.stu_user)
        stu_list = self.client.get(list_url)
        self.assertEqual(stu_list.status_code, 200)
        self.assertContains(stu_list, "Orientation Week")
        self.assertContains(stu_list, "Physics Lab Reminder")
        self.assertNotContains(stu_list, "Lecturers Briefing")

        # Dashboard renders Latest Announcements for all roles
        for user in (self.admin_user, self.lec_user, self.stu_user):
            self.client.force_login(user)
            dash = self.client.get(reverse("dashboard:main_dashboard"))
            self.assertContains(dash, "Orientation Week")
            self.assertContains(dash, list_url)

        # Deletion rules: GET -> 405; non-author non-admin -> 403; author deletes own; admin deletes any
        del_cg_url = reverse("dashboard:announcement_delete", args=[ann_cg.id])
        self.client.force_login(self.stu_user)
        self.assertEqual(self.client.get(del_cg_url).status_code, 405)
        self.assertEqual(self.client.post(del_cg_url).status_code, 403)

        self.client.force_login(self.other_lec_user)
        self.assertEqual(self.client.post(del_cg_url).status_code, 403)

        self.client.force_login(self.lec_user)
        self.assertRedirects(self.client.post(del_cg_url), list_url)
        self.assertFalse(Announcement.objects.filter(pk=ann_cg.id).exists())

        del_all_url = reverse("dashboard:announcement_delete", args=[ann_all.id])
        self.client.force_login(self.admin_user)
        self.assertRedirects(self.client.post(del_all_url), list_url)
        self.assertFalse(Announcement.objects.filter(pk=ann_all.id).exists())
