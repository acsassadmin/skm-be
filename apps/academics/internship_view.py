from core.schema import auto_schema
from rest_framework import status
from rest_framework.exceptions import ValidationError
from rest_framework.parsers import MultiPartParser, FormParser, JSONParser
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.views import APIView

from utils.filters import apply_search_and_filters

from .models import *
from .serializers import *
from utils.responses import success_response, error_response
from utils.pagination import StandardPagination

class InternshipProgramView(APIView):
    """
    GET    /api/internships/programs/         -> List active programs (or ?id= for single)
    POST   /api/internships/programs/         -> Create program (Admin)
    PUT    /api/internships/programs/?id=1    -> Update program (Admin)
    DELETE /api/internships/programs/?id=1    -> Delete program (Admin)
    """

    parser_classes = [JSONParser, MultiPartParser, FormParser]
    def get_authenticators(self):
        if getattr(self.request, "method", None) == 'GET':
            return[]
        return super().get_authenticators()
    def get_permissions(self):
        if self.request.method == "GET":
            return [AllowAny()]
        return [IsAuthenticated()]

    @auto_schema(
        summary="Get all internship programs or a single program by ID",
        params={"id": int},
        response=InternshipProgramSerializer,
        many=True,
    )
    def get(self, request):
        prog_id = request.query_params.get("id")
        if prog_id:
            obj = InternshipProgram.objects.filter(id=prog_id).first()
            if not obj:
                return error_response(
                    message="Internship program not found.",
                    status_code=status.HTTP_404_NOT_FOUND,
                )
            return success_response(
                data=InternshipProgramSerializer(obj).data,
                message="Internship program retrieved successfully.",
            )

        # qs = InternshipProgram.objects.all().order_by("-created_at")
        qs = InternshipProgram.objects.filter(is_active=True).order_by("-created_at")
        if not (request.user.is_authenticated and (request.user.is_superuser or request.user.has_role("ADMIN"))):
            qs = qs.filter(is_active=True)

        qs = apply_search_and_filters(
            qs,
            request,
            search_fields=["title", "department", "description"],
            filter_fields={"department": "department", "is_active": "is_active"},
        )

        paginator = StandardPagination()
        page = paginator.paginate_queryset(qs, request)
        serializer = InternshipProgramSerializer(page, many=True)
        return paginator.get_paginated_response(
            serializer.data, message="Internship programs retrieved successfully."
        )

    @auto_schema(
        summary="Create a new internship program",
        request=InternshipProgramSerializer,
        response=InternshipProgramSerializer,
    )
    def post(self, request):
        if not (request.user.is_superuser or request.user.has_role("ADMIN")):
            return error_response(
                message="Only administrators can create internship programs.",
                status_code=status.HTTP_403_FORBIDDEN,
            )

        serializer = InternshipProgramSerializer(data=request.data)
        try:
            serializer.is_valid(raise_exception=True)
        except ValidationError as e:
            return error_response(errors=e.detail, message="Validation failed.")

        serializer.save()
        return success_response(
            data=serializer.data,
            message="Internship program created successfully.",
            status_code=status.HTTP_201_CREATED,
        )

    @auto_schema(
        summary="Update an existing internship program",
        params={"id*": int},
        request=InternshipProgramSerializer,
        response=InternshipProgramSerializer,
    )
    def put(self, request):
        if not (request.user.is_superuser or request.user.has_role("ADMIN")):
            return error_response(
                message="Only administrators can update internship programs.",
                status_code=status.HTTP_403_FORBIDDEN,
            )

        prog_id = request.query_params.get("id")
        if not prog_id:
            return error_response(
                errors={"id": "Query parameter ?id= is required."},
                message="Program ID is required.",
            )

        obj = InternshipProgram.objects.filter(id=prog_id).first()
        if not obj:
            return error_response(
                message="Internship program not found.",
                status_code=status.HTTP_404_NOT_FOUND,
            )

        serializer = InternshipProgramSerializer(obj, data=request.data, partial=True)
        try:
            serializer.is_valid(raise_exception=True)
        except ValidationError as e:
            return error_response(errors=e.detail, message="Validation failed.")

        serializer.save()
        return success_response(
            data=serializer.data,
            message="Internship program updated successfully.",
        )

    @auto_schema(
        summary="Delete an internship program",
        params={"id*": int},
    )
    def delete(self, request):
        if not (request.user.is_superuser or request.user.has_role("ADMIN")):
            return error_response(
                message="Only administrators can delete internship programs.",
                status_code=status.HTTP_403_FORBIDDEN,
            )

        prog_id = request.query_params.get("id")
        if not prog_id:
            return error_response(
                errors={"id": "Query parameter ?id= is required."},
                message="Program ID is required.",
            )

        deleted, _ = InternshipProgram.objects.filter(id=prog_id).delete()
        if not deleted:
            return error_response(
                message="Internship program not found.",
                status_code=status.HTTP_404_NOT_FOUND,
            )

        return success_response(message="Internship program deleted successfully.")


class InternshipRegistrationView(APIView):
    """
    GET    /api/internships/registrations/         -> List registrations (scoped by role) or ?id=
    POST   /api/internships/registrations/         -> Apply for an internship (Student / Graduate)
    PUT    /api/internships/registrations/?id=1    -> Update application (Student if PENDING) or Admin/Faculty review
    DELETE /api/internships/registrations/?id=1    -> Cancel/Withdraw application (if PENDING)
    """

    permission_classes = [IsAuthenticated]
    parser_classes = [MultiPartParser, FormParser, JSONParser]

    def _get_scoped_queryset(self, user):
        base_qs = InternshipRegistration.objects.select_related(
            "user",
            "user__student_profile",
            "assigned_mentor",
            "assigned_mentor__user",
            "program",
        )
        if user.is_superuser or user.has_role("ADMIN"):
            return base_qs
        if user.has_role("FACULTY") and hasattr(user, "faculty_profile"):
            return base_qs.filter(assigned_mentor=user.faculty_profile)
        return base_qs.filter(user=user)

    @auto_schema(
        summary="Get internship registrations (role-scoped) or a single registration by ID",
        params={"id": int},
        response=InternshipRegistrationSerializer,
        many=True,
    )
    def get(self, request):
        reg_id = request.query_params.get("id")
        qs = self._get_scoped_queryset(request.user)

        if reg_id:
            obj = qs.filter(id=reg_id).first()
            if not obj:
                return error_response(
                    message="Internship registration not found.",
                    status_code=status.HTTP_404_NOT_FOUND,
                )
            serializer = InternshipRegistrationSerializer(obj, context={"request": request})
            return success_response(
                data=serializer.data,
                message="Internship registration retrieved successfully.",
            )

        qs = apply_search_and_filters(
            qs,
            request,
            search_fields=[
                "application_number",
                "user__full_name",
                "user__email",
                "user__student_profile__college_name",
                "program__title",
                "custom_domain",
            ],
            filter_fields={
                "status": "status",
                "applicant_type": "applicant_type",
                "mode": "mode",
                "program": "program_id",
            },
        )

        paginator = StandardPagination()
        page = paginator.paginate_queryset(qs, request)
        serializer = InternshipRegistrationSerializer(page, many=True, context={"request": request})
        return paginator.get_paginated_response(
            serializer.data, message="Internship registrations retrieved successfully."
        )

    @auto_schema(
        summary="Submit a new internship registration (Student or Passed-Out Graduate)",
        request=InternshipRegistrationSerializer,
        response=InternshipRegistrationSerializer,
    )
    def post(self, request):
        serializer = InternshipRegistrationSerializer(
            data=request.data, context={"request": request}
        )
        try:
            serializer.is_valid(raise_exception=True)
        except ValidationError as e:
            return error_response(
                errors=e.detail,
                message="Internship registration validation failed.",
                status_code=status.HTTP_400_BAD_REQUEST,
            )

        registration = serializer.save(user=request.user)
        return success_response(
            data=InternshipRegistrationSerializer(registration, context={"request": request}).data,
            message="Internship application submitted successfully!",
            status_code=status.HTTP_201_CREATED,
        )

    @auto_schema(
        summary="Update an internship registration or perform Admin/Mentor review",
        params={"id*": int},
        request=InternshipRegistrationSerializer,
        response=InternshipRegistrationSerializer,
    )
    def put(self, request):
        reg_id = request.query_params.get("id")
        if not reg_id:
            return error_response(
                errors={"id": "Query parameter ?id= is required."},
                message="Registration ID is required.",
            )

        qs = self._get_scoped_queryset(request.user)
        obj = qs.filter(id=reg_id).first()
        if not obj:
            return error_response(
                message="Internship registration not found.",
                status_code=status.HTTP_404_NOT_FOUND,
            )

        is_staff_reviewer = (
            request.user.is_superuser
            or request.user.has_role("ADMIN")
            or request.user.has_role("FACULTY")
        )

        if is_staff_reviewer:
            serializer = InternshipAdminActionSerializer(
                obj, data=request.data, partial=True, context={"request": request}
            )
        else:
            if obj.status != InternshipRegistration.ApplicationStatus.PENDING:
                return error_response(
                    errors={"detail": "Only pending applications can be edited by the applicant."},
                    message="Application locked for editing.",
                    status_code=status.HTTP_400_BAD_REQUEST,
                )
            serializer = InternshipRegistrationSerializer(
                obj, data=request.data, partial=True, context={"request": request}
            )

        try:
            serializer.is_valid(raise_exception=True)
        except ValidationError as e:
            return error_response(errors=e.detail, message="Validation failed.")

        updated_obj = serializer.save()
        return success_response(
            data=InternshipRegistrationSerializer(updated_obj, context={"request": request}).data,
            message="Internship registration updated successfully.",
        )

    @auto_schema(
        summary="Withdraw a pending internship registration",
        params={"id*": int},
    )
    def delete(self, request):
        reg_id = request.query_params.get("id")
        if not reg_id:
            return error_response(
                errors={"id": "Query parameter ?id= is required."},
                message="Registration ID is required.",
            )

        qs = self._get_scoped_queryset(request.user)
        obj = qs.filter(id=reg_id).first()
        if not obj:
            return error_response(
                message="Internship registration not found.",
                status_code=status.HTTP_404_NOT_FOUND,
            )

        if not (request.user.is_superuser or request.user.has_role("ADMIN")):
            if obj.status != InternshipRegistration.ApplicationStatus.PENDING:
                return error_response(
                    errors={"detail": "Only pending applications can be withdrawn."},
                    message="Cannot withdraw application.",
                    status_code=status.HTTP_400_BAD_REQUEST,
                )

        obj.delete()
        return success_response(message="Internship registration removed successfully.")