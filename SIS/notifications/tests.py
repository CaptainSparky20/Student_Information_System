from django.test import TestCase, override_settings
from django.urls import reverse

from accounts.models import CustomUser
from notifications.models import Notification


@override_settings(PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"])
class NotificationsTests(TestCase):
    def setUp(self):
        self.user1 = CustomUser.objects.create_user(
            email="u1@example.com",
            password="User1Pass!2026",
            identity_card_number="010101-14-1111",
            full_name="User One",
            role=CustomUser.Role.STUDENT,
        )
        self.user2 = CustomUser.objects.create_user(
            email="u2@example.com",
            password="User2Pass!2026",
            identity_card_number="020202-14-2222",
            full_name="User Two",
            role=CustomUser.Role.STUDENT,
        )
        self.notif = Notification.objects.create(recipient=self.user1, message="Hello student!")

    def test_notification_list_and_mark_as_read(self):
        self.client.force_login(self.user1)
        list_resp = self.client.get(reverse("notifications:list"))
        self.assertEqual(list_resp.status_code, 200)
        self.assertContains(list_resp, "Hello student!")

        mark_url = reverse("notifications:mark_as_read", args=[self.notif.pk])
        self.assertEqual(self.client.get(mark_url).status_code, 200)

        post_resp = self.client.post(mark_url)
        self.assertRedirects(post_resp, reverse("notifications:list"))
        self.notif.refresh_from_db()
        self.assertTrue(self.notif.is_read)

    def test_other_user_cannot_mark_someone_elses_notification(self):
        self.client.force_login(self.user2)
        mark_url = reverse("notifications:mark_as_read", args=[self.notif.pk])
        self.assertEqual(self.client.post(mark_url).status_code, 404)

    def test_notification_list_paginates(self):
        for i in range(27):
            Notification.objects.create(recipient=self.user1, message=f"Notice #{i}")
        self.client.force_login(self.user1)

        resp_p1 = self.client.get(reverse("notifications:list"))
        self.assertEqual(resp_p1.status_code, 200)
        self.assertEqual(len(resp_p1.context["page_obj"]), 25)
        self.assertContains(resp_p1, "page=2")

        resp_p2 = self.client.get(reverse("notifications:list"), {"page": 2})
        self.assertEqual(resp_p2.status_code, 200)
        self.assertEqual(len(resp_p2.context["page_obj"]), 3)

