from academics.models import *
from accounts.services.otp_service import send_otp_notification
from accounts.services.permission_service import build_user_permissions_payload
from accounts.services.student_excel_service import *
from core.cache_constants import *
from core.cache_hooks import *
from core.schema import auto_schema
from django.contrib.auth.tokens import default_token_generator
from django.db import transaction
from django.db.models import ProtectedError
from django.http import HttpResponse
from django.utils import timezone
from django.utils.encoding import force_str
from django.utils.http import urlsafe_base64_decode
from rest_framework import status
from rest_framework.exceptions import ValidationError
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.views import APIView
from decimal import Decimal
from django.db.models import Count, DecimalField, Q, Sum, Value
from django.db.models.functions import Coalesce
from orders.models import Order
from utils.email_service import (
    send_account_activation_email,
    send_account_approval_email,
    send_password_reset_email,
)
from utils.filters import *
from utils.otp import generate_otp_code, get_otp_expiry
from utils.pagination import *
from utils.permissions import *
from utils.responses import *
from utils.responses import error_response, success_response

from .models import *
from .serializers import *
from django.contrib.auth.signals import user_logged_in


class SendOTPView(APIView):
    permission_classes = [AllowAny]

    @auto_schema(
        summary="Send OTP", request=SendOTPSerializer, response=SendOTPSerializer
    )
    def post(self, request):
        serializer = SendOTPSerializer(data=request.data)
        try:
            serializer.is_valid(raise_exception=True)
        except ValidationError as e:
            return error_response(errors=e.detail, message="Invalid OTP request.")

        target = serializer.validated_data["target"]
        channel = serializer.validated_data["channel"]
        purpose = serializer.validated_data["purpose"]

        # Purge expired OTPs across the table + any previous OTPs for this target & purpose
        OTPVerification.objects.filter(expires_at__lt=timezone.now()).delete()
        OTPVerification.objects.filter(target=target, purpose=purpose).delete()

        otp_code = generate_otp_code()
        OTPVerification.objects.create(
            target=target,
            channel=channel,
            purpose=purpose,
            otp_code=otp_code,
            expires_at=get_otp_expiry(minutes=10),
        )

        send_otp_notification(target=target, otp_code=otp_code, channel=channel)
        return success_response(
            data={"target": target, "channel": channel},
            message=f"OTP sent successfully via {channel.lower()}.",
            status_code=status.HTTP_200_OK,
        )


class VerifyOTPView(APIView):
    permission_classes = [AllowAny]

    @auto_schema(
        summary="verify OTP", request=VerifyOTPSerializer, response=VerifyOTPSerializer
    )
    def post(self, request):
        serializer = VerifyOTPSerializer(data=request.data)
        try:
            serializer.is_valid(raise_exception=True)
        except ValidationError as e:
            return error_response(errors=e.detail, message="Validation failed.")

        target = serializer.validated_data["target"]
        otp_code = serializer.validated_data["otp_code"]
        purpose = serializer.validated_data["purpose"]

        otp_obj = (
            OTPVerification.objects.filter(
                target=target, otp_code=otp_code, purpose=purpose, is_used=False
            )
            .order_by("-created_at")
            .first()
        )

        if not otp_obj or not otp_obj.is_valid():
            return error_response(
                errors={"otp_code": "Invalid or expired OTP."},
                message="OTP verification failed.",
                status_code=status.HTTP_400_BAD_REQUEST,
            )

        channel = otp_obj.channel
        # Delete the verified OTP immediately so the table stays clean
        OTPVerification.objects.filter(target=target, purpose=purpose).delete()

        user = (
            User.objects.filter(email=target).first()
            or User.objects.filter(phone=target).first()
        )
        if user:
            if channel == "EMAIL":
                user.is_email_verified = True
            else:
                user.is_phone_verified = True
            user.save(update_fields=["is_email_verified", "is_phone_verified"])

            if user.is_approved:
                refresh = RefreshToken.for_user(user)
                return success_response(
                    data={
                        "access": str(refresh.access_token),
                        "refresh": str(refresh),
                        "user": UserSerializer(user).data,
                    },
                    message="OTP verified successfully.",
                    status_code=status.HTTP_200_OK,
                )
        return success_response(
            message="OTP verified successfully.", status_code=status.HTTP_200_OK
        )


class RegisterView(APIView):
    permission_classes = [AllowAny]
    parser_classes = [MultiPartParser, FormParser, JSONParser]

    @auto_schema(
        summary="Register User", request=RegisterSerializer, response=RegisterSerializer
    )
    def post(self, request):
        serializer = RegisterSerializer(data=request.data)
        try:
            serializer.is_valid(raise_exception=True)
        except ValidationError as e:
            return error_response(
                errors=e.detail,
                message="Registration failed.",
                status_code=status.HTTP_400_BAD_REQUEST,
            )

        user = serializer.save()
        return success_response(
            data=UserSerializer(user, context={"request": request}).data,
            message="Account created successfully!",
            status_code=status.HTTP_201_CREATED,
        )


class LoginView(APIView):
    permission_classes = [AllowAny]

    @auto_schema(
        summary="Login User", request=LoginSerializer, response=LoginSerializer
    )
    def post(self, request):
        serializer = LoginSerializer(data=request.data)
        try:
            serializer.is_valid(raise_exception=True)
        except ValidationError as e:
            return error_response(
                errors=e.detail,
                message="Authentication failed.",
                status_code=status.HTTP_401_UNAUTHORIZED,
            )

        tokens = serializer.get_tokens()
        user = serializer.validated_data.get("user") or getattr(serializer, "user", None)
        if user:
            user_logged_in.send(sender=user.__class__, request=request, user=user)
        return success_response(
            data=tokens,
            message="Login successful. Authorization granted.",
            status_code=status.HTTP_200_OK,
        )


class ProfileView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        serializer = UserSerializer(request.user)
        return success_response(
            data=serializer.data,
            message="Profile retrieved successfully.",
            status_code=status.HTTP_200_OK,
        )


class RoleView(APIView):
    permission_classes = [IsAuthenticated]

    @auto_schema(
        summary="Get all roles or a single role by ID",
        params={"id": int},
        response=RoleSerializer,
        many=True,
    )
    @CacheHook.cache_api_response(namespace=CacheKeys.ROLES, timeout=CacheTTL.SHORT)
    def get(self, request):
        role_id = request.query_params.get("id")

        if role_id:
            try:
                obj = Role.objects.get(id=role_id)
                serializer = RoleSerializer(obj)
                return success_response(
                    data=serializer.data,
                    message="Role retrieved successfully.",
                    status_code=status.HTTP_200_OK,
                )
            except Role.DoesNotExist:
                return error_response(
                    message="Role not found.",
                    status_code=status.HTTP_404_NOT_FOUND,
                )

        queryset = Role.objects.all().order_by("-created_at")
        serializer = RoleSerializer(queryset, many=True)
        return success_response(
            data=serializer.data,
            message="Roles retrieved successfully.",
            status_code=status.HTTP_200_OK,
        )

    # CREATE
    @auto_schema(
        summary="Create a new role",
        request=RoleSerializer,
        response=RoleSerializer,
    )
    def post(self, request):
        serializer = RoleSerializer(data=request.data)
        try:
            serializer.is_valid(raise_exception=True)
        except ValidationError as e:
            return error_response(
                errors=e.detail,
                message="Validation failed.",
                status_code=status.HTTP_400_BAD_REQUEST,
            )

        serializer.save()
        CacheHook.bump_version(CacheKeys.ROLES)
        return success_response(
            data=serializer.data,
            message="Role created successfully.",
            status_code=status.HTTP_201_CREATED,
        )

    @auto_schema(
        summary="Update an existing role",
        params={"id*": int},
        request=RoleSerializer,
        response=RoleSerializer,
    )
    def put(self, request):
        role_id = request.query_params.get("id")
        if not role_id:
            return error_response(
                message="ID parameter is required for update.",
                status_code=status.HTTP_400_BAD_REQUEST,
            )

        try:
            obj = Role.objects.get(id=role_id)
        except Role.DoesNotExist:
            return error_response(
                message="Role not found.",
                status_code=status.HTTP_404_NOT_FOUND,
            )

        serializer = RoleSerializer(obj, data=request.data, partial=True)
        try:
            serializer.is_valid(raise_exception=True)
        except ValidationError as e:
            return error_response(
                errors=e.detail,
                message="Validation failed.",
                status_code=status.HTTP_400_BAD_REQUEST,
            )

        serializer.save()
        CacheHook.bump_version(CacheKeys.ROLES)
        return success_response(
            data=serializer.data,
            message="Role updated successfully.",
            status_code=status.HTTP_200_OK,
        )

    @auto_schema(
        summary="Delete a role",
        params={"id*": int},
    )
    def delete(self, request):
        role_id = request.query_params.get("id")
        if not role_id:
            return error_response(
                message="ID parameter is required for deletion.",
                status_code=status.HTTP_400_BAD_REQUEST,
            )

        try:
            obj = Role.objects.get(id=role_id)
            obj.delete()
            CacheHook.bump_version(CacheKeys.ROLES)
            return success_response(
                message="Role deleted successfully.",
                status_code=status.HTTP_200_OK,
            )
        except Role.DoesNotExist:
            return error_response(
                message="Role not found.",
                status_code=status.HTTP_404_NOT_FOUND,
            )
        except ProtectedError:
            return error_response(
                errors={
                    "detail": "Cannot delete role because it is assigned to active users."
                },
                message="Role is currently in use.",
                status_code=status.HTTP_400_BAD_REQUEST,
            )


class UserPermissionsAPIView(APIView):
    """
    GET /api/auth/permissions/
    Returns the logged-in user's allowed screens (modules) and CRUD/download flags.
    """

    permission_classes = [IsAuthenticated]

    @auto_schema(summary="Get logged-in user's module permissions")
    @CacheHook.cache_api_response(
        namespace=CacheKeys.PERMISSIONS,
        timeout=CacheTTL.MEDIUM,
        vary_on_user=True,
    )
    def get(self, request):
        user = request.user

        if not user.is_approved and not user.is_superuser:
            return error_response(
                errors={"detail": "Account pending administrator approval."},
                message="Account not approved",
                status_code=status.HTTP_403_FORBIDDEN,
            )

        # Modules carry their visible submodules nested under 'submodules'.
        return success_response(
            data=build_user_permissions_payload(user),
            message="Permissions fetched successfully.",
        )


class ModuleAPIView(APIView):
    """
    GET    /api/auth/modules/         -> List all active modules
    GET    /api/auth/modules/?id=1    -> Single module
    POST   /api/auth/modules/         -> Create module
    PUT    /api/auth/modules/?id=1    -> Update module
    DELETE /api/auth/modules/?id=1    -> Delete module
    """

    permission_classes = [IsAuthenticated]
    pagination_class = StandardPagination

    @auto_schema(
        summary="Get all modules or a single module by ID",
        params={"id": int},
        response=ModuleSerializer,
        many=True,
    )
    @CacheHook.cache_api_response(
        namespace=CacheKeys.PERMISSIONS, timeout=CacheTTL.LONG
    )
    def get(self, request):
        mod_id = request.query_params.get("id")
        is_dropdown = request.query_params.get("is_dropdown", "").lower() == "true"

        if mod_id:
            try:
                obj = Module.objects.prefetch_related("sub_modules").get(id=mod_id)
                return success_response(data=ModuleSerializer(obj).data)
            except Module.DoesNotExist:
                return error_response(
                    errors={"detail": "Module not found."}, status_code=404
                )

        qs = Module.objects.prefetch_related("sub_modules").order_by("id")

        search = request.query_params.get("search", "").strip()
        if search:
            qs = qs.filter(name__icontains=search)

        if is_dropdown:
            return success_response(data=ModuleSerializer(qs, many=True).data)

        paginator = self.pagination_class()
        page = paginator.paginate_queryset(qs, request, view=self)
        serializer = ModuleSerializer(page, many=True)
        return paginator.get_paginated_response(serializer.data)

    @auto_schema(
        summary="Create a new module",
        request=ModuleSerializer,
        response=ModuleSerializer,
    )
    def post(self, request):
        try:
            serializer = ModuleSerializer(data=request.data)
            serializer.is_valid(raise_exception=True)
            serializer.save()
            CacheHook.bump_version(CacheKeys.PERMISSIONS)
            return success_response(
                data=serializer.data,
                message="Module created successfully.",
                status_code=status.HTTP_201_CREATED,
            )
        except ValidationError as e:
            return error_response(errors=e.detail, message="Validation failed.")

    @auto_schema(
        summary="Update an existing module",
        params={"id*": int},
        request=ModuleSerializer,
        response=ModuleSerializer,
    )
    def put(self, request):
        mod_id = request.query_params.get("id")
        if not mod_id:
            return error_response(
                errors={"detail": "Query parameter ?id= is required."}
            )
        try:
            obj = Module.objects.get(id=mod_id)
            serializer = ModuleSerializer(obj, data=request.data, partial=True)
            serializer.is_valid(raise_exception=True)
            serializer.save()
            CacheHook.bump_version(CacheKeys.PERMISSIONS)
            return success_response(
                data=serializer.data, message="Module updated successfully."
            )
        except Module.DoesNotExist:
            return error_response(
                errors={"detail": "Module not found."}, status_code=404
            )
        except ValidationError as e:
            return error_response(errors=e.detail, message="Validation failed.")

    @auto_schema(
        summary="Delete a module",
        params={"id*": int},
    )
    def delete(self, request):
        mod_id = request.query_params.get("id")
        if not mod_id:
            return error_response(
                errors={"detail": "Query parameter ?id= is required."}
            )
        deleted, _ = Module.objects.filter(id=mod_id).delete()
        CacheHook.bump_version(CacheKeys.PERMISSIONS)
        if not deleted:
            return error_response(
                errors={"detail": "Module not found."}, status_code=404
            )
        return success_response(message="Module deleted successfully.")


class RoleModulePermissionAPIView(APIView):
    """
    Admin API to manage Role -> Module permissions.
    GET    /api/auth/role-permissions/           -> List all (or filter by ?role_id=)
    GET    /api/auth/role-permissions/?id=1      -> Single record
    POST   /api/auth/role-permissions/           -> Create mapping
    PUT    /api/auth/role-permissions/?id=1      -> Update flags
    DELETE /api/auth/role-permissions/?id=1      -> Delete mapping
    """

    permission_classes = [
        IsAuthenticated
    ]  # Restrict to ADMIN via HasModulePermission below

    @auto_schema(
        summary="Get role-module permissions (all, by role_id, or single by id)",
        params={"id": int, "role_id": int},
        response=RoleModulePermissionSerializer,
        many=True,
    )
    @CacheHook.cache_api_response(
        namespace=CacheKeys.PERMISSIONS, timeout=CacheTTL.LONG
    )
    def get(self, request):
        perm_id = request.query_params.get("id")
        role_id = request.query_params.get("role_id")

        if perm_id:
            try:
                obj = RoleModulePermission.objects.select_related("role", "module").get(
                    id=perm_id
                )
                return success_response(data=RoleModulePermissionSerializer(obj).data)
            except RoleModulePermission.DoesNotExist:
                return error_response(
                    errors={"detail": "Permission record not found."}, status_code=404
                )

        qs = RoleModulePermission.objects.select_related("role", "module").all()
        if role_id:
            qs = qs.filter(role_id=role_id)

        return success_response(data=RoleModulePermissionSerializer(qs, many=True).data)

    @auto_schema(
        summary="Create role-module permission mapping",
        request=RoleModulePermissionSerializer,
        response=RoleModulePermissionSerializer,
    )
    # def post(self, request):
    #     try:
    #         serializer = RoleModulePermissionSerializer(data=request.data)
    #         serializer.is_valid(raise_exception=True)
    #         serializer.save()
    #         CacheHook.bump_version(CacheKeys.PERMISSIONS)
    #         return success_response(
    #             data=serializer.data,
    #             message="Role module permission created.",
    #             status_code=status.HTTP_201_CREATED,
    #         )
    #     except ValidationError as e:
    #         return error_response(errors=e.detail, message="Validation failed.")
    def post(self, request):
        role_id = request.data.get("role")
        module_id = request.data.get("module")
        if not role_id or not module_id:
            return error_response(
                errors={"detail": "Both 'role' and 'module' are required."},
                message="Validation failed.",
                status_code=status.HTTP_400_BAD_REQUEST,
            )

        instance = RoleModulePermission.objects.filter(
            role_id=role_id, module_id=module_id
        ).first()

        serializer = RoleModulePermissionSerializer(
            instance, data=request.data, partial=bool(instance)
        )
        try:
            serializer.is_valid(raise_exception=True)
        except ValidationError as e:
            return error_response(
                errors=e.detail,
                message="Validation failed.",
                status_code=status.HTTP_400_BAD_REQUEST,
            )

        serializer.save()
        CacheHook.bump_version(CacheKeys.PERMISSIONS)
        return success_response(
            data=serializer.data,
            message="Role permissions saved successfully.",
            status_code=status.HTTP_200_OK if instance else status.HTTP_201_CREATED,
        )

    @auto_schema(
        summary="Update role-module permission flags",
        params={"id*": int},
        request=RoleModulePermissionSerializer,
        response=RoleModulePermissionSerializer,
    )
    def put(self, request):
        perm_id = request.query_params.get("id")
        if not perm_id:
            return error_response(
                errors={"detail": "Query parameter ?id= is required."}
            )

        try:
            obj = RoleModulePermission.objects.get(id=perm_id)
            serializer = RoleModulePermissionSerializer(
                obj, data=request.data, partial=True
            )
            serializer.is_valid(raise_exception=True)
            serializer.save()
            CacheHook.bump_version(CacheKeys.PERMISSIONS)
            return success_response(
                data=serializer.data, message="Permissions updated."
            )
        except RoleModulePermission.DoesNotExist:
            return error_response(
                errors={"detail": "Permission record not found."}, status_code=404
            )
        except ValidationError as e:
            return error_response(errors=e.detail, message="Validation failed.")

    @auto_schema(
        summary="Delete role-module permission mapping",
        params={"id*": int},
    )
    def delete(self, request):
        perm_id = request.query_params.get("id")
        if not perm_id:
            return error_response(
                errors={"detail": "Query parameter ?id= is required."}
            )

        deleted, _ = RoleModulePermission.objects.filter(id=perm_id).delete()
        CacheHook.bump_version(CacheKeys.PERMISSIONS)
        if not deleted:
            return error_response(
                errors={"detail": "Permission record not found."}, status_code=404
            )
        return success_response(message="Permission record deleted.")


class SubModuleAPIView(APIView):
    """
    GET    /api/auth/submodules/             -> List all (filter ?module_id=) or ?id=1
    POST   /api/auth/submodules/             -> Create (admin only)
    PUT    /api/auth/submodules/?id=1        -> Update (admin only)
    DELETE /api/auth/submodules/?id=1        -> Delete (admin only)
    """

    permission_classes = [IsAuthenticated]

    def get_permissions(self):
        if self.request.method == "GET":
            return [IsAuthenticated()]
        return [IsAuthenticated(), IsAdminUser()]

    @auto_schema(
        summary="Get submodules (all, by module_id, or single by id)",
        params={"id": int, "module_id": int},
        response=SubModuleSerializer,
        many=True,
    )
    @CacheHook.cache_api_response(
        namespace=CacheKeys.PERMISSIONS, timeout=CacheTTL.LONG
    )
    def get(self, request):
        sub_id = request.query_params.get("id")
        if sub_id:
            try:
                obj = SubModule.objects.select_related("module").get(id=sub_id)
                return success_response(data=SubModuleSerializer(obj).data)
            except SubModule.DoesNotExist:
                return error_response(
                    errors={"detail": "SubModule not found."}, status_code=404
                )

        qs = SubModule.objects.select_related("module").order_by("module_id", "id")
        module_id = request.query_params.get("module_id")
        if module_id:
            qs = qs.filter(module_id=module_id)
        return success_response(data=SubModuleSerializer(qs, many=True).data)

    @auto_schema(
        summary="Create a submodule",
        request=SubModuleSerializer,
        response=SubModuleSerializer,
    )
    def post(self, request):
        try:
            serializer = SubModuleSerializer(data=request.data)
            serializer.is_valid(raise_exception=True)
            serializer.save()
            CacheHook.bump_version(CacheKeys.PERMISSIONS)
            return success_response(
                data=serializer.data,
                message="SubModule created successfully.",
                status_code=status.HTTP_201_CREATED,
            )
        except ValidationError as e:
            return error_response(errors=e.detail, message="Validation failed.")

    @auto_schema(
        summary="Update a submodule",
        params={"id*": int},
        request=SubModuleSerializer,
        response=SubModuleSerializer,
    )
    def put(self, request):
        sub_id = request.query_params.get("id")
        if not sub_id:
            return error_response(
                errors={"detail": "Query parameter ?id= is required."}
            )
        try:
            obj = SubModule.objects.get(id=sub_id)
            serializer = SubModuleSerializer(obj, data=request.data, partial=True)
            serializer.is_valid(raise_exception=True)
            serializer.save()
            CacheHook.bump_version(CacheKeys.PERMISSIONS)
            return success_response(
                data=serializer.data, message="SubModule updated successfully."
            )
        except SubModule.DoesNotExist:
            return error_response(
                errors={"detail": "SubModule not found."}, status_code=404
            )
        except ValidationError as e:
            return error_response(errors=e.detail, message="Validation failed.")

    @auto_schema(summary="Delete a submodule", params={"id*": int})
    def delete(self, request):
        sub_id = request.query_params.get("id")
        if not sub_id:
            return error_response(
                errors={"detail": "Query parameter ?id= is required."}
            )
        deleted, _ = SubModule.objects.filter(id=sub_id).delete()
        CacheHook.bump_version(CacheKeys.PERMISSIONS)
        if not deleted:
            return error_response(
                errors={"detail": "SubModule not found."}, status_code=404
            )
        return success_response(message="SubModule deleted successfully.")


class RoleSubModulePermissionAPIView(APIView):
    """
    Admin API to manage Role -> SubModule permissions (independent of module flags).
    GET    /api/auth/role-submodule-permissions/          -> List all (?role_id= / ?submodule_id= / ?module_id=)
    GET    /api/auth/role-submodule-permissions/?id=1     -> Single record
    POST   /api/auth/role-submodule-permissions/          -> Create or update (upsert on role+submodule)
    PUT    /api/auth/role-submodule-permissions/?id=1     -> Update flags
    DELETE /api/auth/role-submodule-permissions/?id=1     -> Delete mapping
    Writes are restricted to ADMIN/SUPERUSER roles or superusers.
    """

    permission_classes = [IsAuthenticated]

    def get_permissions(self):
        if self.request.method == "GET":
            return [IsAuthenticated()]
        return [IsAuthenticated(), IsAdminUser()]

    @auto_schema(
        summary="Get role-submodule permissions (all, filtered, or single by id)",
        params={"id": int, "role_id": int, "submodule_id": int, "module_id": int},
        response=RoleSubModulePermissionSerializer,
        many=True,
    )
    @CacheHook.cache_api_response(
        namespace=CacheKeys.PERMISSIONS, timeout=CacheTTL.LONG
    )
    def get(self, request):
        perm_id = request.query_params.get("id")
        if perm_id:
            try:
                obj = RoleSubModulePermission.objects.select_related(
                    "role", "sub_module__module"
                ).get(id=perm_id)
                return success_response(
                    data=RoleSubModulePermissionSerializer(obj).data
                )
            except RoleSubModulePermission.DoesNotExist:
                return error_response(
                    errors={"detail": "Permission record not found."}, status_code=404
                )

        qs = RoleSubModulePermission.objects.select_related(
            "role", "sub_module__module"
        ).all()
        if request.query_params.get("role_id"):
            qs = qs.filter(role_id=request.query_params["role_id"])
        if request.query_params.get("sub_module_id"):
            qs = qs.filter(submodule_id=request.query_params["submodule_id"])
        if request.query_params.get("module_id"):
            qs = qs.filter(submodule__module_id=request.query_params["module_id"])
        return success_response(
            data=RoleSubModulePermissionSerializer(qs, many=True).data
        )

    @auto_schema(
        summary="Create or update role-submodule permission mapping",
        request=RoleSubModulePermissionSerializer,
        response=RoleSubModulePermissionSerializer,
    )
    def post(self, request):
        role_id = request.data.get("role")
        sub_module_id = request.data.get("sub_module") or request.data.get("submodule")
        if not role_id or not sub_module_id:
            return error_response(
                errors={"detail": "Both 'role' and 'sub_module' are required."},
                message="Validation failed.",
                status_code=status.HTTP_400_BAD_REQUEST,
            )

        payload = request.data.copy()
        payload["sub_module"] = sub_module_id

        with transaction.atomic():
            instance = RoleSubModulePermission.objects.filter(
                role_id=role_id, sub_module_id=sub_module_id
            ).first()
            serializer = RoleSubModulePermissionSerializer(
                instance, data=payload, partial=bool(instance)
            )
            try:
                serializer.is_valid(raise_exception=True)
            except ValidationError as e:
                return error_response(
                    errors=e.detail,
                    message="Validation failed.",
                    status_code=status.HTTP_400_BAD_REQUEST,
                )
            serializer.save()
            CacheHook.bump_version(CacheKeys.PERMISSIONS)
        return success_response(
            data=serializer.data,
            message="Role submodule permissions saved successfully.",
            status_code=status.HTTP_200_OK if instance else status.HTTP_201_CREATED,
        )

    @auto_schema(
        summary="Update role-submodule permission flags",
        params={"id*": int},
        request=RoleSubModulePermissionSerializer,
        response=RoleSubModulePermissionSerializer,
    )
    def put(self, request):
        perm_id = request.query_params.get("id")
        if not perm_id:
            return error_response(
                errors={"detail": "Query parameter ?id= is required."}
            )
        try:
            obj = RoleSubModulePermission.objects.get(id=perm_id)
            serializer = RoleSubModulePermissionSerializer(
                obj, data=request.data, partial=True
            )
            serializer.is_valid(raise_exception=True)
            serializer.save()
            CacheHook.bump_version(CacheKeys.PERMISSIONS)
            return success_response(
                data=serializer.data, message="Permissions updated."
            )
        except RoleSubModulePermission.DoesNotExist:
            return error_response(
                errors={"detail": "Permission record not found."}, status_code=404
            )
        except ValidationError as e:
            return error_response(errors=e.detail, message="Validation failed.")

    @auto_schema(
        summary="Delete role-submodule permission mapping", params={"id*": int}
    )
    def delete(self, request):
        perm_id = request.query_params.get("id")
        if not perm_id:
            return error_response(
                errors={"detail": "Query parameter ?id= is required."}
            )
        deleted, _ = RoleSubModulePermission.objects.filter(id=perm_id).delete()
        CacheHook.bump_version(CacheKeys.PERMISSIONS)
        if not deleted:
            return error_response(
                errors={"detail": "Permission record not found."}, status_code=404
            )
        return success_response(message="Permission record deleted.")


class UserView(APIView):
    permission_classes = [IsAuthenticated]

    # READ (List all or retrieve single via ?id=)
    @auto_schema(
        summary="Get all users or a single user by ID",
        params={"id": int},
        response=UserSerializer,
        many=True,
    )
    def get(self, request):
        user_id = request.query_params.get("id")
        base_qs = (
            User.objects.select_related(
                "student_profile",
                "faculty_profile",
            )
            .prefetch_related("roles", "addresses")
            .order_by("-date_joined")
        )

        if user_id:
            try:
                obj = base_qs.get(id=user_id)
                serializer = UserSerializer(obj, context={"request": request})
                return success_response(
                    data=serializer.data,
                    message="User retrieved successfully.",
                    status_code=status.HTTP_200_OK,
                )
            except User.DoesNotExist:
                return error_response(
                    message="User not found.",
                    status_code=status.HTTP_404_NOT_FOUND,
                )

        role_code = request.query_params.get("role")
        is_approved = request.query_params.get("is_approved")

        search = request.query_params.get("search", "").strip()

        queryset = base_qs
        if role_code:
            queryset = queryset.filter(roles__code=role_code.upper())
        if is_approved is not None and is_approved != "":
            queryset = queryset.filter(is_approved=is_approved.lower() == "true")
        if search:
            queryset = queryset.filter(
                Q(full_name__icontains=search)
                | Q(email__icontains=search)
                | Q(phone__icontains=search)
                | Q(username__icontains=search)
            )

        serializer = UserSerializer(
            queryset.distinct(), many=True, context={"request": request}
        )
        return success_response(
            data=serializer.data,
            message="Users retrieved successfully.",
            status_code=status.HTTP_200_OK,
        )

    # CREATE
    @auto_schema(
        summary="Create a new user",
        request=RegisterSerializer,
        response=UserSerializer,
    )
    def post(self, request):
        serializer = RegisterSerializer(data=request.data)
        try:
            serializer.is_valid(raise_exception=True)
        except ValidationError as e:
            return error_response(
                errors=e.detail,
                message="Validation failed.",
                status_code=status.HTTP_400_BAD_REQUEST,
            )

        user = serializer.save()
        return success_response(
            data=UserSerializer(user).data,
            message="User created successfully.",
            status_code=status.HTTP_201_CREATED,
        )

    # UPDATE (via ?id=)
    @auto_schema(
        summary="Update user details, role, or approval status",
        params={"id*": int},
        request=UserSerializer,
        response=UserSerializer,
    )
    def put(self, request):
        user_id = request.query_params.get("id")
        if not user_id:
            return error_response(
                errors={"id": "Query parameter ?id= is required."},
                message="User ID is required.",
                status_code=status.HTTP_400_BAD_REQUEST,
            )

        try:
            obj = User.objects.prefetch_related("roles", "addresses").get(id=user_id)
        except User.DoesNotExist:
            return error_response(
                message="User not found.",
                status_code=status.HTTP_404_NOT_FOUND,
            )
        old_approved = obj.is_approved
        old_active = obj.is_active

        serializer = UserSerializer(obj, data=request.data, partial=True)
        try:
            serializer.is_valid(raise_exception=True)
        except ValidationError as e:
            return error_response(
                errors=e.detail,
                message="Validation failed.",
                status_code=status.HTTP_400_BAD_REQUEST,
            )

        updated_user = serializer.save()

        if updated_user.is_approved != old_approved:
            primary_role = updated_user.roles.first()
            role_label = primary_role.name.title() if primary_role else "Account"
            send_account_approval_email(
                recipient=updated_user.email,
                full_name=updated_user.full_name,
                is_approved=updated_user.is_approved,
                role_name=role_label,
            )

        if updated_user.is_active != old_active:
            send_account_activation_email(
                recipient=updated_user.email,
                full_name=updated_user.full_name,
                is_active=updated_user.is_active,
            )
        return success_response(
            data=serializer.data,
            message="User updated successfully.",
            status_code=status.HTTP_200_OK,
        )

    @auto_schema(
        summary="Deactivate a user account",
        params={"id*": int},
    )
    def delete(self, request):
        user_id = request.query_params.get("id")
        if not user_id:
            return error_response(
                message="ID parameter is required for deletion.",
                status_code=status.HTTP_400_BAD_REQUEST,
            )

        try:
            obj = User.objects.get(id=user_id)
            obj.is_active = False
            obj.save(update_fields=["is_active"])
            return success_response(
                message="User deactivated successfully.",
                status_code=status.HTTP_200_OK,
            )
        except User.DoesNotExist:
            return error_response(
                message="User not found.",
                status_code=status.HTTP_404_NOT_FOUND,
            )


class UserAddressView(APIView):
    """
    GET    /api/auth/addresses/         -> List user's saved addresses (or ?id= for single)
    POST   /api/auth/addresses/         -> Add a new shipping/billing address
    PUT    /api/auth/addresses/?id=1    -> Update an address
    DELETE /api/auth/addresses/?id=1    -> Delete an address
    """

    permission_classes = [IsAuthenticated]

    @auto_schema(
        summary="Get user's saved addresses or a single address by ID",
        params={"id": int},
        response=UserAddressSerializer,
        many=True,
    )
    def get(self, request):
        addr_id = request.query_params.get("id")
        if addr_id:
            address = UserAddress.objects.filter(id=addr_id, user=request.user).first()
            if not address:
                return error_response(
                    message="Address not found.", status_code=status.HTTP_404_NOT_FOUND
                )
            return success_response(data=UserAddressSerializer(address).data)

        addresses = UserAddress.objects.filter(user=request.user)
        return success_response(
            data=UserAddressSerializer(addresses, many=True).data,
            message="Addresses retrieved successfully.",
        )

    @auto_schema(
        summary="Add a new shipping/billing address",
        request=UserAddressSerializer,
        response=UserAddressSerializer,
    )
    def post(self, request):
        serializer = UserAddressSerializer(data=request.data)
        try:
            serializer.is_valid(raise_exception=True)
        except ValidationError as e:
            return error_response(errors=e.detail, message="Invalid address data.")

        # Auto-mark first address as default
        is_first = not UserAddress.objects.filter(user=request.user).exists()
        is_default = serializer.validated_data.get("is_default", False) or is_first

        address = serializer.save(user=request.user, is_default=is_default)
        return success_response(
            data=UserAddressSerializer(address).data,
            message="Address saved successfully.",
            status_code=status.HTTP_201_CREATED,
        )

    @auto_schema(
        summary="Update an existing address",
        params={"id*": int},
        request=UserAddressSerializer,
        response=UserAddressSerializer,
    )
    def put(self, request):
        addr_id = request.query_params.get("id")
        if not addr_id:
            return error_response(
                errors={"id": "Query parameter ?id= is required."},
                message="Address ID missing.",
            )

        address = UserAddress.objects.filter(id=addr_id, user=request.user).first()
        if not address:
            return error_response(
                message="Address not found.", status_code=status.HTTP_404_NOT_FOUND
            )

        serializer = UserAddressSerializer(address, data=request.data, partial=True)
        try:
            serializer.is_valid(raise_exception=True)
        except ValidationError as e:
            return error_response(errors=e.detail, message="Invalid address update.")

        serializer.save()
        return success_response(
            data=serializer.data, message="Address updated successfully."
        )

    @auto_schema(
        summary="Delete a saved address",
        params={"id*": int},
    )
    def delete(self, request):
        addr_id = request.query_params.get("id")
        if not addr_id:
            return error_response(
                errors={"id": "Query parameter ?id= is required."},
                message="Address ID missing.",
            )

        address = UserAddress.objects.filter(id=addr_id, user=request.user).first()
        if not address:
            return error_response(
                message="Address not found.", status_code=status.HTTP_404_NOT_FOUND
            )

        was_default = address.is_default
        address.delete()

        # Promote most recent remaining address to default if the default was deleted
        if was_default:
            next_addr = UserAddress.objects.filter(user=request.user).first()
            if next_addr:
                next_addr.is_default = True
                next_addr.save(update_fields=["is_default"])

        return success_response(message="Address deleted successfully.")


class ForgotPasswordAPIView(APIView):
    """
    Endpoint: POST /api/auth/forgot-password/
    Generates a secure cryptographic reset link and sends it to the user's email.
    """

    permission_classes = [AllowAny]

    @auto_schema(
        summary="Request password reset link",
        request=ForgotPasswordSerializer,
    )
    def post(self, request):
        serializer = ForgotPasswordSerializer(data=request.data)
        if not serializer.is_valid():
            return error_response(errors=serializer.errors, message="Validation Failed")

        email = serializer.validated_data["email"]
        user = User.objects.filter(email__iexact=email, is_active=True).first()
        if user:
            send_password_reset_email(user)

        return success_response(
            data=None,
            message="If the email matches an active account, a secure reset link has been dispatched.",
        )


class ResetPasswordAPIView(APIView):
    """
    Endpoint: POST /api/auth/reset-password/
    Validates uid + token and updates the user's password.
    """

    permission_classes = [AllowAny]

    @auto_schema(
        summary="Confirm password reset with uid and token",
        request=ResetPasswordSerializer,
    )
    def post(self, request):
        serializer = ResetPasswordSerializer(data=request.data)
        if not serializer.is_valid():
            return error_response(errors=serializer.errors, message="Validation Failed")

        data = serializer.validated_data

        try:
            user_id = force_str(urlsafe_base64_decode(data["uid"]))
            user = User.objects.get(pk=user_id, is_active=True)
        except (TypeError, ValueError, OverflowError, User.DoesNotExist):
            return error_response(
                errors="The reset link contains invalid or corrupted parameters.",
                message="Invalid Link Parameters",
                status_code=status.HTTP_400_BAD_REQUEST,
            )

        if not default_token_generator.check_token(user, data["token"]):
            return error_response(
                errors="This link is invalid or has expired. Please request a new link.",
                message="Token Validation Error",
                status_code=status.HTTP_400_BAD_REQUEST,
            )

        user.set_password(data["new_password"])
        user.save(update_fields=["password"])

        return success_response(
            data=None,
            message="Your account password has been changed successfully. You may now log in.",
        )


# student bulk upload
class BulkStudentImportView(APIView):
    MODULE_NAME = "College Partnerships"
    permission_classes = [IsAuthenticated]
    parser_classes = [MultiPartParser, FormParser]

    @staticmethod
    def _is_admin_user(user) -> bool:
        if not user or not user.is_authenticated:
            return False
        return (
            user.is_superuser
            or user.roles.filter(
                code__in=["ADMIN", "SUPERUSER"],
                is_active=True,
            ).exists()
        )

    def get_permissions(self):
        flag = "is_download" if self.request.method == "GET" else "is_upload"
        return [
            IsAuthenticated(),
            HasModulePermission.for_module(self.MODULE_NAME, flag)(),
        ]

    @auto_schema(
        summary="Download sample Excel template for bulk student registration",
    )
    def get(self, request):
        buffer = generate_student_import_template()
        response = HttpResponse(
            buffer.getvalue(),
            content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )
        response["Content-Disposition"] = (
            'attachment; filename="SKM_Student_Bulk_Import_Template.xlsx"'
        )
        return response

    @auto_schema(
        summary="Bulk register STUDENT users & StudentProfiles from an Excel (.xlsx) file",
        params={
            "college_name": "Optional fallback college name (ignored for FACULTY SPOCs, who are locked to their linked college)",
        },
        files=["file*"],
    )
    def post(self, request):
        forced_college_name = ""
        if not self._is_admin_user(request.user):
            linked_college = College.objects.filter(
                faculty_user=request.user,
                is_active=True,
            ).first()
            if not linked_college:
                return error_response(
                    message="Your account is not linked to any active partner college. Contact SKM Admin.",
                    status_code=status.HTTP_403_FORBIDDEN,
                )
            forced_college_name = linked_college.name

        excel_file = request.FILES.get("file")
        if not excel_file:
            return error_response(
                message="Please upload an Excel (.xlsx) file under the 'file' key."
            )

        if not excel_file.name.lower().endswith(".xlsx"):
            return error_response(
                message="Invalid file format. Only .xlsx files are supported."
            )

        default_college_name = (
            request.data.get("college_name")
            or request.query_params.get("college_name")
            or ""
        ).strip()

        try:
            summary = import_students_from_excel(
                excel_file,
                default_college_name=default_college_name,
                forced_college_name=forced_college_name,
            )
            return success_response(
                data=summary,
                message=(
                    f"Bulk student import finished: {summary['created']} created, "
                    f"{summary['updated']} updated, {summary['failed']} failed."
                ),
                status_code=status.HTTP_200_OK,
            )
        except ValueError as e:
            return error_response(message=str(e))
class CustomersView(APIView):
    """
    GET /api/auth/customers/         -> Paginated list of customers with order stats (?search=, ?min_orders=, ?is_dealer=)
    GET /api/auth/customers/?id=1    -> Single customer details + order stats
    PUT /api/auth/customers/?id=1    -> Promote frequent customer to DEALER (and optionally update company_name/gstin)
    """

    permission_classes = [IsAuthenticated, IsAdminUser]
    pagination_class = StandardPagination

    def _get_annotated_queryset(self):
        valid_order_filter = ~Q(
            orders__status__in=[Order.Status.CANCELLED, Order.Status.REFUNDED]
        )
        return (
            User.objects.filter(roles__code="CUSTOMER", is_active=True)
            .prefetch_related("roles", "addresses")
            .annotate(
                total_orders=Count("orders", filter=valid_order_filter, distinct=True),
                total_spent=Coalesce(
                    Sum("orders__total_amount", filter=valid_order_filter),
                    Value(Decimal("0.00")),
                    output_field=DecimalField(max_digits=12, decimal_places=2),
                ),
            )
            .distinct()
            .order_by("-total_orders", "-total_spent", "-date_joined")
        )

    @auto_schema(
        summary="List customers with purchase metrics or get single customer by ID",
        params={
            "id": int,
            "search": str,
            "min_orders": int,
            "is_dealer": bool,
            "page": int,
        },
        response=CustomerManagementSerializer,
        many=True,
    )
    def get(self, request):
        queryset = self._get_annotated_queryset()

        user_id = request.query_params.get("id")
        if user_id:
            customer = queryset.filter(id=user_id).first()
            if not customer:
                return error_response(
                    message="Customer not found.",
                    status_code=status.HTTP_404_NOT_FOUND,
                )
            return success_response(
                data=CustomerManagementSerializer(customer).data,
                message="Customer retrieved successfully.",
            )

        search = request.query_params.get("search", "").strip()
        if search:
            queryset = queryset.filter(
                Q(full_name__icontains=search)
                | Q(email__icontains=search)
                | Q(phone__icontains=search)
            )

        min_orders = request.query_params.get("min_orders")
        if min_orders and min_orders.isdigit():
            queryset = queryset.filter(total_orders__gte=int(min_orders))

        is_dealer = request.query_params.get("is_dealer")
        if is_dealer is not None and is_dealer != "":
            if is_dealer.lower() == "true":
                queryset = queryset.filter(roles__code="DEALER")
            elif is_dealer.lower() == "false":
                queryset = queryset.exclude(roles__code="DEALER")

        paginator = self.pagination_class()
        page = paginator.paginate_queryset(queryset, request, view=self)
        serializer = CustomerManagementSerializer(page, many=True)
        return paginator.get_paginated_response(
            serializer.data,
            message="Customers retrieved successfully.",
        )

    @auto_schema(
        summary="Convert a frequent customer to DEALER role only",
        params={"id*": int},
        response=DealerManagementSerializer,
    )
    def put(self, request):
        user_id = request.query_params.get("id") or request.data.get("id")
        if not user_id:
            return error_response(
                errors={"id": "Query parameter ?id= is required."},
                message="Customer ID is required.",
                status_code=status.HTTP_400_BAD_REQUEST,
            )

        customer = (
            User.objects.prefetch_related("roles", "addresses")
            .filter(id=user_id, roles__code="CUSTOMER")
            .first()
        )
        if not customer:
            return error_response(
                message="Customer not found.",
                status_code=status.HTTP_404_NOT_FOUND,
            )

        dealer_role = Role.objects.filter(code="DEALER", is_active=True).first()
        if not dealer_role:
            return error_response(
                message="DEALER role is not configured or inactive.",
                status_code=status.HTTP_400_BAD_REQUEST,
            )

        company_name = str(request.data.get("company_name", "")).strip()
        gstin = str(request.data.get("gstin", "")).strip().upper()
        if gstin and len(gstin) != 15:
            return error_response(
                errors={"gstin": "GSTIN must be exactly 15 characters."},
                message="Validation failed.",
            )

        with transaction.atomic():
            # Replace CUSTOMER role with DEALER role only
            customer.roles.set([dealer_role])
            customer.is_approved = True
            customer.save(update_fields=["is_approved"])

            if company_name or gstin:
                default_addr = customer.addresses.first()
                if default_addr:
                    if company_name:
                        default_addr.company_name = company_name
                    if gstin:
                        default_addr.gstin = gstin
                    default_addr.address_type = UserAddress.AddressType.OFFICE
                    default_addr.save()

            transaction.on_commit(
                lambda: send_account_approval_email(
                    recipient=customer.email,
                    full_name=customer.full_name,
                    is_approved=True,
                    role_name="Dealer",
                )
            )

        # Fetch updated dealer with order annotations (since they are no longer in CUSTOMER queryset)
        valid_order_filter = ~Q(
            orders__status__in=[Order.Status.CANCELLED, Order.Status.REFUNDED]
        )
        updated_dealer = (
            User.objects.filter(id=customer.id)
            .prefetch_related("roles", "addresses")
            .annotate(
                total_orders=Count("orders", filter=valid_order_filter, distinct=True),
                total_spent=Coalesce(
                    Sum("orders__total_amount", filter=valid_order_filter),
                    Value(Decimal("0.00")),
                    output_field=DecimalField(max_digits=12, decimal_places=2),
                ),
            )
            .first()
        )

        return success_response(
            data=DealerManagementSerializer(updated_dealer).data,
            message="Customer converted to Dealer successfully.",
            status_code=status.HTTP_200_OK,
        )
class DealersView(APIView):
    """
    GET /api/auth/dealers/         -> Paginated list of DEALER accounts (?search=, ?is_approved=, ?is_active=)
    GET /api/auth/dealers/?id=1    -> Single dealer profile + order metrics
    PUT /api/auth/dealers/?id=1    -> Approve/revoke dealer, toggle active status, or update company_name/gstin
    """

    permission_classes = [IsAuthenticated, IsAdminUser]
    pagination_class = StandardPagination

    def _get_annotated_queryset(self):
        valid_order_filter = ~Q(
            orders__status__in=[Order.Status.CANCELLED, Order.Status.REFUNDED]
        )
        return (
            User.objects.filter(roles__code="DEALER")
            .prefetch_related("roles", "addresses")
            .annotate(
                total_orders=Count("orders", filter=valid_order_filter, distinct=True),
                total_spent=Coalesce(
                    Sum("orders__total_amount", filter=valid_order_filter),
                    Value(Decimal("0.00")),
                    output_field=DecimalField(max_digits=12, decimal_places=2),
                ),
            )
            .distinct()
            .order_by("is_approved", "-total_orders", "-date_joined")
        )

    @auto_schema(
        summary="List dealers or retrieve a single dealer by ID",
        params={
            "id": int,
            "search": str,
            "is_approved": bool,
            "is_active": bool,
            "page": int,
        },
        response=DealerManagementSerializer,
        many=True,
    )
    def get(self, request):
        queryset = self._get_annotated_queryset()

        dealer_id = request.query_params.get("id")
        if dealer_id:
            dealer = queryset.filter(id=dealer_id).first()
            if not dealer:
                return error_response(
                    message="Dealer not found.",
                    status_code=status.HTTP_404_NOT_FOUND,
                )
            return success_response(
                data=DealerManagementSerializer(dealer).data,
                message="Dealer retrieved successfully.",
            )

        search = request.query_params.get("search", "").strip()
        if search:
            queryset = queryset.filter(
                Q(full_name__icontains=search)
                | Q(email__icontains=search)
                | Q(phone__icontains=search)
                | Q(addresses__company_name__icontains=search)
                | Q(addresses__gstin__icontains=search)
            ).distinct()

        is_approved = request.query_params.get("is_approved")
        if is_approved is not None and is_approved != "":
            queryset = queryset.filter(is_approved=is_approved.lower() == "true")

        is_active = request.query_params.get("is_active")
        if is_active is not None and is_active != "":
            queryset = queryset.filter(is_active=is_active.lower() == "true")

        paginator = self.pagination_class()
        page = paginator.paginate_queryset(queryset, request, view=self)
        serializer = DealerManagementSerializer(page, many=True)
        return paginator.get_paginated_response(
            serializer.data,
            message="Dealers retrieved successfully.",
        )

    @auto_schema(
        summary="Approve, revoke, or update a dealer account",
        params={"id*": int},
        response=DealerManagementSerializer,
    )
    def put(self, request):
        dealer_id = request.query_params.get("id") or request.data.get("id")
        if not dealer_id:
            return error_response(
                errors={"id": "Query parameter ?id= is required."},
                message="Dealer ID is required.",
                status_code=status.HTTP_400_BAD_REQUEST,
            )

        dealer = (
            User.objects.prefetch_related("roles", "addresses")
            .filter(id=dealer_id, roles__code="DEALER")
            .first()
        )
        if not dealer:
            return error_response(
                message="Dealer not found.",
                status_code=status.HTTP_404_NOT_FOUND,
            )

        revoke_dealer = request.data.get("revoke_dealer_role") is True
        customer_role = None
        if revoke_dealer:
            customer_role = Role.objects.filter(code="CUSTOMER", is_active=True).first()
            if not customer_role:
                return error_response(
                    message="CUSTOMER role is not configured or inactive.",
                    status_code=status.HTTP_400_BAD_REQUEST,
                )

        old_approved = dealer.is_approved
        old_active = dealer.is_active

        gstin = request.data.get("gstin")
        if gstin is not None:
            gstin = str(gstin).strip().upper()
            if gstin and len(gstin) != 15:
                return error_response(
                    errors={"gstin": "GSTIN must be exactly 15 characters."},
                    message="Validation failed.",
                )

        with transaction.atomic():
            update_fields = []

            if "is_approved" in request.data:
                dealer.is_approved = bool(request.data["is_approved"])
                update_fields.append("is_approved")

            if "is_active" in request.data:
                dealer.is_active = bool(request.data["is_active"])
                update_fields.append("is_active")

            if update_fields:
                dealer.save(update_fields=update_fields)

            # Downgrade DEALER back to CUSTOMER role only
            if revoke_dealer and customer_role:
                dealer.roles.set([customer_role])

            # Update company_name / gstin on default address if provided
            company_name = request.data.get("company_name")
            if company_name is not None or gstin is not None:
                default_addr = dealer.addresses.first()
                if default_addr:
                    if company_name is not None:
                        default_addr.company_name = str(company_name).strip()
                    if gstin is not None:
                        default_addr.gstin = gstin
                    default_addr.save()

            if dealer.is_approved != old_approved:
                transaction.on_commit(
                    lambda: send_account_approval_email(
                        recipient=dealer.email,
                        full_name=dealer.full_name,
                        is_approved=dealer.is_approved,
                        role_name="Dealer",
                    )
                )

            if dealer.is_active != old_active:
                transaction.on_commit(
                    lambda: send_account_activation_email(
                        recipient=dealer.email,
                        full_name=dealer.full_name,
                        is_active=dealer.is_active,
                    )
                )

        if revoke_dealer:
            return success_response(
                data=UserSerializer(dealer).data,
                message="Dealer downgraded to Customer role successfully.",
            )

        updated_dealer = self._get_annotated_queryset().get(id=dealer.id)
        return success_response(
            data=DealerManagementSerializer(updated_dealer).data,
            message="Dealer updated successfully.",
            status_code=status.HTTP_200_OK,
        )