from django.test import TestCase
from django.urls import reverse

from accounts.models import User


class RolePermissionTests(TestCase):
    def setUp(self):
        self.hr_user = User.objects.create_user(username="hr_test", password="testpass123", role=User.Role.HR)
        self.admin_user = User.objects.create_superuser(username="admin_test", password="testpass123", role=User.Role.ADMIN)

    def test_hr_user_can_access_hr_dashboard(self):
        self.client.login(username="hr_test", password="testpass123")
        response = self.client.get(reverse("dashboard:home"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "HR dashboard")

    def test_superuser_always_sees_admin_dashboard_regardless_of_role(self):
        self.client.login(username="admin_test", password="testpass123")
        response = self.client.get(reverse("dashboard:home"))
        self.assertContains(response, "Admin dashboard")

    def test_anonymous_user_redirected_to_login(self):
        response = self.client.get(reverse("dashboard:home"))
        self.assertEqual(response.status_code, 302)
        self.assertIn("/accounts/login/", response.url)