from django.test import TestCase, override_settings
from django.urls import reverse

from accounts.decorators import role_required
from accounts.models import CustomUser
from core.models import Department


@override_settings(PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"])
class AccountsAuthTests(TestCase):
    def setUp(self):
        self.dept = Department.objects.create(name="Computer Science")
        self.student_user = CustomUser.objects.create_user(
            email="student@example.com",
            password="StrongPass!2026",
            identity_card_number="010101-14-1234",
            full_name="Ali Bin Abu",
            short_name="Ali",
            role=CustomUser.Role.STUDENT,
            department=self.dept,
        )

    def test_create_user_without_password_sets_unusable_password(self):
        user = CustomUser.objects.create_user(
            email="nopass@example.com",
            password=None,
            identity_card_number="020202-14-5678",
            full_name="No Pass User",
        )
        self.assertFalse(user.has_usable_password())
        self.assertFalse(user.check_password("password123"))

    def test_unified_login_by_email_and_ic_case_insensitive(self):
        url = reverse("accounts:login")
        resp = self.client.post(url, {"identifier": "STUDENT@EXAMPLE.COM", "password": "StrongPass!2026"})
        self.assertRedirects(resp, reverse("dashboard:main_dashboard"))

        self.client.logout()
        resp = self.client.post(url, {"identifier": "010101-14-1234", "password": "StrongPass!2026"})
        self.assertRedirects(resp, reverse("dashboard:main_dashboard"))

    def test_unified_login_respects_safe_next_and_blocks_external_next(self):
        url = reverse("accounts:login")
        target = reverse("dashboard:profile")
        resp = self.client.post(
            f"{url}?next={target}",
            {"identifier": "student@example.com", "password": "StrongPass!2026", "next": target},
        )
        self.assertRedirects(resp, target)

        self.client.logout()
        resp = self.client.post(
            url,
            {"identifier": "student@example.com", "password": "StrongPass!2026", "next": "https://evil.example/phish"},
        )
        self.assertRedirects(resp, reverse("dashboard:main_dashboard"))

    def test_remember_me_controls_session_expiry(self):
        url = reverse("accounts:login")
        self.client.post(url, {"identifier": "student@example.com", "password": "StrongPass!2026"})
        self.assertTrue(self.client.session.get_expire_at_browser_close())

        self.client.logout()
        self.client.post(
            url,
            {"identifier": "student@example.com", "password": "StrongPass!2026", "remember_me": "on"},
        )
        self.assertFalse(self.client.session.get_expire_at_browser_close())

    def test_authenticated_user_redirected_from_login(self):
        self.client.force_login(self.student_user)
        resp = self.client.get(reverse("accounts:login"))
        self.assertRedirects(resp, reverse("dashboard:main_dashboard"))

    def test_role_required_preserves_function_metadata(self):
        @role_required(CustomUser.Role.ADMIN)
        def sample_view(request):
            return None

        self.assertEqual(sample_view.__name__, "sample_view")
