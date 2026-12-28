from accounts.models import RoleModulePermission, RoleSubModulePermission
from rest_framework.permissions import BasePermission

ACTION_FLAGS = ("is_view", "is_upload", "is_update", "is_delete", "is_download")
ADMIN_ROLE_CODES = ("ADMIN", "SUPERUSER")


def _validate_action(action: str) -> str:
    if action not in ACTION_FLAGS:
        raise ValueError(
            f"Invalid permission action '{action}'. Expected one of {ACTION_FLAGS}."
        )
    return action


class IsAdminUser(BasePermission):
    """Superuser, or a user holding an active ADMIN/SUPERUSER role."""

    message = "Administrator access is required for this action."

    def has_permission(self, request, view):
        user = request.user
        if not user or not user.is_authenticated:
            return False
        if user.is_superuser:
            return True
        return user.roles.filter(code__in=ADMIN_ROLE_CODES, is_active=True).exists()


class HasModulePermission(BasePermission):
    """
    Usage:
        permission_classes = [IsAuthenticated, HasModulePermission.for_module("Catalogue", "is_upload")]
    """

    module_name = ""
    action = "is_view"
    message = "You do not have permission to perform this action."

    @classmethod
    def for_module(cls, module_name: str, action: str = "is_view"):
        _validate_action(action)
        return type(
            f"HasModulePerm_{module_name}_{action}",
            (cls,),
            {"module_name": module_name, "action": action},
        )

    def has_permission(self, request, view):
        user = request.user
        if not user or not user.is_authenticated:
            return False
        if user.is_superuser:
            return True
        if not user.is_approved:
            return False

        return RoleModulePermission.objects.filter(
            role__users=user,
            role__is_active=True,
            module__name__iexact=self.module_name,
            module__is_active=True,
            **{self.action: True},
        ).exists()


class HasSubModulePermission(BasePermission):
    module_name = ""
    submodule_name = ""
    navigate_route = ""
    action = "is_view"
    message = "You do not have permission to perform this action."

    @classmethod
    def for_submodule(cls, module_name: str, submodule_name: str, action: str = "is_view"):
        _validate_action(action)
        return type(
            f"HasSubModulePerm_{module_name}_{submodule_name}_{action}",
            (cls,),
            {
                "module_name": module_name,
                "submodule_name": submodule_name,
                "navigate_route": "",
                "action": action,
            },
        )

    @classmethod
    def for_submodule_route(cls, navigate_route: str, action: str = "is_view"):
        _validate_action(action)
        return type(
            f"HasSubModuleRoutePerm_{action}",
            (cls,),
            {
                "module_name": "",
                "submodule_name": "",
                "navigate_route": navigate_route,
                "action": action,
            },
        )

    def has_permission(self, request, view):
        user = request.user
        if not user or not user.is_authenticated:
            return False
        if user.is_superuser:
            return True
        if not user.is_approved:
            return False

        filters = {
            "role__users": user,
            "role__is_active": True,
            "sub_module__is_active": True,
            "sub_module__module__is_active": True,
            self.action: True,
        }
        if self.navigate_route:
            filters["sub_module__navigate_route__iexact"] = self.navigate_route
        else:
            filters["sub_module__module__name__iexact"] = self.module_name
            filters["sub_module__name__iexact"] = self.submodule_name

        return RoleSubModulePermission.objects.filter(**filters).exists()
