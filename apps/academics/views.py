import datetime
from django.db.models import Count, Q
from django.http import HttpResponse
from rest_framework import status
from rest_framework.exceptions import ValidationError
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.permissions import IsAuthenticated
from rest_framework.views import APIView

from utils.permissions import HasModulePermission
from core.cache_constants import CacheKeys
from core.cache_hooks import CacheHook
from utils.pagination import StandardPagination
from utils.responses import error_response, success_response
from core.schema import auto_schema

from .models import College, CollegeMoU
from .serializers import CollegeMoUSerializer, CollegeSerializer


MODULE_NAME = "College Partnerships"


def _is_admin_user(user) -> bool:
    if not user or not user.is_authenticated:
        return False
    return user.is_superuser or user.roles.filter(
        code__in=["ADMIN", "SUPERUSER"],
        is_active=True,
    ).exists()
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
        serializer = CollegeSerializer(page, many=True,context={"request":request})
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


