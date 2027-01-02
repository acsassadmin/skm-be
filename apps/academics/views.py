import datetime

from core.cache_constants import CacheKeys, CacheTTL
from core.cache_hooks import CacheHook
from core.schema import auto_schema
from django.db.models import Count, Q
from rest_framework import status
from rest_framework.exceptions import ValidationError
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.permissions import AllowAny, IsAdminUser, IsAuthenticated
from rest_framework.views import APIView

from utils.filters import *
from utils.pagination import StandardPagination
from utils.permissions import HasModulePermission
from utils.responses import error_response, success_response
from django.shortcuts import render
from apps.academics.services.event_certificate_service import (
    build_academic_event_certificate_pdf,
)
from .models import *
from .serializers import *

MODULE_NAME = "College Partnerships"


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


class CollegeView(APIView):
    permission_classes = [IsAuthenticated]

    def get_permissions(self):
        method_flag_map = {
            "GET": "is_view",
            "POST": "is_upload",
            "PUT": "is_update",
            "DELETE": "is_delete",
        }
        flag = method_flag_map.get(self.request.method, "is_view")
        return [IsAuthenticated(), HasModulePermission.for_module(MODULE_NAME, flag)()]

    @auto_schema(
        summary="List partner colleges (scoped to linked college for FACULTY SPOCs)",
        params={
            "id": "College ID (optional, returns single record)",
            "search": "Search by college name, code, city, or coordinator",
            "city": "Filter by city",
            "is_active": "Filter by active status (true/false)",
            "page": "Page number",
            "size": "Page size",
        },
        response=CollegeSerializer,
        many=True,
    )
    def get(self, request):
        queryset = (
            College.objects.select_related("faculty_user")
            .annotate(
                total_mous=Count("mous", distinct=True),
                active_mous=Count(
                    "mous",
                    filter=Q(mous__status=CollegeMoU.MoUStatus.ACTIVE),
                    distinct=True,
                ),
            )
            .order_by("-created_at")
        )

        # Scope FACULTY SPOCs strictly to their own college
        if not _is_admin_user(request.user):
            queryset = queryset.filter(faculty_user=request.user)

        college_id = request.query_params.get("id")
        if college_id:
            college = queryset.filter(pk=college_id).first()
            if not college:
                return error_response(
                    message="College not found or access denied.",
                    status_code=status.HTTP_404_NOT_FOUND,
                )
            return success_response(
                data=CollegeSerializer(college).data,
                message="College details fetched successfully.",
            )

        search = request.query_params.get("search", "").strip()
        if search:
            queryset = queryset.filter(
                Q(name__icontains=search)
                | Q(college_code__icontains=search)
                | Q(city__icontains=search)
                | Q(coordinator_name__icontains=search)
            )

        city = request.query_params.get("city", "").strip()
        if city:
            queryset = queryset.filter(city__iexact=city)

        is_active = request.query_params.get("is_active")
        if is_active is not None:
            queryset = queryset.filter(is_active=is_active.lower() == "true")

        paginator = StandardPagination()
        page = paginator.paginate_queryset(queryset, request)
        serializer = CollegeSerializer(page, many=True, context={"request": request})
        return paginator.get_paginated_response(
            serializer.data,
            message="Partner colleges fetched successfully.",
        )

    @auto_schema(
        summary="Register a new partner college (Admin only)",
        request=CollegeSerializer,
        response=CollegeSerializer,
    )
    def post(self, request):
        if not _is_admin_user(request.user):
            return error_response(
                message="Only SKM Admin can register partner colleges.",
                status_code=status.HTTP_403_FORBIDDEN,
            )

        try:
            serializer = CollegeSerializer(data=request.data)
            serializer.is_valid(raise_exception=True)
            college = serializer.save()
            CacheHook.bump_version(CacheKeys.COLLEGES)
            return success_response(
                data=CollegeSerializer(college).data,
                message="Partner college created successfully.",
                status_code=status.HTTP_201_CREATED,
            )
        except ValidationError as e:
            return error_response(errors=e.detail, message="Validation failed.")

    @auto_schema(
        summary="Update a partner college by ?id= (Admin only)",
        params={"id*": "College ID"},
        request=CollegeSerializer,
        response=CollegeSerializer,
    )
    def put(self, request):
        if not _is_admin_user(request.user):
            return error_response(
                message="Only SKM Admin can update partner colleges.",
                status_code=status.HTTP_403_FORBIDDEN,
            )

        college_id = request.query_params.get("id")
        if not college_id:
            return error_response(message="Query parameter 'id' is required.")

        college = College.objects.filter(pk=college_id).first()
        if not college:
            return error_response(
                message="College not found.",
                status_code=status.HTTP_404_NOT_FOUND,
            )

        try:
            serializer = CollegeSerializer(college, data=request.data, partial=True)
            serializer.is_valid(raise_exception=True)
            college = serializer.save()
            CacheHook.bump_version(CacheKeys.COLLEGES)
            CacheHook.bump_version(CacheKeys.COLLEGE_MOUS)
            return success_response(
                data=CollegeSerializer(college).data,
                message="Partner college updated successfully.",
            )
        except ValidationError as e:
            return error_response(errors=e.detail, message="Validation failed.")

    @auto_schema(
        summary="Delete a partner college by ?id= (Admin only)",
        params={"id*": "College ID"},
    )
    def delete(self, request):
        if not _is_admin_user(request.user):
            return error_response(
                message="Only SKM Admin can delete partner colleges.",
                status_code=status.HTTP_403_FORBIDDEN,
            )

        college_id = request.query_params.get("id")
        if not college_id:
            return error_response(message="Query parameter 'id' is required.")

        college = College.objects.filter(pk=college_id).first()
        if not college:
            return error_response(
                message="College not found.",
                status_code=status.HTTP_404_NOT_FOUND,
            )

        college.delete()
        CacheHook.bump_version(CacheKeys.COLLEGES)
        CacheHook.bump_version(CacheKeys.COLLEGE_MOUS)
        return success_response(message="Partner college deleted successfully.")


class CollegeMoUView(APIView):
    permission_classes = [IsAuthenticated]
    parser_classes = [MultiPartParser, FormParser, JSONParser]

    def get_permissions(self):
        method_flag_map = {
            "GET": "is_view",
            "POST": "is_upload",
            "PUT": "is_update",
            "DELETE": "is_delete",
        }
        flag = method_flag_map.get(self.request.method, "is_view")
        return [IsAuthenticated(), HasModulePermission.for_module(MODULE_NAME, flag)()]

    @auto_schema(
        summary="List college MoUs (scoped to linked college for FACULTY SPOCs)",
        params={
            "id": "MoU ID (optional, returns single record)",
            "college_id": "Filter by College ID",
            "status": "Filter by status (DRAFT, ACTIVE, EXPIRED, TERMINATED, RENEWED)",
            "expiring_in_days": "Filter active MoUs expiring within N days (e.g. 30)",
            "search": "Search by MoU number, title, or college name",
            "page": "Page number",
            "size": "Page size",
        },
        response=CollegeMoUSerializer,
        many=True,
    )
    def get(self, request):
        queryset = CollegeMoU.objects.select_related("college", "created_by").order_by(
            "-valid_from", "-created_at"
        )

        # Scope FACULTY SPOCs strictly to their own college's MoUs
        # if not _is_admin_user(request.user):
        #     queryset = queryset.filter(college__faculty_user=request.user)

        mou_id = request.query_params.get("id")
        if mou_id:
            mou = queryset.filter(pk=mou_id).first()
            if not mou:
                return error_response(
                    message="College MoU not found or access denied.",
                    status_code=status.HTTP_404_NOT_FOUND,
                )
            return success_response(
                data=CollegeMoUSerializer(mou, context={"request": request}).data,
                message="College MoU fetched successfully.",
            )

        college_id = request.query_params.get("college_id")
        if college_id:
            queryset = queryset.filter(college_id=college_id)

        mou_status = request.query_params.get("status", "").strip().upper()
        if mou_status:
            queryset = queryset.filter(status=mou_status)

        expiring_days = request.query_params.get("expiring_in_days")
        if expiring_days and expiring_days.isdigit():
            today = datetime.date.today()
            cutoff = today + datetime.timedelta(days=int(expiring_days))
            queryset = queryset.filter(
                status=CollegeMoU.MoUStatus.ACTIVE,
                valid_until__gte=today,
                valid_until__lte=cutoff,
            )

        search = request.query_params.get("search", "").strip()
        if search:
            queryset = queryset.filter(
                Q(mou_number__icontains=search)
                | Q(title__icontains=search)
                | Q(college__name__icontains=search)
                | Q(college__college_code__icontains=search)
            )

        paginator = StandardPagination()
        page = paginator.paginate_queryset(queryset, request)
        serializer = CollegeMoUSerializer(page, many=True, context={"request": request})
        return paginator.get_paginated_response(
            serializer.data,
            message="College MoUs fetched successfully.",
        )

    @auto_schema(
        summary="Create a new College MoU (Admin only)",
        request=CollegeMoUSerializer,
        response=CollegeMoUSerializer,
    )
    def post(self, request):
        if not _is_admin_user(request.user):
            return error_response(
                message="Only SKM Admin can create College MoUs.",
                status_code=status.HTTP_403_FORBIDDEN,
            )

        try:
            serializer = CollegeMoUSerializer(
                data=request.data,
                context={"request": request},
            )
            serializer.is_valid(raise_exception=True)
            mou = serializer.save(created_by=request.user)
            CacheHook.bump_version(CacheKeys.COLLEGE_MOUS)
            CacheHook.bump_version(CacheKeys.COLLEGES)
            return success_response(
                data=CollegeMoUSerializer(mou, context={"request": request}).data,
                message="College MoU created successfully.",
                status_code=status.HTTP_201_CREATED,
            )
        except ValidationError as e:
            return error_response(errors=e.detail, message="Validation failed.")

    @auto_schema(
        summary="Update an existing College MoU by ?id= (Admin only)",
        params={"id*": "MoU ID"},
        request=CollegeMoUSerializer,
        response=CollegeMoUSerializer,
    )
    def put(self, request):
        if not _is_admin_user(request.user):
            return error_response(
                message="Only SKM Admin can update College MoUs.",
                status_code=status.HTTP_403_FORBIDDEN,
            )

        mou_id = request.query_params.get("id")
        if not mou_id:
            return error_response(message="Query parameter 'id' is required.")

        mou = CollegeMoU.objects.filter(pk=mou_id).first()
        if not mou:
            return error_response(
                message="College MoU not found.",
                status_code=status.HTTP_404_NOT_FOUND,
            )

        try:
            serializer = CollegeMoUSerializer(
                mou,
                data=request.data,
                partial=True,
                context={"request": request},
            )
            serializer.is_valid(raise_exception=True)
            mou = serializer.save()
            CacheHook.bump_version(CacheKeys.COLLEGE_MOUS)
            CacheHook.bump_version(CacheKeys.COLLEGES)
            return success_response(
                data=CollegeMoUSerializer(mou, context={"request": request}).data,
                message="College MoU updated successfully.",
            )
        except ValidationError as e:
            return error_response(errors=e.detail, message="Validation failed.")

    @auto_schema(
        summary="Delete a College MoU by ?id= (Admin only)",
        params={"id*": "MoU ID"},
    )
    def delete(self, request):
        if not _is_admin_user(request.user):
            return error_response(
                message="Only SKM Admin can delete College MoUs.",
                status_code=status.HTTP_403_FORBIDDEN,
            )

        mou_id = request.query_params.get("id")
        if not mou_id:
            return error_response(message="Query parameter 'id' is required.")

        mou = CollegeMoU.objects.filter(pk=mou_id).first()
        if not mou:
            return error_response(
                message="College MoU not found.",
                status_code=status.HTTP_404_NOT_FOUND,
            )

        mou.delete()
        CacheHook.bump_version(CacheKeys.COLLEGE_MOUS)
        CacheHook.bump_version(CacheKeys.COLLEGES)
        return success_response(message="College MoU deleted successfully.")


def _is_academic_admin(user):
    """Helper to check if the authenticated user is a superuser or holds ADMIN/SUPERUSER role."""
    if not user or not user.is_authenticated:
        return False
    if getattr(user, "is_superuser", False):
        return True
    return user.roles.filter(code__in=["ADMIN", "SUPERUSER"], is_active=True).exists()


class AcademicEventView(APIView):
    """
    GET    /api/academics/events/         -> Public/Shared paginated list (or ?id=<id> single detail)
    POST   /api/academics/events/         -> Admin creates FDP / Guest Lecture / Workshop
    PUT    /api/academics/events/?id=<id> -> Admin updates event
    DELETE /api/academics/events/?id=<id> -> Admin deletes (or deactivates if registrations exist)
    """

    parser_classes = [MultiPartParser, FormParser, JSONParser]

    def get_permissions(self):
        if self.request.method == "GET":
            return [AllowAny()]
        flag_map = {
            "POST": "is_upload",
            "PUT": "is_update",
            "DELETE": "is_delete",
        }
        return [
            IsAuthenticated(),
            HasModulePermission.for_module(
                "Academics", flag_map[self.request.method]
            )(),
        ]

    @auto_schema(
        summary="List or retrieve FDP, Guest Lectures, and Workshops",
        params={
            "id": "Filter by specific event ID",
            "event_type": "Filter by FDP, GUEST_LECTURE, WORKSHOP, or HANDS_ON_TRAINING",
            "mode": "Filter by ONLINE, ON_COLLEGE_CAMPUS, ON_COMPANY_CAMPUS, or HYBRID",
            "status": "Filter by DRAFT, WAITING_FOR_APPROVAL, UPCOMING, ONGOING, or COMPLETED",
            "department": "Filter by department name (partial match)",
            "college": "Filter by host college ID",
            "search": "Search by title, event_code, speaker_name, or department",
            "page": "Page number",
            "size": "Page size",
        },
        response=AcademicEventSerializer,
        many=True,
    )
    @CacheHook.cache_api_response(
        namespace=CacheKeys.ACADEMIC_EVENTS, timeout=CacheTTL.MEDIUM
    )
    def get(self, request):
        event_id = request.query_params.get("id")
        is_admin = _is_academic_admin(request.user)
        fund_type = request.query_params.get("fund_type")
        
        qs = (
            AcademicEvent.objects.select_related("college", "created_by")
            .annotate(
                active_registrations_count=Count(
                    "registrations",
                    filter=~Q(
                        registrations__status=AcademicEventRegistration.RegistrationStatus.CANCELLED
                    ),
                )
            )
            .all()
        )

        # Public/non-admin users only see active, non-draft events
        if not is_admin:
            qs = qs.filter(is_active=True).exclude(
                status__in=[AcademicEvent.EventStatus.DRAFT,
                AcademicEvent.EventStatus.WAITING_FOR_APPROVAL,]
            )

        if event_id:
            event = qs.filter(id=event_id).first()
            if not event:
                return error_response(
                    message="Academic event not found.",
                    status_code=status.HTTP_404_NOT_FOUND,
                )
            return success_response(
                data=AcademicEventSerializer(event, context={"request": request}).data,
                message="Academic event fetched successfully.",
            )

        # Query filters
        event_type = request.query_params.get("event_type")
        mode = request.query_params.get("mode")
        event_status = request.query_params.get("status")
        department = request.query_params.get("department")
        college_id = request.query_params.get("college")
        search = request.query_params.get("search")

        if event_type:
            qs = qs.filter(event_type=event_type.upper())
        if fund_type:
            qs = qs.filter(fund_type=fund_type.upper().strip())
        if mode:
            qs = qs.filter(mode=mode.upper())
        if event_status:
            qs = qs.filter(status=event_status.upper())
        if department:
            qs = qs.filter(department__icontains=department.strip())
        if college_id:
            qs = qs.filter(college_id=college_id)
        if search:
            q = search.strip()
            qs = qs.filter(
                Q(title__icontains=q)
                | Q(event_code__icontains=q)
                | Q(speaker_name__icontains=q)
                | Q(department__icontains=q)
                
            )

        paginator = StandardPagination()
        page = paginator.paginate_queryset(qs, request)
        serializer = AcademicEventSerializer(
            page, many=True, context={"request": request}
        )
        return paginator.get_paginated_response(
            serializer.data,
            message="Academic events fetched successfully.",
        )

    @auto_schema(
        summary="Create a new FDP, Guest Lecture, or Workshop (Admin)",
        request=AcademicEventSerializer,
        response=AcademicEventSerializer,
    )
    def post(self, request):
        serializer = AcademicEventSerializer(
            data=request.data, context={"request": request}
        )
        try:
            serializer.is_valid(raise_exception=True)
            event = serializer.save(created_by=request.user)
        except ValidationError as e:
            return error_response(errors=e.detail, message="Validation failed.")

        CacheHook.bump_version(CacheKeys.ACADEMIC_EVENTS)
        return success_response(
            data=AcademicEventSerializer(event, context={"request": request}).data,
            message="Academic event created successfully.",
            status_code=status.HTTP_201_CREATED,
        )

    @auto_schema(
        summary="Update an existing FDP, Guest Lecture, or Workshop (Admin)",
        params={"id*": "Academic event ID to update"},
        request=AcademicEventSerializer,
        response=AcademicEventSerializer,
    )
    def put(self, request):
        event_id = request.query_params.get("id")
        if not event_id:
            return error_response(message="Query parameter 'id' is required.")

        event = AcademicEvent.objects.filter(id=event_id).first()
        if not event:
            return error_response(
                message="Academic event not found.",
                status_code=status.HTTP_404_NOT_FOUND,
            )

        serializer = AcademicEventSerializer(
            event, data=request.data, partial=True, context={"request": request}
        )
        try:
            serializer.is_valid(raise_exception=True)
            updated_event = serializer.save()
        except ValidationError as e:
            return error_response(errors=e.detail, message="Validation failed.")

        CacheHook.bump_version(CacheKeys.ACADEMIC_EVENTS)
        return success_response(
            data=AcademicEventSerializer(
                updated_event, context={"request": request}
            ).data,
            message="Academic event updated successfully.",
        )

    @auto_schema(
        summary="Delete or deactivate an Academic Event (Admin)",
        params={"id*": "Academic event ID to delete"},
    )
    def delete(self, request):
        event_id = request.query_params.get("id")
        if not event_id:
            return error_response(message="Query parameter 'id' is required.")

        event = AcademicEvent.objects.filter(id=event_id).first()
        if not event:
            return error_response(
                message="Academic event not found.",
                status_code=status.HTTP_404_NOT_FOUND,
            )

        # Preserve historical data if participants have already registered
        if event.registrations.exists():
            event.is_active = False
            event.status = AcademicEvent.EventStatus.WAITING_FOR_APPROVAL
            event.save(update_fields=["is_active", "status", "updated_at"])
            CacheHook.bump_version(CacheKeys.ACADEMIC_EVENTS)
            return success_response(
                message="Event has existing registrations; marked as Waiting for Approval."
            )

        event.delete()
        CacheHook.bump_version(CacheKeys.ACADEMIC_EVENTS)
        return success_response(message="Academic event deleted successfully.")


class AcademicEventRegistrationView(APIView):
    """
    GET    /api/academics/event-registrations/         -> Role-scoped list (Admin / SPOC / Own) or ?id=<id>
    POST   /api/academics/event-registrations/         -> Register for an FDP / Guest Lecture (Public or Authenticated)
    DELETE /api/academics/event-registrations/?id=<id> -> Cancel registration (Owner or Admin)
    """

    parser_classes = [JSONParser, FormParser]

    def get_permissions(self):
        if self.request.method == "POST":
            return [AllowAny()]
        return [IsAuthenticated()]

    @auto_schema(
        summary="List event registrations (Admin: all, SPOC: college students/faculty, User: own)",
        params={
            "id": "Filter by specific registration ID",
            "event": "Filter by AcademicEvent ID",
            "status": "Filter by REGISTERED or CANCELLED",
            "participant_type": "Filter by FACULTY, STUDENT, or INDUSTRY",
            "search": "Search by registration_code, participant_name, participant_email, or college_name",
            "page": "Page number",
            "size": "Page size",
        },
        response=AcademicEventRegistrationSerializer,
        many=True,
    )
    def get(self, request):
        reg_id = request.query_params.get("id")
        user = request.user
        is_admin = _is_academic_admin(user)

        qs = AcademicEventRegistration.objects.select_related("event", "user").all()

        if not is_admin:
            managed_colleges = list(
                user.managed_colleges.filter(is_active=True).values_list(
                    "name", flat=True
                )
            )
            if managed_colleges:
                college_q = Q()
                for c_name in managed_colleges:
                    college_q |= Q(college_name__iexact=c_name)
                qs = qs.filter(
                    Q(user=user) | Q(participant_email__iexact=user.email) | college_q
                )
            else:
                qs = qs.filter(Q(user=user) | Q(participant_email__iexact=user.email))

        if reg_id:
            registration = qs.filter(id=reg_id).first()
            if not registration:
                return error_response(
                    message="Event registration not found.",
                    status_code=status.HTTP_404_NOT_FOUND,
                )
            return success_response(
                data=AcademicEventRegistrationSerializer(registration).data,
                message="Event registration fetched successfully.",
            )

        event_id = request.query_params.get("event")
        reg_status = request.query_params.get("status")
        participant_type = request.query_params.get("participant_type")
        search = request.query_params.get("search")

        if event_id:
            qs = qs.filter(event_id=event_id)
        if reg_status:
            qs = qs.filter(status=reg_status.upper())
        if participant_type:
            qs = qs.filter(participant_type=participant_type.upper())
        if search:
            q = search.strip()
            qs = qs.filter(
                Q(registration_code__icontains=q)
                | Q(participant_name__icontains=q)
                | Q(participant_email__icontains=q)
                | Q(college_name__icontains=q)
                | Q(university_roll_no__icontains=q)
            )

        paginator = StandardPagination()
        page = paginator.paginate_queryset(qs, request)
        serializer = AcademicEventRegistrationSerializer(page, many=True)
        return paginator.get_paginated_response(
            serializer.data,
            message="Event registrations fetched successfully.",
        )

    @auto_schema(
        summary="Register for an FDP, Guest Lecture, or Workshop",
        request=AcademicEventRegistrationSerializer,
        response=AcademicEventRegistrationSerializer,
    )
    def post(self, request):
        serializer = AcademicEventRegistrationSerializer(data=request.data)
        try:
            serializer.is_valid(raise_exception=True)
            linked_user = (
                request.user if request.user and request.user.is_authenticated else None
            )
            registration = serializer.save(user=linked_user)
        except ValidationError as e:
            return error_response(errors=e.detail, message="Registration failed.")

        CacheHook.bump_version(CacheKeys.ACADEMIC_EVENTS)

        return success_response(
            data=AcademicEventRegistrationSerializer(registration).data,
            message="Successfully registered for the academic event.",
            status_code=status.HTTP_201_CREATED,
        )

    @auto_schema(
        summary="Cancel an event registration (Participant or Admin)",
        params={"id*": "Event registration ID to cancel"},
    )
    def delete(self, request):
        reg_id = request.query_params.get("id")
        if not reg_id:
            return error_response(message="Query parameter 'id' is required.")

        registration = AcademicEventRegistration.objects.filter(id=reg_id).first()
        if not registration:
            return error_response(
                message="Event registration not found.",
                status_code=status.HTTP_404_NOT_FOUND,
            )

        user = request.user
        is_admin = _is_academic_admin(user)
        is_owner = (
            registration.user_id == user.id
            or registration.participant_email.lower() == user.email.lower()
        )

        if not (is_admin or is_owner):
            return error_response(
                message="You do not have permission to cancel this registration.",
                status_code=status.HTTP_403_FORBIDDEN,
            )

        registration.status = AcademicEventRegistration.RegistrationStatus.CANCELLED
        registration.save(update_fields=["status", "updated_at"])
        CacheHook.bump_version(CacheKeys.ACADEMIC_EVENTS)

        return success_response(message="Event registration cancelled successfully.")


class CampusEventRequestView(APIView):
    """
    GET    /api/academics/campus-requests/         -> Role-scoped list (Admin: all, SPOC/User: own) or ?id=<id>
    POST   /api/academics/campus-requests/         -> College SPOC / Faculty / Visitor submits campus event request
    PUT    /api/academics/campus-requests/?id=<id> -> Admin reviews, approves, schedules (links AcademicEvent), or rejects
    DELETE /api/academics/campus-requests/?id=<id> -> Submitter (while PENDING) or Admin deletes request
    """

    parser_classes = [JSONParser, FormParser]

    def get_permissions(self):
        if self.request.method == "POST":
            return [AllowAny()]
        if self.request.method == "PUT":
            return [
                IsAuthenticated(),
                HasModulePermission.for_module("Academics", "is_update")(),
            ]
        return [IsAuthenticated()]

    @auto_schema(
        summary="List campus FDP / Guest Lecture requests (Admin: all, SPOC/User: own)",
        params={
            "id": "Filter by specific campus event request ID",
            "status": "Filter by PENDING, APPROVED, SCHEDULED, or REJECTED",
            "event_type": "Filter by FDP, GUEST_LECTURE, or WORKSHOP",
            "college": "Filter by College ID",
            "search": "Search by request_code, college_name, contact_person_name, or proposed_topic",
            "page": "Page number",
            "size": "Page size",
        },
        response=CampusEventRequestSerializer,
        many=True,
    )
    def get(self, request):
        # Intentionally NOT cached because results are scoped per user/SPOC/admin
        req_id = request.query_params.get("id")
        user = request.user
        is_admin = _is_academic_admin(user)

        qs = CampusEventRequest.objects.select_related(
            "college", "requested_by", "linked_event"
        ).all()

        if not is_admin:
            managed_college_ids = list(
                user.managed_colleges.filter(is_active=True).values_list(
                    "id", flat=True
                )
            )
            managed_college_names = list(
                user.managed_colleges.filter(is_active=True).values_list(
                    "name", flat=True
                )
            )
            scope_q = Q(requested_by=user) | Q(contact_email__iexact=user.email)
            if managed_college_ids:
                scope_q |= Q(college_id__in=managed_college_ids)
            for c_name in managed_college_names:
                scope_q |= Q(college_name__iexact=c_name)
            qs = qs.filter(scope_q)

        if req_id:
            campus_req = qs.filter(id=req_id).first()
            if not campus_req:
                return error_response(
                    message="Campus event request not found.",
                    status_code=status.HTTP_404_NOT_FOUND,
                )
            return success_response(
                data=CampusEventRequestSerializer(campus_req).data,
                message="Campus event request fetched successfully.",
            )

        req_status = request.query_params.get("status")
        event_type = request.query_params.get("event_type")
        college_id = request.query_params.get("college")
        search = request.query_params.get("search")

        if req_status:
            qs = qs.filter(status=req_status.upper())
        if event_type:
            qs = qs.filter(event_type=event_type.upper())
        if college_id:
            qs = qs.filter(college_id=college_id)
        if search:
            q = search.strip()
            qs = qs.filter(
                Q(request_code__icontains=q)
                | Q(college_name__icontains=q)
                | Q(contact_person_name__icontains=q)
                | Q(proposed_topic__icontains=q)
            )

        paginator = StandardPagination()
        page = paginator.paginate_queryset(qs, request)
        serializer = CampusEventRequestSerializer(page, many=True)
        return paginator.get_paginated_response(
            serializer.data,
            message="Campus event requests fetched successfully.",
        )

    @auto_schema(
        summary="Submit a request for SKM Electronics to host an FDP or Guest Lecture",
        request=CampusEventRequestSerializer,
        response=CampusEventRequestSerializer,
    )
    def post(self, request):
        serializer = CampusEventRequestSerializer(data=request.data)
        try:
            serializer.is_valid(raise_exception=True)
            user = (
                request.user if request.user and request.user.is_authenticated else None
            )

            # Auto-link partner college if SPOC submits without explicitly passing college ID
            college = serializer.validated_data.get("college")
            if not college and user:
                college = user.managed_colleges.filter(is_active=True).first()

            campus_req = serializer.save(requested_by=user, college=college)
        except ValidationError as e:
            return error_response(errors=e.detail, message="Validation failed.")

        return success_response(
            data=CampusEventRequestSerializer(campus_req).data,
            message="Campus event request submitted successfully.",
            status_code=status.HTTP_201_CREATED,
        )

    @auto_schema(
        summary="Review, approve, schedule, or reject a campus event request (Admin)",
        params={"id*": "Campus event request ID"},
        request=CampusEventRequestReviewSerializer,
        response=CampusEventRequestSerializer,
    )
    def put(self, request):
        req_id = request.query_params.get("id")
        if not req_id:
            return error_response(message="Query parameter 'id' is required.")

        campus_req = CampusEventRequest.objects.filter(id=req_id).first()
        if not campus_req:
            return error_response(
                message="Campus event request not found.",
                status_code=status.HTTP_404_NOT_FOUND,
            )

        serializer = CampusEventRequestReviewSerializer(data=request.data)
        try:
            serializer.is_valid(raise_exception=True)
        except ValidationError as e:
            return error_response(errors=e.detail, message="Validation failed.")

        new_status = serializer.validated_data["status"]
        admin_remarks = serializer.validated_data.get(
            "admin_remarks", campus_req.admin_remarks
        )
        linked_event = serializer.validated_data.get(
            "linked_event", campus_req.linked_event
        )

        # If an AcademicEvent is linked, automatically promote status to SCHEDULED unless explicitly rejected
        if linked_event and new_status == CampusEventRequest.RequestStatus.APPROVED:
            new_status = CampusEventRequest.RequestStatus.SCHEDULED

        campus_req.status = new_status
        campus_req.admin_remarks = admin_remarks
        campus_req.linked_event = linked_event
        campus_req.save()

        return success_response(
            data=CampusEventRequestSerializer(campus_req).data,
            message="Campus event request updated successfully.",
        )

    @auto_schema(
        summary="Delete a campus event request (Submitter if Pending, or Admin)",
        params={"id*": "Campus event request ID to delete"},
    )
    def delete(self, request):
        req_id = request.query_params.get("id")
        if not req_id:
            return error_response(message="Query parameter 'id' is required.")

        campus_req = CampusEventRequest.objects.filter(id=req_id).first()
        if not campus_req:
            return error_response(
                message="Campus event request not found.",
                status_code=status.HTTP_404_NOT_FOUND,
            )

        user = request.user
        is_admin = _is_academic_admin(user)
        is_owner = (
            campus_req.requested_by_id == user.id
            or campus_req.contact_email.lower() == user.email.lower()
        )

        if not (is_admin or is_owner):
            return error_response(
                message="You do not have permission to delete this request.",
                status_code=status.HTTP_403_FORBIDDEN,
            )

        if (
            not is_admin
            and campus_req.status != CampusEventRequest.RequestStatus.PENDING
        ):
            return error_response(
                message="Only pending requests can be deleted by the submitter."
            )

        campus_req.delete()
        return success_response(message="Campus event request deleted successfully.")


class GovtTrainingProgrammeView(APIView):
    """
    GET    /api/academics/govt-programmes/         -> Public paginated list (or ?id=<id> single detail)
    POST   /api/academics/govt-programmes/         -> Admin publishes a new Govt training programme
    PUT    /api/academics/govt-programmes/?id=<id> -> Admin updates programme details / brochure / status
    DELETE /api/academics/govt-programmes/?id=<id> -> Admin deletes programme
    """

    parser_classes = [MultiPartParser, FormParser, JSONParser]

    def get_permissions(self):
        if self.request.method == "GET":
            return [AllowAny()]
        flag_map = {
            "POST": "is_upload",
            "PUT": "is_update",
            "DELETE": "is_delete",
        }
        return [
            IsAuthenticated(),
            HasModulePermission.for_module(
                "Academics", flag_map[self.request.method]
            )(),
        ]

    @auto_schema(
        summary="List or retrieve Government Training Programme information",
        params={
            "id": "Filter by specific programme ID",
            "scheme_category": "Filter by NAAN_MUDHALVAN, AICTE, MSME, SKILL_INDIA, NIELIT, TNSDC, or OTHER",
            "mode": "Filter by ONLINE, OFFLINE, or HYBRID",
            "status": "Filter by UPCOMING, OPEN, ONGOING, or CLOSED",
            "department": "Filter by department or domain (partial match)",
            "is_featured": "Filter featured programmes (true/false)",
            "search": "Search by title, programme_code, organizing_body, or department_or_domain",
            "page": "Page number",
            "size": "Page size",
        },
        response=GovtTrainingProgrammeSerializer,
        many=True,
    )
    @CacheHook.cache_api_response(
        namespace=CacheKeys.GOVT_PROGRAMMES, timeout=CacheTTL.LONG
    )
    def get(self, request):
        prog_id = request.query_params.get("id")
        is_admin = _is_academic_admin(request.user)

        qs = GovtTrainingProgramme.objects.select_related("created_by").all()

        if not is_admin:
            qs = qs.filter(is_active=True)

        if prog_id:
            programme = qs.filter(id=prog_id).first()
            if not programme:
                return error_response(
                    message="Government training programme not found.",
                    status_code=status.HTTP_404_NOT_FOUND,
                )
            return success_response(
                data=GovtTrainingProgrammeSerializer(
                    programme, context={"request": request}
                ).data,
                message="Government training programme fetched successfully.",
            )

        scheme_category = request.query_params.get("scheme_category")
        mode = request.query_params.get("mode")
        prog_status = request.query_params.get("status")
        department = request.query_params.get("department")
        is_featured = request.query_params.get("is_featured")
        search = request.query_params.get("search")

        if scheme_category:
            qs = qs.filter(scheme_category=scheme_category.upper())
        if mode:
            qs = qs.filter(mode=mode.upper())
        if prog_status:
            qs = qs.filter(status=prog_status.upper())
        if department:
            qs = qs.filter(department_or_domain__icontains=department.strip())
        if is_featured is not None:
            if is_featured.lower() in ("true", "1", "yes"):
                qs = qs.filter(is_featured=True)
            elif is_featured.lower() in ("false", "0", "no"):
                qs = qs.filter(is_featured=False)
        if search:
            q = search.strip()
            qs = qs.filter(
                Q(title__icontains=q)
                | Q(programme_code__icontains=q)
                | Q(organizing_body__icontains=q)
                | Q(department_or_domain__icontains=q)
            )

        paginator = StandardPagination()
        page = paginator.paginate_queryset(qs, request)
        serializer = GovtTrainingProgrammeSerializer(
            page, many=True, context={"request": request}
        )
        return paginator.get_paginated_response(
            serializer.data,
            message="Government training programmes fetched successfully.",
        )

    @auto_schema(
        summary="Publish a new Government Training Programme (Admin)",
        request=GovtTrainingProgrammeSerializer,
        response=GovtTrainingProgrammeSerializer,
    )
    def post(self, request):
        serializer = GovtTrainingProgrammeSerializer(
            data=request.data, context={"request": request}
        )
        try:
            serializer.is_valid(raise_exception=True)
            programme = serializer.save(created_by=request.user)
        except ValidationError as e:
            return error_response(errors=e.detail, message="Validation failed.")

        CacheHook.bump_version(CacheKeys.GOVT_PROGRAMMES)
        return success_response(
            data=GovtTrainingProgrammeSerializer(
                programme, context={"request": request}
            ).data,
            message="Government training programme published successfully.",
            status_code=status.HTTP_201_CREATED,
        )

    @auto_schema(
        summary="Update a Government Training Programme (Admin)",
        params={"id*": "Government training programme ID"},
        request=GovtTrainingProgrammeSerializer,
        response=GovtTrainingProgrammeSerializer,
    )
    def put(self, request):
        prog_id = request.query_params.get("id")
        if not prog_id:
            return error_response(message="Query parameter 'id' is required.")

        programme = GovtTrainingProgramme.objects.filter(id=prog_id).first()
        if not programme:
            return error_response(
                message="Government training programme not found.",
                status_code=status.HTTP_404_NOT_FOUND,
            )

        serializer = GovtTrainingProgrammeSerializer(
            programme, data=request.data, partial=True, context={"request": request}
        )
        try:
            serializer.is_valid(raise_exception=True)
            updated_prog = serializer.save()
        except ValidationError as e:
            return error_response(errors=e.detail, message="Validation failed.")

        CacheHook.bump_version(CacheKeys.GOVT_PROGRAMMES)
        return success_response(
            data=GovtTrainingProgrammeSerializer(
                updated_prog, context={"request": request}
            ).data,
            message="Government training programme updated successfully.",
        )

    @auto_schema(
        summary="Delete a Government Training Programme (Admin)",
        params={"id*": "Government training programme ID to delete"},
    )
    def delete(self, request):
        prog_id = request.query_params.get("id")
        if not prog_id:
            return error_response(message="Query parameter 'id' is required.")

        programme = GovtTrainingProgramme.objects.filter(id=prog_id).first()
        if not programme:
            return error_response(
                message="Government training programme not found.",
                status_code=status.HTTP_404_NOT_FOUND,
            )

        programme.delete()
        CacheHook.bump_version(CacheKeys.GOVT_PROGRAMMES)

        return success_response(
            message="Government training programme deleted successfully."
        )


class JournalPublicationAPIView(APIView):
    def get_permissions(self):
        if self.request.method == "GET":
            return [AllowAny()]
        return [IsAuthenticated()]

    def _get_visible_queryset(self, request):
        user = request.user
        if user.is_authenticated and user.is_staff:
            return JournalPublication.objects.all()
        if user.is_authenticated:
            # Authenticated users see all APPROVED publications + their own submissions
            return JournalPublication.objects.filter(
                Q(status=JournalPublication.Status.APPROVED, is_active=True)
                | Q(submitted_by=user)
            )
        # Unauthenticated visitors see only APPROVED & active publications
        return JournalPublication.objects.filter(
            status=JournalPublication.Status.APPROVED,
            is_active=True,
        )

    def get(self, request, *args, **kwargs):
        publication_id = request.query_params.get("id")
        qs = self._get_visible_queryset(request)

        if publication_id:
            try:
                publication = qs.get(pk=publication_id)
            except (JournalPublication.DoesNotExist, ValueError):
                return error_response(
                    message="Journal publication not found.",
                    status_code=status.HTTP_404_NOT_FOUND,
                )
            serializer = JournalPublicationSerializer(publication)
            return success_response(
                data=serializer.data,
                message="Journal publication retrieved successfully.",
            )

        publications = apply_search_and_filters(
            queryset=qs,
            request=request,
            search_fields=("title", "authors", "journal_name", "doi", "issn", "indexing"),
        )
        serializer = JournalPublicationSerializer(publications, many=True)
        return success_response(
            data=serializer.data,
            message="Journal publications retrieved successfully.",
        )

    def post(self, request, *args, **kwargs):
        # Check if admin has restricted this user from publishing
        restriction = UserPublicationRestriction.objects.filter(
            user=request.user,
            is_restricted=True,
        ).first()
        if restriction and not request.user.is_staff:
            msg = "You are restricted from submitting journal publications."
            if restriction.reason:
                msg += f" Reason: {restriction.reason}"
            return error_response(
                message=msg,
                status_code=status.HTTP_403_FORBIDDEN,
            )

        serializer = JournalPublicationSerializer(data=request.data)
        if serializer.is_valid():
            # Auto-approve if submitted by admin; otherwise set to PENDING
            initial_status = (
                JournalPublication.Status.APPROVED
                if request.user.is_staff
                else JournalPublication.Status.PENDING
            )
            serializer.save(
                submitted_by=request.user,
                status=initial_status,
            )
            message = (
                "Journal publication published successfully."
                if initial_status == JournalPublication.Status.APPROVED
                else "Journal publication submitted and is pending admin approval."
            )
            return success_response(
                data=serializer.data,
                message=message,
                status_code=status.HTTP_201_CREATED,
            )
        return error_response(
            errors=serializer.errors,
            message="Please correct the errors below.",
            status_code=status.HTTP_400_BAD_REQUEST,
        )

    def put(self, request, *args, **kwargs):
        publication_id = request.query_params.get("id")
        if not publication_id:
            return error_response(
                message="Query parameter 'id' is required for update.",
                status_code=status.HTTP_400_BAD_REQUEST,
            )

        try:
            publication = JournalPublication.objects.get(pk=publication_id)
        except (JournalPublication.DoesNotExist, ValueError):
            return error_response(
                message="Journal publication not found.",
                status_code=status.HTTP_404_NOT_FOUND,
            )

        # Only admin or the original owner can edit
        if not request.user.is_staff and publication.submitted_by != request.user:
            return error_response(
                message="You do not have permission to edit this publication.",
                status_code=status.HTTP_403_FORBIDDEN,
            )

        serializer = JournalPublicationSerializer(publication, data=request.data, partial=True)
        if serializer.is_valid():
            # If a non-admin edits an already-approved/rejected post, reset to PENDING for re-review
            if not request.user.is_staff:
                serializer.save(status=JournalPublication.Status.PENDING)
            else:
                serializer.save()
            return success_response(
                data=serializer.data,
                message="Journal publication updated successfully.",
                status_code=status.HTTP_200_OK,
            )
        return error_response(
            errors=serializer.errors,
            message="Please correct the errors below.",
            status_code=status.HTTP_400_BAD_REQUEST,
        )

    def delete(self, request, *args, **kwargs):
        publication_id = request.query_params.get("id")
        if not publication_id:
            return error_response(
                message="Query parameter 'id' is required for deletion.",
                status_code=status.HTTP_400_BAD_REQUEST,
            )

        try:
            publication = JournalPublication.objects.get(pk=publication_id)
        except (JournalPublication.DoesNotExist, ValueError):
            return error_response(
                message="Journal publication not found.",
                status_code=status.HTTP_404_NOT_FOUND,
            )

        if not request.user.is_staff and publication.submitted_by != request.user:
            return error_response(
                message="You do not have permission to delete this publication.",
                status_code=status.HTTP_403_FORBIDDEN,
            )

        publication.delete()
        return success_response(
            message="Journal publication deleted successfully.",
            status_code=status.HTTP_200_OK,
        )


class JournalPublicationApprovalAPIView(APIView):
    """Admin endpoint to approve or reject a submitted publication."""
    permission_classes = [IsAdminUser]

    def put(self, request, *args, **kwargs):
        publication_id = request.query_params.get("id")
        if not publication_id:
            return error_response(
                message="Query parameter 'id' is required.",
                status_code=status.HTTP_400_BAD_REQUEST,
            )

        try:
            publication = JournalPublication.objects.get(pk=publication_id)
        except (JournalPublication.DoesNotExist, ValueError):
            return error_response(
                message="Journal publication not found.",
                status_code=status.HTTP_404_NOT_FOUND,
            )

        serializer = AdminJournalApprovalSerializer(data=request.data)
        if serializer.is_valid():
            publication.status = serializer.validated_data["status"]
            publication.admin_remarks = serializer.validated_data.get("admin_remarks", "")
            publication.reviewed_by = request.user
            publication.reviewed_at = timezone.now()
            publication.save()

            return success_response(
                data=JournalPublicationSerializer(publication).data,
                message=f"Journal publication marked as {publication.status}.",
                status_code=status.HTTP_200_OK,
            )
        return error_response(
            errors=serializer.errors,
            message="Invalid approval request.",
            status_code=status.HTTP_400_BAD_REQUEST,
        )


class UserPublicationRestrictionAPIView(APIView):
    """Admin endpoint to restrict or unrestrict a specific user from publishing."""
    permission_classes = [IsAdminUser]

    def get(self, request, *args, **kwargs):
        restrictions = UserPublicationRestriction.objects.select_related("user").all()
        serializer = UserPublicationRestrictionSerializer(restrictions, many=True)
        return success_response(
            data=serializer.data,
            message="User publication restrictions retrieved successfully.",
        )

    def post(self, request, *args, **kwargs):
        user_id = request.data.get("user")
        is_restricted = request.data.get("is_restricted", True)
        reason = request.data.get("reason", "")

        if not user_id:
            return error_response(
                message="'user' (user ID) is required.",
                status_code=status.HTTP_400_BAD_REQUEST,
            )

        restriction, _ = UserPublicationRestriction.objects.update_or_create(
            user_id=user_id,
            defaults={
                "is_restricted": bool(is_restricted),
                "reason": reason,
                "restricted_by": request.user,
            },
        )
        serializer = UserPublicationRestrictionSerializer(restriction)
        action_text = "restricted from" if restriction.is_restricted else "allowed to"
        return success_response(
            data=serializer.data,
            message=f"User has been {action_text} publishing journals.",
            status_code=status.HTTP_200_OK,
        )

class TenderListCreateAPIView(APIView):
    """Endpoint to view showcase tenders (public) and upload new tenders (admin)."""
    parser_classes = [MultiPartParser, FormParser, JSONParser]

    def get_permissions(self):
        if self.request.method == "GET":
            return [AllowAny()]
        return [IsAdminUser()]

    def get(self, request, *args, **kwargs):
        queryset = Tender.objects.all()

        is_active = request.query_params.get("is_active")
        if is_active is not None:
            queryset = queryset.filter(is_active=is_active.lower() == "true")

        tender_status = request.query_params.get("status")
        if tender_status:
            queryset = queryset.filter(status=tender_status)

        search = request.query_params.get("search")
        if search:
            queryset = queryset.filter(
                Q(tender_number__icontains=search)
                | Q(title__icontains=search)
                | Q(issuing_authority__icontains=search)
            )

        serializer = TenderSerializer(queryset, many=True, context={"request": request})
        return success_response(
            data=serializer.data,
            message="Tenders retrieved successfully.",
            status_code=status.HTTP_200_OK,
        )

    def post(self, request, *args, **kwargs):
        serializer = TenderSerializer(data=request.data, context={"request": request})
        if not serializer.is_valid():
            return error_response(
                message="Validation failed.",
                errors=serializer.errors,
                status_code=status.HTTP_400_BAD_REQUEST,
            )

        serializer.save()
        return success_response(
            data=serializer.data,
            message="Tender uploaded successfully.",
            status_code=status.HTTP_201_CREATED,
        )


class TenderDetailAPIView(APIView):
    """Endpoint to retrieve, update, or delete a specific showcase tender."""
    parser_classes = [MultiPartParser, FormParser, JSONParser]

    def get_permissions(self):
        if self.request.method == "GET":
            return [AllowAny()]
        return [IsAdminUser()]

    def get_object(self, pk):
        try:
            return Tender.objects.get(pk=pk)
        except Tender.DoesNotExist:
            return None

    def get(self, request, pk, *args, **kwargs):
        tender = self.get_object(pk)
        if not tender:
            return error_response(
                message="Tender not found.",
                status_code=status.HTTP_404_NOT_FOUND,
            )

        serializer = TenderSerializer(tender, context={"request": request})
        return success_response(
            data=serializer.data,
            message="Tender details retrieved successfully.",
            status_code=status.HTTP_200_OK,
        )

    def put(self, request, pk, *args, **kwargs):
        tender = self.get_object(pk)
        if not tender:
            return error_response(
                message="Tender not found.",
                status_code=status.HTTP_404_NOT_FOUND,
            )

        serializer = TenderSerializer(
            tender, data=request.data, partial=True, context={"request": request}
        )
        if not serializer.is_valid():
            return error_response(
                message="Validation failed.",
                errors=serializer.errors,
                status_code=status.HTTP_400_BAD_REQUEST,
            )

        serializer.save()
        return success_response(
            data=serializer.data,
            message="Tender updated successfully.",
            status_code=status.HTTP_200_OK,
        )

    def delete(self, request, pk, *args, **kwargs):
        tender = self.get_object(pk)
        if not tender:
            return error_response(
                message="Tender not found.",
                status_code=status.HTTP_404_NOT_FOUND,
            )

        tender.delete()
        return success_response(
            data=None,
            message="Tender deleted successfully.",
            status_code=status.HTTP_200_OK,
        )
class AcademicEventCertificateView(APIView):
    """
    GET  /api/academics/event-certificates/ -> List certificates (Admin: all, SPOC: college, User: own)
    POST /api/academics/event-certificates/ -> Issue or regenerate certificate for a registration (Admin)
    """

    permission_classes = [IsAuthenticated]
    parser_classes = [JSONParser, FormParser, MultiPartParser]

    @auto_schema(
        summary="Get FDP / Guest Lecture certificates",
        params={
            "id": int,
            "event": int,
            "registration": int,
            "certificate_number": str,
            "search": str,
        },
        response=AcademicEventCertificateSerializer,
        many=True,
    )
    def get(self, request):
        user = request.user
        qs = AcademicEventCertificate.objects.select_related(
            "registration", "registration__user", "event", "user"
        ).all()

        if not _is_academic_admin(user):
            managed_colleges = list(
                user.managed_colleges.filter(is_active=True).values_list("name", flat=True)
            )
            scope_q = Q(user=user) | Q(registration__participant_email__iexact=user.email)
            for c_name in managed_colleges:
                scope_q |= Q(registration__college_name__iexact=c_name)
            qs = qs.filter(scope_q, is_revoked=False)

        cert_id = request.query_params.get("id")
        if cert_id:
            cert = qs.filter(id=cert_id).first()
            if not cert:
                return error_response(
                    message="Certificate not found.", status_code=status.HTTP_404_NOT_FOUND
                )
            return success_response(
                data=AcademicEventCertificateSerializer(
                    cert, context={"request": request}
                ).data
            )

        if request.query_params.get("event"):
            qs = qs.filter(event_id=request.query_params["event"])
        if request.query_params.get("registration"):
            qs = qs.filter(registration_id=request.query_params["registration"])
        if request.query_params.get("certificate_number"):
            qs = qs.filter(
                certificate_number__iexact=request.query_params["certificate_number"].strip()
            )
        if request.query_params.get("search"):
            q = request.query_params["search"].strip()
            qs = qs.filter(
                Q(certificate_number__icontains=q)
                | Q(registration__participant_name__icontains=q)
                | Q(registration__participant_email__icontains=q)
                | Q(registration__college_name__icontains=q)
                | Q(event__title__icontains=q)
            )

        paginator = StandardPagination()
        page = paginator.paginate_queryset(qs, request)
        serializer = AcademicEventCertificateSerializer(
            page, many=True, context={"request": request}
        )
        return paginator.get_paginated_response(
            serializer.data, message="Event certificates retrieved successfully."
        )

    @auto_schema(
        summary="Issue or regenerate an FDP / Guest Lecture certificate with QR (Admin)",
        request=AcademicEventCertificateSerializer,
        response=AcademicEventCertificateSerializer,
    )
    def post(self, request):
        if not _is_academic_admin(request.user):
            return error_response(
                message="Admin privileges required.",
                status_code=status.HTTP_403_FORBIDDEN,
            )

        reg_id = request.data.get("registration")
        if not reg_id:
            return error_response(
                errors={"registration": "Registration ID is required."},
                message="Validation failed.",
            )

        registration = (
            AcademicEventRegistration.objects.select_related("event", "user")
            .filter(id=reg_id)
            .first()
        )
        if not registration:
            return error_response(
                message="Event registration not found.",
                status_code=status.HTTP_404_NOT_FOUND,
            )

        if (
            registration.status
            == AcademicEventRegistration.RegistrationStatus.CANCELLED
        ):
            return error_response(
                message="Cannot issue a certificate for a cancelled registration.",
                status_code=status.HTTP_400_BAD_REQUEST,
            )

        existing_cert = AcademicEventCertificate.objects.filter(
            registration=registration
        ).first()

        serializer = AcademicEventCertificateSerializer(
            instance=existing_cert,
            data=request.data,
            partial=True,
            context={"request": request},
        )
        if not serializer.is_valid():
            return error_response(
                errors=serializer.errors, message="Validation failed."
            )

        created = existing_cert is None
        cert = serializer.save(
            registration=registration,
            event=registration.event,
            user=registration.user,
            issued_by=request.user if created else existing_cert.issued_by,
        )

        base_url = request.build_absolute_uri("/").rstrip("/")
        build_academic_event_certificate_pdf(cert, base_url=base_url)

        return success_response(
            data=AcademicEventCertificateSerializer(
                cert, context={"request": request}
            ).data,
            message="Event certificate generated successfully.",
            status_code=status.HTTP_201_CREATED if created else status.HTTP_200_OK,
        )



class BulkIssueAcademicEventCertificateView(APIView):
    """
    POST /api/academics/event-certificates/bulk-issue/
    Body options:
      1) { "event": 1, "remarks": "Successfully completed 5-day FDP" }
         -> Issues/regenerates certificates for ALL active (REGISTERED) participants of Event #1.
      2) { "event": 1, "registration_ids": [2, 5, 8], "remarks": "..." }
         -> Issues/regenerates certificates only for the selected registration IDs in Event #1.
    """

    permission_classes = [IsAuthenticated]
    parser_classes = [JSONParser, FormParser]

    @auto_schema(
        summary="Bulk issue QR-verifiable certificates for an Academic Event (Admin)",
    )
    def post(self, request):
        if not _is_academic_admin(request.user):
            return error_response(
                message="Admin privileges required.",
                status_code=status.HTTP_403_FORBIDDEN,
            )

        event_id = request.data.get("event")
        if not event_id:
            return error_response(
                errors={"event": "Event ID is required."},
                message="Validation failed.",
                status_code=status.HTTP_400_BAD_REQUEST,
            )

        event = AcademicEvent.objects.filter(id=event_id).first()
        if not event:
            return error_response(
                message="Academic event not found.",
                status_code=status.HTTP_404_NOT_FOUND,
            )

        registrations = AcademicEventRegistration.objects.filter(
            event=event,
            status=AcademicEventRegistration.RegistrationStatus.REGISTERED,
        ).select_related("user")

        # Optional: filter to specific registration IDs if passed by frontend checkboxes
        registration_ids = request.data.get("registration_ids")
        if registration_ids:
            if not isinstance(registration_ids, list):
                return error_response(
                    errors={"registration_ids": "Must be a list of registration IDs."},
                    message="Validation failed.",
                )
            registrations = registrations.filter(id__in=registration_ids)

        if not registrations.exists():
            return error_response(
                message="No active registrations found to issue certificates.",
                status_code=status.HTTP_400_BAD_REQUEST,
            )

        remarks = str(request.data.get("remarks", "")).strip()
        base_url = request.build_absolute_uri("/").rstrip("/")

        newly_issued = 0
        regenerated = 0
        certificates = []

        for reg in registrations:
            defaults = {
                "event": event,
                "user": reg.user,
                "issued_by": request.user,
                "remarks": remarks,
            }
            cert, created = AcademicEventCertificate.objects.get_or_create(
                registration=reg,
                defaults=defaults,
            )
            if not created and remarks:
                cert.remarks = remarks
                cert.save(update_fields=["remarks", "updated_at"])

            build_academic_event_certificate_pdf(cert, base_url=base_url)

            if created:
                newly_issued += 1
            else:
                regenerated += 1
            certificates.append(cert)

        return success_response(
            data={
                "event_id": event.id,
                "event_code": event.event_code,
                "event_title": event.title,
                "newly_issued": newly_issued,
                "regenerated": regenerated,
                "total_processed": len(certificates),
                "certificates": AcademicEventCertificateSerializer(
                    certificates, many=True, context={"request": request}
                ).data,
            },
            message=f"Bulk issuance complete: {newly_issued} newly issued, {regenerated} regenerated.",
            status_code=status.HTTP_200_OK,
        )

class VerifyAcademicEventCertificateView(APIView):
    """Public QR verification endpoint (renders HTML card on mobile/browser, or JSON for API clients)."""

    authentication_classes = []
    permission_classes = [AllowAny]

    def _wants_json(self, request):
        accept = request.headers.get("Accept", "")
        return request.query_params.get("format") == "json" or (
            "application/json" in accept and "text/html" not in accept
        )

    def get(self, request, token):
        cert = (
            AcademicEventCertificate.objects.select_related(
                "registration", "registration__user", "event", "user"
            )
            .filter(verification_token=token)
            .first()
        )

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
                    "student_name": cert.registration.participant_name,
                },
                status=400,
            )

        data = AcademicEventCertificateSerializer(
            cert, context={"request": request}
        ).data
        data["is_valid"] = True

        if self._wants_json(request):
            return success_response(
                data=data,
                message="Event certificate verified successfully.",
            )

        return render(
            request,
            "verify_certificate.html",
            {"status": "valid", "data": data},
            status=200,
        )