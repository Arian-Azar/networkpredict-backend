from django.contrib.auth import get_user_model
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APITestCase

from .models import Network

User = get_user_model()


class NetworkModelTests(APITestCase):
    def test_name_must_be_unique(self):
        Network.objects.create(name="core-backbone")
        with self.assertRaises(Exception):
            Network.objects.create(name="core-backbone")

    def test_capacity_threshold_is_optional(self):
        network = Network.objects.create(name="edge-1")
        self.assertIsNone(network.capacity_threshold_mbps)


class NetworkPermissionTests(APITestCase):
    def setUp(self):
        self.admin = User.objects.create_user(
            username="admin", email="admin@example.com", password="pw12345678", role=User.Role.ADMIN
        )
        self.analyst = User.objects.create_user(
            username="analyst", email="analyst@example.com", password="pw12345678", role=User.Role.ANALYST
        )
        self.viewer = User.objects.create_user(
            username="viewer", email="viewer@example.com", password="pw12345678", role=User.Role.VIEWER
        )
        self.list_url = reverse("networks:network-list")

    def test_viewer_can_read_but_not_create(self):
        self.client.force_authenticate(user=self.viewer)

        read = self.client.get(self.list_url)
        self.assertEqual(read.status_code, status.HTTP_200_OK)

        write = self.client.post(self.list_url, {"name": "viewer-attempt"})
        self.assertEqual(write.status_code, status.HTTP_403_FORBIDDEN)

    def test_analyst_can_create(self):
        self.client.force_authenticate(user=self.analyst)
        response = self.client.post(self.list_url, {"name": "analyst-net"})
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(Network.objects.get(name="analyst-net").created_by, self.analyst)

    def test_admin_can_create(self):
        self.client.force_authenticate(user=self.admin)
        response = self.client.post(self.list_url, {"name": "admin-net"})
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)

    def test_anonymous_cannot_read(self):
        response = self.client.get(self.list_url)
        self.assertIn(response.status_code, (status.HTTP_401_UNAUTHORIZED, status.HTTP_403_FORBIDDEN))
