from django.contrib.auth.models import AbstractUser
from django.db import models


class CustomUser(AbstractUser):
    """
    The project's single user model. Role drives permissions across every
    other app (Section 12 of the proposal); there is no per-object ownership
    model in this scope, so role is the only authorization axis.
    """

    class Role(models.TextChoices):
        ADMIN = "admin", "Admin"
        ANALYST = "analyst", "Analyst"
        VIEWER = "viewer", "Viewer"

    email = models.EmailField(unique=True)
    role = models.CharField(max_length=20, choices=Role.choices, default=Role.VIEWER)

    def save(self, *args, **kwargs):
        if self.is_superuser:
            self.role = self.Role.ADMIN
        super().save(*args, **kwargs)

    def is_admin(self) -> bool:
        return self.role == self.Role.ADMIN

    def is_analyst(self) -> bool:
        return self.role == self.Role.ANALYST

    def can_manage(self) -> bool:
        """Admins and Analysts can manage networks/datasets/training; Viewers cannot."""
        return self.role in {self.Role.ADMIN, self.Role.ANALYST}

    def __str__(self) -> str:
        return self.username
#This