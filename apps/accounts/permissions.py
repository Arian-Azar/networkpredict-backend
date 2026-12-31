"""
Role-based permission classes (Section 12 of the proposal).

| Action                                        | Admin | Analyst | Viewer |
|------------------------------------------------|-------|---------|--------|
| Manage users                                    | Yes   | No      | No     |
| Manage networks / datasets / trigger training    | Yes   | Yes     | No     |
| View dashboards, predictions, reports            | Yes   | Yes     | Yes    |
| Acknowledge / resolve alerts                     | Yes   | Yes     | No     |

These classes only check `request.user.role`. There is no per-object
ownership model in the initial scope: any Analyst can act on any network
or dataset.
"""
#This
from rest_framework.permissions import SAFE_METHODS, BasePermission


class IsAdmin(BasePermission):
    """Full access; used for user management endpoints."""

    def has_permission(self, request, view) -> bool:
        return bool(
            request.user
            and request.user.is_authenticated
            and request.user.is_admin()
        )


class IsAnalystOrAdminForWriteElseReadOnly(BasePermission):
    """
    The default permission for Network/Dataset endpoints: any authenticated
    user (including Viewer) can read, but only Admin or Analyst can write.
    """

    def has_permission(self, request, view) -> bool:
        if not (request.user and request.user.is_authenticated):
            return False
        if request.method in SAFE_METHODS:
            return True
        return request.user.can_manage()
