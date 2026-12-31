from django.contrib.auth import get_user_model
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APITestCase

User = get_user_model()

#This
class CustomUserModelTests(APITestCase):
    def test_default_role_is_viewer(self):
        user = User.objects.create_user(username="alice", email="alice@example.com", password="pw12345678")
        self.assertEqual(user.role, User.Role.VIEWER)
        self.assertFalse(user.can_manage())

    def test_admin_and_analyst_can_manage(self):
        admin = User.objects.create_user(
            username="admin1", email="admin1@example.com", password="pw12345678", role=User.Role.ADMIN
        )
        analyst = User.objects.create_user(
            username="analyst1", email="analyst1@example.com", password="pw12345678", role=User.Role.ANALYST
        )
        self.assertTrue(admin.can_manage())
        self.assertTrue(analyst.can_manage())

    def test_email_must_be_unique(self):
        User.objects.create_user(username="bob", email="bob@example.com", password="pw12345678")
        with self.assertRaises(Exception):
            User.objects.create_user(username="bob2", email="bob@example.com", password="pw12345678")


class AuthEndpointTests(APITestCase):
    def test_register_creates_viewer(self):
        url = reverse("accounts:register")
        response = self.client.post(
            url,
            {"username": "newuser", "email": "newuser@example.com", "password": "pw12345678"},
        )
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        user = User.objects.get(username="newuser")
        self.assertEqual(user.role, User.Role.VIEWER)

    def test_login_requires_valid_credentials(self):
        User.objects.create_user(username="carl", email="carl@example.com", password="pw12345678")
        url = reverse("accounts:login")

        bad = self.client.post(url, {"username": "carl", "password": "wrong"})
        self.assertEqual(bad.status_code, status.HTTP_401_UNAUTHORIZED)

        good = self.client.post(url, {"username": "carl", "password": "pw12345678"})
        self.assertEqual(good.status_code, status.HTTP_200_OK)
        self.assertEqual(good.data["username"], "carl")

    def test_me_requires_authentication(self):
        url = reverse("accounts:me")
        # With only SessionAuthentication configured, DRF has no challenge
        # scheme to offer, so an anonymous request is denied with 403
        # (Forbidden) rather than 401 (Unauthorized).
        anonymous = self.client.get(url)
        self.assertEqual(anonymous.status_code, status.HTTP_403_FORBIDDEN)

        user = User.objects.create_user(username="dana", email="dana@example.com", password="pw12345678")
        self.client.force_authenticate(user=user)
        authenticated = self.client.get(url)
        self.assertEqual(authenticated.status_code, status.HTTP_200_OK)
        self.assertEqual(authenticated.data["username"], "dana")

    def test_logout_requires_authentication(self):
        url = reverse("accounts:logout")
        response = self.client.post(url)
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
