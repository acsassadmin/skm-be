import os

from core.schema import auto_schema
from django.db.models import Q
from django.shortcuts import render
from rest_framework import status
from rest_framework.exceptions import ValidationError
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.views import APIView
from apps.projectsandinternship.services.intern_report_service import (
    build_internship_logbook_pdf,
)
from django.http import HttpResponse
from apps.projectsandinternship.services.certificates_service import (
    build_internship_certificate_pdf,
)
from utils.filters import apply_search_and_filters
from utils.pagination import StandardPagination
from utils.responses import error_response, success_response

from .models import *
from .serializers import *


def is_admin_user(user) -> bool:
    return bool(
        user and user.is_authenticated and (user.is_superuser or user.has_role("ADMIN"))
    )


def is_mentor_user(user):
    """Checks whether the logged-in user is linked to a Mentor profile or has MENTOR role."""
    if not user or not user.is_authenticated:
        return False
    return (
        hasattr(user, "mentor_profile")
        or Mentor.objects.filter(email__iexact=user.email, is_active=True).exists()
        or (hasattr(user, "has_role") and user.has_role("MENTOR"))
    )


def can_mark_attendance(user, registration):
    """Admin can mark any intern; Mentor can mark interns assigned to them."""
    if is_admin_user(user):
        return True
    if not registration.assigned_mentor:
        return False
    # Matches either a OneToOne user link on Mentor or matching email
    if getattr(registration.assigned_mentor, "user_id", None) == user.id:
        return True
    return (
        registration.assigned_mentor.email
        and registration.assigned_mentor.email.lower() == user.email.lower()
    )


class InternshipProgramView(APIView):
    """
    GET    /api/internships/programs/         -> List active programs (or ?id= for single)
    POST   /api/internships/programs/         -> Create program (Admin)
    PUT    /api/internships/programs/?id=1    -> Update program (Admin)
    DELETE /api/internships/programs/?id=1    -> Delete program (Admin)
    """

    parser_classes = [JSONParser, MultiPartParser, FormParser]

    def get_authenticators(self):
        if getattr(self.request, "method", None) == "GET":
            return []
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
        if not (
            request.user.is_authenticated
            and (request.user.is_superuser or request.user.has_role("ADMIN"))
        ):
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
    GET    /api/academics/intern-reg/       -> List registrations (scoped by role) or ?id=
    POST   /api/academics/intern-reg/       -> Apply for an internship (Student / Graduate)
    PUT    /api/academics/intern-reg/?id=1  -> Update application (Student if PENDING) or Admin/Mentor review
    DELETE /api/academics/intern-reg/?id=1  -> Cancel/Withdraw application (if PENDING)
    """

    parser_classes = [MultiPartParser, FormParser, JSONParser]
    
    def get_permissions(self):
        if self.request.method == "GET":
            return [AllowAny()]
        return [IsAuthenticated()]

    def get_authenticators(self):
        if self.request.method == "GET":
            return []
        return super().get_authenticators()


    def _get_scoped_queryset(self, user):
        base_qs = InternshipRegistration.objects.select_related(
            "user",
            "user__student_profile",
            "assigned_mentor",
            "program",
        )
        if not user or not user.is_authenticated:
            return base_qs

        if user.is_superuser or user.has_role("ADMIN"):
            return base_qs

        # Scope to assigned Mentor (supports OneToOne mentor_profile or matching email)
        if is_mentor_user(user):
            mentor_filter = Q(assigned_mentor__email__iexact=user.email)
            if hasattr(user, "mentor_profile"):
                mentor_filter |= Q(assigned_mentor=user.mentor_profile)
            return base_qs.filter(mentor_filter)

        return base_qs.filter(user=user)

    @auto_schema(
        summary="Get internship registrations (role-scoped) or a single registration by ID",
         params={
            "id": int,
            "status": str,
            "applicant_type": str,
            "mode": str,
            "program": int,
            "search": str,
        },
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
            serializer = InternshipRegistrationSerializer(
                obj, context={"request": request}
            )
            return success_response(
                data=serializer.data,
                message="Internship registration retrieved successfully.",
            )
        
        status_param = request.query_params.get("status", "").strip()
        if status_param:
            statuses = [s.strip().upper() for s in status_param.split(",") if s.strip()]
            qs = qs.filter(status__in=statuses)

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
        serializer = InternshipRegistrationSerializer(
            page, many=True, context={"request": request}
        )
        return paginator.get_paginated_response(
            serializer.data,
            message="Internship registrations retrieved successfully.",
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
            data=InternshipRegistrationSerializer(
                registration, context={"request": request}
            ).data,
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
            or is_mentor_user(request.user)
        )

        if is_staff_reviewer:
            serializer = InternshipAdminActionSerializer(
                obj, data=request.data, partial=True, context={"request": request}
            )
        else:
            if obj.status != InternshipRegistration.ApplicationStatus.PENDING:
                return error_response(
                    errors={
                        "detail": "Only pending applications can be edited by the applicant."
                    },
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
            data=InternshipRegistrationSerializer(
                updated_obj, context={"request": request}
            ).data,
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


class InternshipAttendanceView(APIView):
    """View and mark daily internship attendance (GET for student/mentor/admin, PUT for mentor/admin)."""

    parser_classes = [JSONParser, FormParser, MultiPartParser]
    permission_classes = [IsAuthenticated]

    @auto_schema(
        summary="Get internship attendance sheet & summary",
        params={"registration": int, "user": int, "date": str, "status": str},
        response=InternshipAttendanceSerializer,
        many=True,
    )
    def get(self, request):
        queryset = InternshipAttendance.objects.select_related(
            "registration__program",
            "registration__assigned_mentor",
            "user",
            "marked_by",
        ).all()

        # Role-based scoping
        if is_admin_user(request.user):
            pass
        elif is_mentor_user(request.user):
            queryset = queryset.filter(
                Q(registration__assigned_mentor__email__iexact=request.user.email)
                | Q(user=request.user)
            )
        else:
            queryset = queryset.filter(user=request.user)

        registration_id = request.query_params.get("registration")
        if registration_id:
            queryset = queryset.filter(registration_id=registration_id)

        user_id = request.query_params.get("user")
        if user_id and is_admin_user(request.user):
            queryset = queryset.filter(user_id=user_id)

        date_str = request.query_params.get("date")
        if date_str:
            queryset = queryset.filter(date=date_str)

        att_status = request.query_params.get("status")
        if att_status:
            queryset = queryset.filter(status=att_status.upper())

        # Summary counts when filtered for a specific registration
        summary = None
        if registration_id:
            total = queryset.count()
            present = queryset.filter(
                status__in=[
                    InternshipAttendance.AttendanceStatus.PRESENT,
                    InternshipAttendance.AttendanceStatus.LATE,
                ]
            ).count()
            half_day = queryset.filter(
                status=InternshipAttendance.AttendanceStatus.HALF_DAY
            ).count()
            absent = queryset.filter(
                status=InternshipAttendance.AttendanceStatus.ABSENT
            ).count()
            pending = queryset.filter(
                status=InternshipAttendance.AttendanceStatus.PENDING
            ).count()
            effective_present = present + (0.5 * half_day)
            marked_days = total - pending
            percentage = (
                round((effective_present / marked_days) * 100, 2)
                if marked_days > 0
                else 0.0
            )
            summary = {
                "total_days": total,
                "marked_days": marked_days,
                "pending_days": pending,
                "present": present,
                "half_day": half_day,
                "absent": absent,
                "attendance_percentage": percentage,
            }

        serializer = InternshipAttendanceSerializer(queryset, many=True)
        return success_response(
            data={"summary": summary, "records": serializer.data}
            if summary
            else serializer.data,
            message="Internship attendance retrieved successfully.",
        )

    @auto_schema(
        summary="Mark single or bulk internship attendance (Mentor or Admin)",
        request=MarkAttendanceSerializer(many=True),
        response=InternshipAttendanceSerializer(many=True),
    )
    def put(self, request):
        is_many = isinstance(request.data, list)
        serializer = MarkAttendanceSerializer(data=request.data, many=is_many)
        try:
            serializer.is_valid(raise_exception=True)
        except ValidationError as e:
            return error_response(
                errors=e.detail,
                message="Invalid attendance data.",
            )

        items = serializer.validated_data if is_many else [serializer.validated_data]
        att_ids = [item["attendance_id"] for item in items]

        records_map = {
            rec.id: rec
            for rec in InternshipAttendance.objects.select_related(
                "registration__assigned_mentor"
            ).filter(id__in=att_ids)
        }

        if len(records_map) != len(set(att_ids)):
            return error_response(
                message="One or more attendance IDs were not found.",
                status_code=status.HTTP_404_NOT_FOUND,
            )

        now = timezone.now()
        updated_records = []
        affected_registration_ids = set()

        for item in items:
            record = records_map[item["attendance_id"]]
            if not can_mark_attendance(request.user, record.registration):
                return error_response(
                    message=f"You do not have permission to mark attendance for {record.registration.application_number}.",
                    status_code=status.HTTP_403_FORBIDDEN,
                )

            record.status = item["status"]
            record.remarks = item.get("remarks", record.remarks)
            record.marked_by = request.user
            record.marked_at = now
            updated_records.append(record)
            affected_registration_ids.add(record.registration_id)

        InternshipAttendance.objects.bulk_update(
            updated_records,
            ["status", "remarks", "marked_by", "marked_at", "updated_at"],
        )

        # Check each affected registration: if 0 PENDING attendance records remain, mark registration COMPLETED
        for reg_id in affected_registration_ids:
            has_pending = InternshipAttendance.objects.filter(
                registration_id=reg_id,
                status=InternshipAttendance.AttendanceStatus.PENDING,
            ).exists()

            if not has_pending:
                InternshipRegistration.objects.filter(
                    id=reg_id,
                    status__in=[
                        InternshipRegistration.ApplicationStatus.APPROVED,
                        InternshipRegistration.ApplicationStatus.ONGOING,
                    ],
                ).update(
                    status=InternshipRegistration.ApplicationStatus.COMPLETED,
                    updated_at=now,
                )

        return success_response(
            data=InternshipAttendanceSerializer(updated_records, many=is_many).data
            if is_many
            else InternshipAttendanceSerializer(updated_records[0]).data,
            message="Attendance marked successfully.",
        )


class InternshipCertificateView(APIView):
    """Issue and retrieve internship certificates (POST for Admin, GET for Student/Admin)."""

    permission_classes = [IsAuthenticated]
    parser_classes = [JSONParser, FormParser, MultiPartParser]

    @auto_schema(
        summary="Get internship certificates (filtered by ?registration=, ?student=, ?user=, or ?certificate_number=)",
        params={
            "registration": int,
            "student": int,
            "user": int,
            "certificate_number": str,
        },
        response=InternshipCertificateSerializer,
        many=True,
    )
    def get(self, request):
        qs = InternshipCertificate.objects.select_related(
            "user",
            "student",
            "registration__user",
            "registration__program",
            "registration__assigned_mentor",
        ).all()

        # Non-admin users can only view their own non-revoked certificates
        if not is_admin_user(request.user):
            qs = qs.filter(user=request.user, is_revoked=False)
        else:
            # Admin-only filters by student profile ID or user ID
            student_id = request.query_params.get("student")
            if student_id:
                qs = qs.filter(student_id=student_id)

            user_id = request.query_params.get("user")
            if user_id:
                qs = qs.filter(user_id=user_id)

        cert_number = request.query_params.get("certificate_number")
        if cert_number:
            cert = qs.filter(certificate_number__iexact=cert_number.strip()).first()
            if not cert:
                return error_response(
                    message="Certificate not found.",
                    status_code=status.HTTP_404_NOT_FOUND,
                )
            return success_response(
                data=InternshipCertificateSerializer(
                    cert, context={"request": request}
                ).data,
                message="Certificate retrieved successfully.",
            )

        reg_id = request.query_params.get("registration")
        if reg_id:
            cert = qs.filter(registration_id=reg_id).first()
            if not cert:
                return error_response(
                    message="Certificate not found.",
                    status_code=status.HTTP_404_NOT_FOUND,
                )
            return success_response(
                data=InternshipCertificateSerializer(
                    cert, context={"request": request}
                ).data,
                message="Certificate retrieved successfully.",
            )

        serializer = InternshipCertificateSerializer(
            qs, many=True, context={"request": request}
        )
        return success_response(
            data=serializer.data,
            message="Certificates retrieved successfully.",
        )

    @auto_schema(
        summary="Issue or regenerate an internship certificate with QR, student photo & activity video (Admin)",
        request=InternshipCertificateSerializer,
        response=InternshipCertificateSerializer,
    )
    def post(self, request):
        if not is_admin_user(request.user):
            return error_response(
                message="Admin privileges required.",
                status_code=status.HTTP_403_FORBIDDEN,
            )

        reg_id = request.data.get("registration")
        if not reg_id:
            return error_response(
                errors={"registration": "Registration ID is required."},
                message="Validation failed.",
                status_code=status.HTTP_400_BAD_REQUEST,
            )

        registration = (
            InternshipRegistration.objects.select_related(
                "user", "user__student_profile", "program", "assigned_mentor"
            )
            .filter(id=reg_id)
            .first()
        )

        if not registration:
            return error_response(
                message="Internship registration not found.",
                status_code=status.HTTP_404_NOT_FOUND,
            )

        if registration.status != InternshipRegistration.ApplicationStatus.COMPLETED:
            return error_response(
                errors={
                    "status": "Internship must be marked COMPLETED before issuing a certificate."
                },
                message="Certificate cannot be generated.",
                status_code=status.HTTP_400_BAD_REQUEST,
            )

        # Require student photo on User before issuing certificate
        user = registration.user
        has_valid_photo = bool(
            user.photo
            and hasattr(user.photo, "path")
            and os.path.exists(user.photo.path)
        )
        if not has_valid_photo:
            return error_response(
                errors={
                    "student_photo": f"Student '{user.full_name}' must upload a profile photo before a certificate can be generated."
                },
                message="Student photo is required to generate certificate.",
                status_code=status.HTTP_400_BAD_REQUEST,
            )

        # <-- Added: Validate video file / URL and remarks BEFORE creating/updating the record
        existing_cert = InternshipCertificate.objects.filter(
            registration=registration
        ).first()

        serializer = InternshipCertificateSerializer(
            instance=existing_cert,
            data=request.data,
            partial=True,
            context={"request": request},
        )
        if not serializer.is_valid():
            return error_response(
                errors=serializer.errors,
                message="Validation failed.",
                status_code=status.HTTP_400_BAD_REQUEST,
            )

        student_profile = getattr(user, "student_profile", None)
        created = existing_cert is None

        if created:
            cert = serializer.save(
                registration=registration,
                user=user,
                student=student_profile,
                issued_by=request.user,
            )
        else:
            cert = serializer.save(
                user=user,
                student=student_profile,
            )

        base_url = request.build_absolute_uri("/").rstrip("/")
        build_internship_certificate_pdf(cert, base_url=base_url)

        return success_response(
            data=InternshipCertificateSerializer(
                cert, context={"request": request}
            ).data,
            message="Internship certificate generated successfully.",
            status_code=status.HTTP_201_CREATED if created else status.HTTP_200_OK,
        )


class VerifyInternshipCertificateView(APIView):
    """Public QR verification endpoint (renders HTML card on mobile/browser, or JSON for API clients)."""

    authentication_classes = []
    permission_classes = [AllowAny]

    def get_authenticators(self):
        return []

    def get_permissions(self):
        return [AllowAny()]

    def _wants_json(self, request):
        accept = request.headers.get("Accept", "")
        return request.query_params.get("format") == "json" or (
            "application/json" in accept and "text/html" not in accept
        )

    def get(self, request, token):
        cert = (
            InternshipCertificate.objects.select_related(
                "user",
                "student",
                "registration__user",
                "registration__user__student_profile",
                "registration__program",
                "registration__assigned_mentor",
            )
            .filter(verification_token=token)
            .first()
        )

        # Case 1: Invalid / Unknown Token
        if not cert:
            if self._wants_json(request):
                return error_response(
                    message="Invalid certificate QR code.",
                    status_code=status.HTTP_404_NOT_FOUND,
                )
            return render(
                request,
                "academics/verify_certificate.html",
                {"status": "invalid"},
                status=404,
            )

        # Case 2: Revoked Certificate
        if cert.is_revoked:
            if self._wants_json(request):
                return error_response(
                    message="This certificate has been revoked.",
                    status_code=status.HTTP_400_BAD_REQUEST,
                )
            return render(
                request,
                "academics/verify_certificate.html",
                {
                    "status": "revoked",
                    "certificate_number": cert.certificate_number,
                    "student_name": cert.user.full_name,
                },
                status=400,
            )

        # Case 3: Valid Certificate
        data = InternshipCertificateSerializer(cert, context={"request": request}).data
        data["is_valid"] = True

        # <-- Added: Resolve single video link (uploaded file takes priority over external URL)
        data["resolved_activity_video"] = (
            data.get("activity_video_file") or data.get("activity_video_url") or None
        )

        if self._wants_json(request):
            return success_response(
                data=data,
                message="Certificate verified successfully.",
            )

        return render(
            request,
            "verify_certificate.html",
            {"status": "valid", "data": data},
            status=200,
        )
class InternshipDailyReportView(APIView):
    """
    GET    /api/academics/internship-reports/       -> List daily logs (role-scoped, filter by ?registration=, ?date=, ?review_status=)
    POST   /api/academics/internship-reports/       -> Intern submits daily log (check-in, check-out, target, work summary)
    PUT    /api/academics/internship-reports/?id=1  -> Intern edits unapproved log OR Supervisor/Admin adds remarks & approves
    DELETE /api/academics/internship-reports/?id=1  -> Delete draft/unapproved log
    """

    permission_classes = [IsAuthenticated]
    parser_classes = [JSONParser, FormParser, MultiPartParser]

    def _get_scoped_queryset(self, user):
        qs = InternshipDailyReport.objects.select_related(
            "registration__program",
            "registration__assigned_mentor",
            "user",
            "attendance",
            "reviewed_by",
        ).all()

        if is_admin_user(user):
            return qs
        if is_mentor_user(user):
            mentor_filter = Q(registration__assigned_mentor__email__iexact=user.email) | Q(
                user=user
            )
            if hasattr(user, "mentor_profile"):
                mentor_filter |= Q(registration__assigned_mentor=user.mentor_profile)
            return qs.filter(mentor_filter)
        return qs.filter(user=user)

    @auto_schema(
        summary="Get internship daily reports (check-in/out, target, supervisor remarks)",
        params={
            "id": int,
            "registration": int,
            "report_date": str,
            "review_status": str,
            "search": str,
            "page": int,
        },
        response=InternshipDailyReportSerializer,
        many=True,
    )
    def get(self, request):
        qs = self._get_scoped_queryset(request.user)

        report_id = request.query_params.get("id")
        if report_id:
            obj = qs.filter(id=report_id).first()
            if not obj:
                return error_response(
                    message="Internship daily report not found.",
                    status_code=status.HTTP_404_NOT_FOUND,
                )
            return success_response(
                data=InternshipDailyReportSerializer(
                    obj, context={"request": request}
                ).data,
                message="Internship daily report retrieved successfully.",
            )

        qs = apply_search_and_filters(
            qs,
            request,
            search_fields=[
                "registration__application_number",
                "user__full_name",
                "daily_target",
                "work_summary",
                "supervisor_remarks",
            ],
            filter_fields={
                "registration": "registration_id",
                "report_date": "report_date",
                "review_status": "review_status",
            },
        )

        paginator = StandardPagination()
        page = paginator.paginate_queryset(qs, request)
        serializer = InternshipDailyReportSerializer(
            page, many=True, context={"request": request}
        )
        return paginator.get_paginated_response(
            serializer.data,
            message="Internship daily reports retrieved successfully.",
        )

    @auto_schema(
        summary="Submit a daily internship log entry",
        request=InternshipDailyReportSerializer,
        response=InternshipDailyReportSerializer,
    )
    def post(self, request):
        serializer = InternshipDailyReportSerializer(
            data=request.data, context={"request": request}
        )
        try:
            serializer.is_valid(raise_exception=True)
        except ValidationError as e:
            return error_response(
                errors=e.detail,
                message="Daily report validation failed.",
            )

        reg = serializer.validated_data["registration"]
        report = serializer.save(user=reg.user)
        return success_response(
            data=InternshipDailyReportSerializer(
                report, context={"request": request}
            ).data,
            message="Daily internship report submitted successfully.",
            status_code=status.HTTP_201_CREATED,
        )

    @auto_schema(
        summary="Update daily report (Intern) or add supervisor remarks & approval (Mentor/Admin)",
        params={"id*": int},
        request=InternshipDailyReportSerializer,
        response=InternshipDailyReportSerializer,
    )
    def put(self, request):
        report_id = request.query_params.get("id")
        if not report_id:
            return error_response(
                errors={"id": "Query parameter ?id= is required."},
                message="Report ID is required.",
            )

        qs = self._get_scoped_queryset(request.user)
        report = qs.filter(id=report_id).first()
        if not report:
            return error_response(
                message="Internship daily report not found.",
                status_code=status.HTTP_404_NOT_FOUND,
            )

        # Supervisor / Mentor / Admin review path
        if can_mark_attendance(request.user, report.registration) and (
            request.user.id != report.user_id or is_admin_user(request.user)
        ):
            serializer = SupervisorDailyReportReviewSerializer(
                report, data=request.data, partial=True, context={"request": request}
            )
            try:
                serializer.is_valid(raise_exception=True)
            except ValidationError as e:
                return error_response(errors=e.detail, message="Review update failed.")

            updated = serializer.save(
                reviewed_by=request.user,
                reviewed_at=timezone.now(),
            )
        else:
            # Intern edit path (locked once approved by supervisor)
            if report.review_status == InternshipDailyReport.ReviewStatus.APPROVED:
                return error_response(
                    message="This daily report has already been approved by your supervisor and cannot be edited.",
                    status_code=status.HTTP_400_BAD_REQUEST,
                )
            serializer = InternshipDailyReportSerializer(
                report, data=request.data, partial=True, context={"request": request}
            )
            try:
                serializer.is_valid(raise_exception=True)
            except ValidationError as e:
                return error_response(errors=e.detail, message="Update failed.")

            # Reset to SUBMITTED if student revised a report after supervisor feedback
            updated = serializer.save(
                review_status=InternshipDailyReport.ReviewStatus.SUBMITTED
            )

        return success_response(
            data=InternshipDailyReportSerializer(
                updated, context={"request": request}
            ).data,
            message="Internship daily report updated successfully.",
        )

    @auto_schema(
        summary="Delete an unapproved daily internship report",
        params={"id*": int},
    )
    def delete(self, request):
        report_id = request.query_params.get("id")
        if not report_id:
            return error_response(
                errors={"id": "Query parameter ?id= is required."},
                message="Report ID is required.",
            )

        qs = self._get_scoped_queryset(request.user)
        report = qs.filter(id=report_id).first()
        if not report:
            return error_response(
                message="Internship daily report not found.",
                status_code=status.HTTP_404_NOT_FOUND,
            )

        if (
            not is_admin_user(request.user)
            and report.review_status == InternshipDailyReport.ReviewStatus.APPROVED
        ):
            return error_response(
                message="Approved daily reports cannot be deleted.",
                status_code=status.HTTP_400_BAD_REQUEST,
            )

        report.delete()
        return success_response(message="Internship daily report deleted successfully.")
class InternshipDailyReportExportPDFView(APIView):
    """
    GET /api/academics/internship-reports/export-pdf/?registration=4
    Downloads the printable A4 Landscape Internship Daily Logbook PDF.
    """

    permission_classes = [IsAuthenticated]

    @auto_schema(
        summary="Export printable Internship Daily Logbook PDF for a registration",
        params={"registration*": int},
    )
    def get(self, request):
        reg_id = request.query_params.get("registration")
        if not reg_id:
            return error_response(
                errors={"registration": "Query parameter ?registration= is required."},
                message="Registration ID is required.",
                status_code=status.HTTP_400_BAD_REQUEST,
            )

        registration = (
            InternshipRegistration.objects.select_related(
                "user",
                "user__student_profile",
                "program",
                "assigned_mentor",
            )
            .filter(id=reg_id)
            .first()
        )
        if not registration:
            return error_response(
                message="Internship registration not found.",
                status_code=status.HTTP_404_NOT_FOUND,
            )

        is_owner = registration.user_id == request.user.id
        if not (is_owner or can_mark_attendance(request.user, registration)):
            return error_response(
                message="You do not have permission to export this logbook.",
                status_code=status.HTTP_403_FORBIDDEN,
            )

        reports = (
            InternshipDailyReport.objects.select_related("reviewed_by")
            .filter(registration=registration)
            .order_by("report_date", "day_number")
        )

        pdf_buffer = build_internship_logbook_pdf(
            registration=registration,
            reports_queryset=reports,
        )
        filename = f"Logbook_{registration.application_number}.pdf"
        response = HttpResponse(pdf_buffer.getvalue(), content_type="application/pdf")
        response["Content-Disposition"] = f'attachment; filename="{filename}"'
        return response
class InternshipTypeView(APIView):
    """
    GET    /api/academics/internship-types/         -> List active internship types (or ?id= for single)
    POST   /api/academics/internship-types/         -> Create dynamic internship type (Admin)
    PUT    /api/academics/internship-types/?id=1    -> Update internship type (Admin)
    DELETE /api/academics/internship-types/?id=1    -> Delete internship type (Admin)
    """

    parser_classes = [JSONParser, FormParser, MultiPartParser]

    def get_authenticators(self):
        if getattr(self.request, "method", None) == "GET":
            return []
        return super().get_authenticators()

    def get_permissions(self):
        if self.request.method == "GET":
            return [AllowAny()]
        return [IsAuthenticated()]

    @auto_schema(
        summary="Get all dynamic internship types or a single type by ID",
        params={"id": int, "search": str, "is_active": bool},
        response=InternshipTypeSerializer,
        many=True,
    )
    def get(self, request):
        type_id = request.query_params.get("id")
        if type_id:
            obj = InternshipType.objects.filter(id=type_id).first()
            if not obj:
                return error_response(
                    message="Internship type not found.",
                    status_code=status.HTTP_404_NOT_FOUND,
                )
            return success_response(
                data=InternshipTypeSerializer(obj).data,
                message="Internship type retrieved successfully.",
            )

        qs = InternshipType.objects.all().order_by("name")
        if not is_admin_user(request.user):
            qs = qs.filter(is_active=True)

        qs = apply_search_and_filters(
            qs,
            request,
            search_fields=["name", "code", "description"],
            filter_fields={
                "is_active": "is_active",
                "is_paid_by_student": "is_paid_by_student",
            },
        )
        return success_response(
            data=InternshipTypeSerializer(qs, many=True).data,
            message="Internship types retrieved successfully.",
        )

    @auto_schema(
        summary="Create a dynamic internship type (Admin)",
        request=InternshipTypeSerializer,
        response=InternshipTypeSerializer,
    )
    def post(self, request):
        if not is_admin_user(request.user):
            return error_response(
                message="Admin privileges required.",
                status_code=status.HTTP_403_FORBIDDEN,
            )

        serializer = InternshipTypeSerializer(data=request.data)
        try:
            serializer.is_valid(raise_exception=True)
        except ValidationError as e:
            return error_response(errors=e.detail, message="Validation failed.")

        serializer.save()
        return success_response(
            data=serializer.data,
            message="Internship type created successfully.",
            status_code=status.HTTP_201_CREATED,
        )

    @auto_schema(
        summary="Update an internship type (Admin)",
        params={"id*": int},
        request=InternshipTypeSerializer,
        response=InternshipTypeSerializer,
    )
    def put(self, request):
        if not is_admin_user(request.user):
            return error_response(
                message="Admin privileges required.",
                status_code=status.HTTP_403_FORBIDDEN,
            )

        type_id = request.query_params.get("id")
        if not type_id:
            return error_response(
                errors={"id": "Query parameter ?id= is required."},
                message="Internship type ID is required.",
            )

        obj = InternshipType.objects.filter(id=type_id).first()
        if not obj:
            return error_response(
                message="Internship type not found.",
                status_code=status.HTTP_404_NOT_FOUND,
            )

        serializer = InternshipTypeSerializer(obj, data=request.data, partial=True)
        try:
            serializer.is_valid(raise_exception=True)
        except ValidationError as e:
            return error_response(errors=e.detail, message="Validation failed.")

        serializer.save()
        return success_response(
            data=serializer.data,
            message="Internship type updated successfully.",
        )

    @auto_schema(
        summary="Delete an internship type (Admin)",
        params={"id*": int},
    )
    def delete(self, request):
        if not is_admin_user(request.user):
            return error_response(
                message="Admin privileges required.",
                status_code=status.HTTP_403_FORBIDDEN,
            )

        type_id = request.query_params.get("id")
        if not type_id:
            return error_response(
                errors={"id": "Query parameter ?id= is required."},
                message="Internship type ID is required.",
            )

        deleted, _ = InternshipType.objects.filter(id=type_id).delete()
        if not deleted:
            return error_response(
                message="Internship type not found.",
                status_code=status.HTTP_404_NOT_FOUND,
            )

        return success_response(message="Internship type deleted successfully.")