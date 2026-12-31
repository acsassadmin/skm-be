from core.schema import auto_schema
from django.db.models import Q
from rest_framework import status
from rest_framework.exceptions import ValidationError
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.permissions import AllowAny, BasePermission, IsAuthenticated
from rest_framework.views import APIView

from utils.pagination import StandardPagination
from utils.responses import error_response, success_response

from .models import *
from .serializers import *


def is_admin_user(user) -> bool:
    return bool(
        user and user.is_authenticated and (user.is_superuser or user.has_role("ADMIN"))
    )


class DepartmentView(APIView):
    pagination_class = StandardPagination
    parser_classes = [MultiPartParser, FormParser, JSONParser]

    def get_permissions(self):
        if self.request.method == "GET":
            return [AllowAny()]
        return [IsAuthenticated()]

    @auto_schema(
        summary="Get departments",
        params={"id": int, "search": str, "page": int},
        response=DepartmentSerializer,
        many=True,
    )
    def get(self, request):
        department_id = request.query_params.get("id")
        if department_id:
            department = Department.objects.filter(id=department_id).first()
            if not department:
                return error_response(
                    message="Department not found.",
                    status_code=status.HTTP_404_NOT_FOUND,
                )
            return success_response(
                data=DepartmentSerializer(department, context={"request": request}).data
            )

        queryset = Department.objects.all()
        if not is_admin_user(request.user):
            queryset = queryset.filter(is_active=True)

        search = request.query_params.get("search")
        if search:
            queryset = queryset.filter(
                Q(name__icontains=search)
                | Q(code__icontains=search)
                | Q(description__icontains=search)
            )

        paginator = self.pagination_class()
        paginated_queryset = paginator.paginate_queryset(queryset, request, view=self)
        serializer = DepartmentSerializer(
            paginated_queryset, many=True, context={"request": request}
        )
        return paginator.get_paginated_response(
            serializer.data, message="Departments retrieved successfully."
        )

    @auto_schema(
        summary="Create department",
        request=DepartmentSerializer,
        response=DepartmentSerializer,
    )
    def post(self, request):
        if not is_admin_user(request.user):
            return error_response(
                message="Admin privileges required.",
                status_code=status.HTTP_403_FORBIDDEN,
            )

        serializer = DepartmentSerializer(
            data=request.data, context={"request": request}
        )
        try:
            serializer.is_valid(raise_exception=True)
        except ValidationError as e:
            return error_response(
                errors=e.detail,
                message="Department validation failed.",
            )

        department = serializer.save()
        return success_response(
            data=DepartmentSerializer(department, context={"request": request}).data,
            message="Department created successfully.",
            status_code=status.HTTP_201_CREATED,
        )

    @auto_schema(
        summary="Update department",
        params={"id": int},
        request=DepartmentSerializer,
        response=DepartmentSerializer,
    )
    def put(self, request):
        if not is_admin_user(request.user):
            return error_response(
                message="Admin privileges required.",
                status_code=status.HTTP_403_FORBIDDEN,
            )

        department_id = request.query_params.get("id")
        department = Department.objects.filter(id=department_id).first()
        if not department:
            return error_response(
                message="Department not found.",
                status_code=status.HTTP_404_NOT_FOUND,
            )

        serializer = DepartmentSerializer(
            department, data=request.data, partial=True, context={"request": request}
        )
        try:
            serializer.is_valid(raise_exception=True)
        except ValidationError as e:
            return error_response(
                errors=e.detail,
                message="Department update failed.",
            )

        serializer.save()
        return success_response(
            data=serializer.data,
            message="Department updated successfully.",
        )

    @auto_schema(
        summary="Delete department",
        params={"id": int},
    )
    def delete(self, request):
        if not is_admin_user(request.user):
            return error_response(
                message="Admin privileges required.",
                status_code=status.HTTP_403_FORBIDDEN,
            )

        department_id = request.query_params.get("id")
        department = Department.objects.filter(id=department_id).first()
        if not department:
            return error_response(
                message="Department not found.",
                status_code=status.HTTP_404_NOT_FOUND,
            )

        department.delete()
        return success_response(message="Department deleted successfully.")


class ProjectView(APIView):
    pagination_class = StandardPagination
    parser_classes = [MultiPartParser, FormParser, JSONParser]

    def get_permissions(self):
        if self.request.method == "GET":
            return [AllowAny()]
        return [IsAuthenticated()]

    @auto_schema(
        summary="Get projects",
        params={
            "id": int,
            "slug": str,
            "department": int,
            "project_type": str,
            "domain": str,
            "difficulty": str,
            "featured": bool,
            "max_budget": float,
            "search": str,
            "page": int,
        },
        response=ProjectSerializer,
        many=True,
    )
    def get(self, request):
        project_id = request.query_params.get("id")
        slug = request.query_params.get("slug")

        if project_id or slug:
            qs = Project.objects.select_related("department").prefetch_related(
                "components", "images", "videos"
            )
            project = (
                qs.filter(id=project_id).first()
                if project_id
                else qs.filter(slug=slug).first()
            )
            if not project:
                return error_response(
                    message="Project not found.",
                    status_code=status.HTTP_404_NOT_FOUND,
                )
            return success_response(
                data=ProjectSerializer(project, context={"request": request}).data
            )

        queryset = (
            Project.objects.select_related("department")
            .prefetch_related("components", "images", "videos")
            .all()
        )
        if not is_admin_user(request.user):
            queryset = queryset.filter(is_active=True)

        department_id = request.query_params.get("department")
        if department_id:
            queryset = queryset.filter(department_id=department_id)

        project_type = request.query_params.get("project_type")
        if project_type:
            queryset = queryset.filter(project_type=project_type.upper())

        domain = request.query_params.get("domain")
        if domain:
            queryset = queryset.filter(domain__icontains=domain)

        difficulty = request.query_params.get("difficulty")
        if difficulty:
            queryset = queryset.filter(difficulty_level=difficulty.upper())

        featured = request.query_params.get("featured")
        if featured and featured.lower() == "true":
            queryset = queryset.filter(is_featured=True)

        max_budget = request.query_params.get("max_budget")
        if max_budget:
            queryset = queryset.filter(estimated_budget__lte=max_budget)

        search = request.query_params.get("search")
        if search:
            queryset = queryset.filter(
                Q(title__icontains=search)
                | Q(project_code__icontains=search)
                | Q(domain__icontains=search)
                | Q(short_description__icontains=search)
                | Q(abstract__icontains=search)
            )

        paginator = self.pagination_class()
        paginated_queryset = paginator.paginate_queryset(queryset, request, view=self)
        serializer = ProjectSerializer(
            paginated_queryset, many=True, context={"request": request}
        )
        return paginator.get_paginated_response(
            serializer.data, message="Projects retrieved successfully."
        )

    @auto_schema(
        summary="Create project",
        request=ProjectSerializer,
        response=ProjectSerializer,
    )
    def post(self, request):
        if not is_admin_user(request.user):
            return error_response(
                message="Admin privileges required.",
                status_code=status.HTTP_403_FORBIDDEN,
            )

        serializer = ProjectSerializer(data=request.data, context={"request": request})
        try:
            serializer.is_valid(raise_exception=True)
        except ValidationError as e:
            return error_response(
                errors=e.detail,
                message="Project validation failed.",
            )

        project = serializer.save()
        return success_response(
            data=ProjectSerializer(project, context={"request": request}).data,
            message="Project created successfully.",
            status_code=status.HTTP_201_CREATED,
        )

    @auto_schema(
        summary="Update project",
        params={"id": int},
        request=ProjectSerializer,
        response=ProjectSerializer,
    )
    def put(self, request):
        if not is_admin_user(request.user):
            return error_response(
                message="Admin privileges required.",
                status_code=status.HTTP_403_FORBIDDEN,
            )

        project_id = request.query_params.get("id")
        project = Project.objects.filter(id=project_id).first()
        if not project:
            return error_response(
                message="Project not found.",
                status_code=status.HTTP_404_NOT_FOUND,
            )

        serializer = ProjectSerializer(
            project, data=request.data, partial=True, context={"request": request}
        )
        try:
            serializer.is_valid(raise_exception=True)
        except ValidationError as e:
            return error_response(
                errors=e.detail,
                message="Project update failed.",
            )

        serializer.save()
        return success_response(
            data=serializer.data,
            message="Project updated successfully.",
        )

    @auto_schema(
        summary="Delete project",
        params={"id": int},
    )
    def delete(self, request):
        if not is_admin_user(request.user):
            return error_response(
                message="Admin privileges required.",
                status_code=status.HTTP_403_FORBIDDEN,
            )

        project_id = request.query_params.get("id")
        project = Project.objects.filter(id=project_id).first()
        if not project:
            return error_response(
                message="Project not found.",
                status_code=status.HTTP_404_NOT_FOUND,
            )

        project.delete()
        return success_response(message="Project deleted successfully.")


class IsAdminOrReadOnly(BasePermission):
    def has_permission(self, request, view):
        if request.method == "GET":
            return True
        return bool(
            request.user
            and request.user.is_authenticated
            and is_admin_user(request.user)
        )


class ProjectComponentView(APIView):
    """Manage individual components of a project (GET by ?project=, POST, PATCH by ?id=, DELETE by ?id=)."""

    parser_classes = [JSONParser, FormParser, MultiPartParser]
    permission_classes = [IsAdminOrReadOnly]

    def _get_component(self, component_id):
        if not component_id:
            return None, error_response(
                message="Component ID is required.",
                status_code=status.HTTP_400_BAD_REQUEST,
            )
        try:
            comp = ProjectComponent.objects.filter(id=component_id).first()
        except (ValueError, TypeError):
            return None, error_response(
                message="Invalid Component ID format.",
                status_code=status.HTTP_400_BAD_REQUEST,
            )
        if not comp:
            return None, error_response(
                message="Component not found.",
                status_code=status.HTTP_404_NOT_FOUND,
            )
        return comp, None

    @auto_schema(
        summary="Get project components",
        params={"project": int},
        response=ProjectComponentSerializer,
        many=True,
    )
    def get(self, request):
        project_id = request.query_params.get("project")
        queryset = ProjectComponent.objects.all()

        if project_id:
            try:
                queryset = queryset.filter(project_id=project_id)
            except (ValueError, TypeError):
                return error_response(
                    message="Invalid project ID format.",
                    status_code=status.HTTP_400_BAD_REQUEST,
                )

        serializer = ProjectComponentSerializer(queryset, many=True)
        return success_response(
            data=serializer.data, message="Components retrieved successfully."
        )

    @auto_schema(
        summary="Add one or multiple project components",
        request=ProjectComponentSerializer(many=True),
        response=ProjectComponentSerializer(many=True),
    )
    def post(self, request):
        is_many = isinstance(request.data, list)
        serializer = ProjectComponentSerializer(data=request.data, many=is_many)
        try:
            serializer.is_valid(raise_exception=True)
        except ValidationError as e:
            return error_response(
                errors=e.detail, message="Component validation failed."
            )

        components = serializer.save()
        return success_response(
            data=ProjectComponentSerializer(components, many=is_many).data,
            message="Components added successfully.",
            status_code=status.HTTP_201_CREATED,
        )

    @auto_schema(
        summary="Update project component",
        params={"id": int},
        request=ProjectComponentSerializer,
        response=ProjectComponentSerializer,
    )
    def put(self, request):
        comp, err = self._get_component(request.query_params.get("id"))
        if err:
            return err

        serializer = ProjectComponentSerializer(comp, data=request.data, partial=True)
        try:
            serializer.is_valid(raise_exception=True)
        except ValidationError as e:
            return error_response(errors=e.detail, message="Component update failed.")

        serializer.save()
        return success_response(
            data=serializer.data, message="Component updated successfully."
        )

    @auto_schema(summary="Delete project component", params={"id": int})
    def delete(self, request):
        comp, err = self._get_component(request.query_params.get("id"))
        if err:
            return err

        comp.delete()  # Automatically triggers project.recalculate_budget()
        return success_response(message="Component deleted successfully.")


class ProjectImageView(APIView):
    parser_classes = [MultiPartParser, FormParser, JSONParser]

    def get_permissions(self):
        if self.request.method == "GET":
            return [AllowAny()]
        return [IsAuthenticated()]

    @auto_schema(
        summary="Get project images",
        params={"id": int, "project": int},
        response=ProjectImageSerializer,
        many=True,
    )
    def get(self, request):
        image_id = request.query_params.get("id")
        if image_id:
            image_obj = ProjectImage.objects.filter(id=image_id).first()
            if not image_obj:
                return error_response(
                    message="Project image not found.",
                    status_code=status.HTTP_404_NOT_FOUND,
                )
            return success_response(
                data=ProjectImageSerializer(
                    image_obj, context={"request": request}
                ).data
            )

        project_id = request.query_params.get("project")
        queryset = (
            ProjectImage.objects.filter(project_id=project_id)
            if project_id
            else ProjectImage.objects.all()
        )
        serializer = ProjectImageSerializer(
            queryset, many=True, context={"request": request}
        )
        return success_response(
            data=serializer.data,
            message="Project images retrieved successfully.",
        )

    @auto_schema(
        summary="Upload project image",
        request=ProjectImageSerializer,
        response=ProjectImageSerializer,
    )
    def post(self, request):
        if not is_admin_user(request.user):
            return error_response(
                message="Admin privileges required.",
                status_code=status.HTTP_403_FORBIDDEN,
            )

        serializer = ProjectImageSerializer(
            data=request.data, context={"request": request}
        )
        try:
            serializer.is_valid(raise_exception=True)
        except ValidationError as e:
            return error_response(
                errors=e.detail,
                message="Project image validation failed.",
            )

        image_obj = serializer.save()
        return success_response(
            data=ProjectImageSerializer(image_obj, context={"request": request}).data,
            message="Project image uploaded successfully.",
            status_code=status.HTTP_201_CREATED,
        )

    @auto_schema(
        summary="Update project image",
        params={"id": int},
        request=ProjectImageSerializer,
        response=ProjectImageSerializer,
    )
    def put(self, request):
        if not is_admin_user(request.user):
            return error_response(
                message="Admin privileges required.",
                status_code=status.HTTP_403_FORBIDDEN,
            )

        image_id = request.query_params.get("id")
        if not image_id:
            return error_response(
                message="Image ID is required.",
                status_code=status.HTTP_400_BAD_REQUEST,
            )

        image_obj = ProjectImage.objects.filter(id=image_id).first()
        if not image_obj:
            return error_response(
                message="Project image not found.",
                status_code=status.HTTP_404_NOT_FOUND,
            )

        serializer = ProjectImageSerializer(
            image_obj, data=request.data, partial=True, context={"request": request}
        )
        try:
            serializer.is_valid(raise_exception=True)
        except ValidationError as e:
            return error_response(
                errors=e.detail,
                message="Project image update failed.",
            )

        serializer.save()
        return success_response(
            data=serializer.data,
            message="Project image updated successfully.",
        )

    @auto_schema(
        summary="Delete project image",
        params={"id": int},
    )
    def delete(self, request):
        if not is_admin_user(request.user):
            return error_response(
                message="Admin privileges required.",
                status_code=status.HTTP_403_FORBIDDEN,
            )

        image_id = request.query_params.get("id")
        if not image_id:
            return error_response(
                message="Image ID is required.",
                status_code=status.HTTP_400_BAD_REQUEST,
            )

        image_obj = ProjectImage.objects.filter(id=image_id).first()
        if not image_obj:
            return error_response(
                message="Project image not found.",
                status_code=status.HTTP_404_NOT_FOUND,
            )

        image_obj.delete()
        return success_response(message="Project image deleted successfully.")


class ProjectVideoView(APIView):
    parser_classes = [MultiPartParser, FormParser, JSONParser]

    def get_permissions(self):
        if self.request.method == "GET":
            return [AllowAny()]
        return [IsAuthenticated()]

    @auto_schema(
        summary="Get project videos",
        params={"id": int, "project": int},
        response=ProjectVideoSerializer,
        many=True,
    )
    def get(self, request):
        video_id = request.query_params.get("id")
        if video_id:
            video_obj = ProjectVideo.objects.filter(id=video_id).first()
            if not video_obj:
                return error_response(
                    message="Project video not found.",
                    status_code=status.HTTP_404_NOT_FOUND,
                )
            return success_response(
                data=ProjectVideoSerializer(
                    video_obj, context={"request": request}
                ).data
            )

        project_id = request.query_params.get("project")
        queryset = (
            ProjectVideo.objects.filter(project_id=project_id)
            if project_id
            else ProjectVideo.objects.all()
        )
        serializer = ProjectVideoSerializer(
            queryset, many=True, context={"request": request}
        )
        return success_response(
            data=serializer.data,
            message="Project videos retrieved successfully.",
        )

    @auto_schema(
        summary="Add project video",
        request=ProjectVideoSerializer,
        response=ProjectVideoSerializer,
    )
    def post(self, request):
        if not is_admin_user(request.user):
            return error_response(
                message="Admin privileges required.",
                status_code=status.HTTP_403_FORBIDDEN,
            )

        serializer = ProjectVideoSerializer(
            data=request.data, context={"request": request}
        )
        try:
            serializer.is_valid(raise_exception=True)
        except ValidationError as e:
            return error_response(
                errors=e.detail,
                message="Project video validation failed.",
            )

        video_obj = serializer.save()
        return success_response(
            data=ProjectVideoSerializer(video_obj, context={"request": request}).data,
            message="Project video added successfully.",
            status_code=status.HTTP_201_CREATED,
        )

    @auto_schema(
        summary="Update project video",
        params={"id": int},
        request=ProjectVideoSerializer,
        response=ProjectVideoSerializer,
    )
    def put(self, request):
        if not is_admin_user(request.user):
            return error_response(
                message="Admin privileges required.",
                status_code=status.HTTP_403_FORBIDDEN,
            )

        video_id = request.query_params.get("id")
        if not video_id:
            return error_response(
                message="Video ID is required.",
                status_code=status.HTTP_400_BAD_REQUEST,
            )

        video_obj = ProjectVideo.objects.filter(id=video_id).first()
        if not video_obj:
            return error_response(
                message="Project video not found.",
                status_code=status.HTTP_404_NOT_FOUND,
            )

        serializer = ProjectVideoSerializer(
            video_obj, data=request.data, partial=True, context={"request": request}
        )
        try:
            serializer.is_valid(raise_exception=True)
        except ValidationError as e:
            return error_response(
                errors=e.detail,
                message="Project video update failed.",
            )

        serializer.save()
        return success_response(
            data=serializer.data,
            message="Project video updated successfully.",
        )

    @auto_schema(
        summary="Delete project video",
        params={"id": int},
    )
    def delete(self, request):
        if not is_admin_user(request.user):
            return error_response(
                message="Admin privileges required.",
                status_code=status.HTTP_403_FORBIDDEN,
            )

        video_id = request.query_params.get("id")
        if not video_id:
            return error_response(
                message="Video ID is required.",
                status_code=status.HTTP_400_BAD_REQUEST,
            )

        video_obj = ProjectVideo.objects.filter(id=video_id).first()
        if not video_obj:
            return error_response(
                message="Project video not found.",
                status_code=status.HTTP_404_NOT_FOUND,
            )

        video_obj.delete()
        return success_response(message="Project video deleted successfully.")


class MentorView(APIView):
    """Manage mentors (GET all or by ?id= / ?project= / ?internship= / ?search=, POST, PUT by ?id=, DELETE by ?id=)."""

    parser_classes = [JSONParser, FormParser, MultiPartParser]

    def get_permissions(self):
        if self.request.method == "GET":
            return [AllowAny()]
        return [IsAuthenticated()]

    @auto_schema(
        summary="Get mentors",
        params={
            "id": int,
            "project": int,
            "internship": int,
            "is_featured": bool,
            "search": str,
        },
        response=MentorSerializer,
        many=True,
    )
    def get(self, request):
        mentor_id = request.query_params.get("id")
        if mentor_id:
            mentor = (
                Mentor.objects.prefetch_related("projects").filter(id=mentor_id).first()
            )
            if not mentor:
                return error_response(
                    message="Mentor not found.",
                    status_code=status.HTTP_404_NOT_FOUND,
                )
            serializer = MentorSerializer(mentor)
            return success_response(
                data=serializer.data,
                message="Mentor retrieved successfully.",
            )

        queryset = Mentor.objects.prefetch_related("projects").all()

        if not (request.user.is_authenticated and is_admin_user(request.user)):
            queryset = queryset.filter(is_active=True)

        project_id = request.query_params.get("project")
        if project_id:
            queryset = queryset.filter(projects__id=project_id)

        internship_id = request.query_params.get("internship")
        if internship_id:
            queryset = queryset.filter(internships__id=internship_id)

        is_featured = request.query_params.get("is_featured")
        if is_featured is not None:
            queryset = queryset.filter(
                is_featured=is_featured.lower() in ("true", "1", "yes")
            )

        search = request.query_params.get("search")
        if search:
            queryset = queryset.filter(
                Q(name__icontains=search)
                | Q(specialization__icontains=search)
                | Q(designation__icontains=search)
            )

        serializer = MentorSerializer(queryset.distinct(), many=True)
        return success_response(
            data=serializer.data,
            message="Mentors retrieved successfully.",
        )

    @auto_schema(
        summary="Create a new mentor",
        request=MentorSerializer,
        response=MentorSerializer,
    )
    def post(self, request):
        if not is_admin_user(request.user):
            return error_response(
                message="Admin privileges required.",
                status_code=status.HTTP_403_FORBIDDEN,
            )

        serializer = MentorSerializer(data=request.data)
        try:
            serializer.is_valid(raise_exception=True)
        except ValidationError as e:
            return error_response(
                errors=e.detail,
                message="Mentor validation failed.",
            )

        serializer.save()
        return success_response(
            data=serializer.data,
            message="Mentor created successfully.",
            status_code=status.HTTP_201_CREATED,
        )

    @auto_schema(
        summary="Update mentor",
        params={"id": int},
        request=MentorSerializer,
        response=MentorSerializer,
    )
    def put(self, request):
        if not is_admin_user(request.user):
            return error_response(
                message="Admin privileges required.",
                status_code=status.HTTP_403_FORBIDDEN,
            )

        mentor_id = request.query_params.get("id")
        if not mentor_id:
            return error_response(
                message="Mentor ID is required.",
                status_code=status.HTTP_400_BAD_REQUEST,
            )

        mentor = Mentor.objects.filter(id=mentor_id).first()
        if not mentor:
            return error_response(
                message="Mentor not found.",
                status_code=status.HTTP_404_NOT_FOUND,
            )

        serializer = MentorSerializer(mentor, data=request.data, partial=True)
        try:
            serializer.is_valid(raise_exception=True)
        except ValidationError as e:
            return error_response(
                errors=e.detail,
                message="Mentor update failed.",
            )

        serializer.save()
        return success_response(
            data=serializer.data,
            message="Mentor updated successfully.",
        )

    @auto_schema(
        summary="Delete mentor",
        params={"id": int},
    )
    def delete(self, request):
        if not is_admin_user(request.user):
            return error_response(
                message="Admin privileges required.",
                status_code=status.HTTP_403_FORBIDDEN,
            )

        mentor_id = request.query_params.get("id")
        if not mentor_id:
            return error_response(
                message="Mentor ID is required.",
                status_code=status.HTTP_400_BAD_REQUEST,
            )

        mentor = Mentor.objects.filter(id=mentor_id).first()
        if not mentor:
            return error_response(
                message="Mentor not found.",
                status_code=status.HTTP_404_NOT_FOUND,
            )

        mentor.delete()
        return success_response(message="Mentor deleted successfully.")


class ProjectOrderView(APIView):
    """Manage student project enquiries/orders (GET, POST by student, PUT by admin ?id=, DELETE by admin ?id=)."""

    parser_classes = [JSONParser, FormParser, MultiPartParser]
    permission_classes = [IsAuthenticated]

    @auto_schema(
        summary="Get project orders",
        params={
            "id": int,
            "enquiry_status": str,
            "progress_status": str,
            "project": int,
            "mentor": int,
            "search": str,
        },
        response=ProjectOrderSerializer,
        many=True,
    )
    def get(self, request):
        queryset = (
            ProjectOrders.objects.select_related(
                "project", "student__user", "assigned_mentor", "reviewed_by"
            )
            .prefetch_related(
                "payment_orders__user",
                "payment_orders__transactions__verified_by",
            )
            .all()
        )

        # Non-admin users can only view their own project orders or Buy Now purchases
        if not is_admin_user(request.user):
            student = getattr(request.user, "student_profile", None)
            if student:
                queryset = queryset.filter(
                    Q(student=student) | Q(payment_orders__user=request.user)
                ).distinct()
            else:
                queryset = queryset.filter(
                    payment_orders__user=request.user
                ).distinct()

        order_id = request.query_params.get("id")
        if order_id:
            order = queryset.filter(id=order_id).first()
            if not order:
                return error_response(
                    message="Project order not found.",
                    status_code=status.HTTP_404_NOT_FOUND,
                )
            return success_response(
                data=ProjectOrderSerializer(
                    order, context={"request": request}
                ).data,
                message="Project order retrieved successfully.",
            )

        enquiry_status = request.query_params.get("enquiry_status")
        if enquiry_status:
            queryset = queryset.filter(enquiry_status=enquiry_status.upper())

        progress_status = request.query_params.get("progress_status")
        if progress_status:
            queryset = queryset.filter(progress_status=progress_status.upper())

        project_id = request.query_params.get("project")
        if project_id:
            queryset = queryset.filter(project_id=project_id)

        mentor_id = request.query_params.get("mentor")
        if mentor_id:
            queryset = queryset.filter(assigned_mentor_id=mentor_id)

        search = request.query_params.get("search")
        if search:
            queryset = queryset.filter(
                Q(project_code__icontains=search)
                | Q(project__title__icontains=search)
                | Q(student__user__full_name__icontains=search)
                | Q(student__user__email__icontains=search)
                | Q(payment_orders__order_number__icontains=search)
                | Q(payment_orders__user__full_name__icontains=search)
                | Q(payment_orders__user__email__icontains=search)
                | Q(
                    payment_orders__transactions__utr_number__icontains=search
                )
            ).distinct()

        serializer = ProjectOrderSerializer(
            queryset, many=True, context={"request": request}
        )
        return success_response(
            data=serializer.data,
            message="Project orders retrieved successfully.",
        )

    @auto_schema(
        summary="Submit a project enquiry (Student)",
        request=StudentProjectOrderCreateSerializer,
        response=ProjectOrderSerializer,
    )
    def post(self, request):
        serializer = StudentProjectOrderCreateSerializer(
            data=request.data, context={"request": request}
        )
        try:
            serializer.is_valid(raise_exception=True)
        except ValidationError as e:
            return error_response(
                errors=e.detail,
                message="Project enquiry validation failed.",
            )

        order = serializer.save()
        return success_response(
            data=ProjectOrderSerializer(order, context={"request": request}).data,
            message="Project enquiry submitted successfully.",
            status_code=status.HTTP_201_CREATED,
        )

    @auto_schema(
        summary="Review enquiry, assign mentor, update payment & progress (Admin)",
        params={"id": int},
        request=AdminProjectOrderUpdateSerializer,
        response=ProjectOrderSerializer,
    )
    def put(self, request):
        if not is_admin_user(request.user):
            return error_response(
                message="Admin privileges required.",
                status_code=status.HTTP_403_FORBIDDEN,
            )

        order_id = request.query_params.get("id")
        if not order_id:
            return error_response(
                message="Project order ID is required.",
                status_code=status.HTTP_400_BAD_REQUEST,
            )

        order = ProjectOrders.objects.filter(id=order_id).first()
        if not order:
            return error_response(
                message="Project order not found.",
                status_code=status.HTTP_404_NOT_FOUND,
            )

        serializer = AdminProjectOrderUpdateSerializer(
            order, data=request.data, partial=True, context={"request": request}
        )
        try:
            serializer.is_valid(raise_exception=True)
        except ValidationError as e:
            return error_response(
                errors=e.detail,
                message="Project order update failed.",
            )

        updated_order = serializer.save()
        return success_response(
            data=ProjectOrderSerializer(
                updated_order, context={"request": request}
            ).data,
            message="Project order updated successfully.",
        )

    @auto_schema(
        summary="Delete project order (Admin)",
        params={"id": int},
    )
    def delete(self, request):
        if not is_admin_user(request.user):
            return error_response(
                message="Admin privileges required.",
                status_code=status.HTTP_403_FORBIDDEN,
            )

        order_id = request.query_params.get("id")
        if not order_id:
            return error_response(
                message="Project order ID is required.",
                status_code=status.HTTP_400_BAD_REQUEST,
            )

        order = ProjectOrders.objects.filter(id=order_id).first()
        if not order:
            return error_response(
                message="Project order not found.",
                status_code=status.HTTP_404_NOT_FOUND,
            )

        order.delete()
        return success_response(message="Project order deleted successfully.")
