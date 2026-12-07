from django.db import transaction
from rest_framework import serializers
import json

from .models import *


class DepartmentSerializer(serializers.ModelSerializer):
    class Meta:
        model = Department
        fields = [
            "id",
            "name",
            "code",
            "slug",
            "description",
            "icon",
            "is_active",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "slug", "created_at", "updated_at"]

    def validate_name(self, value):
        name = value.strip()
        qs = Department.objects.filter(name__iexact=name)
        if self.instance:
            qs = qs.exclude(pk=self.instance.pk)
        if qs.exists():
            raise serializers.ValidationError("A department with this name already exists.")
        return name

    def validate_code(self, value):
        if not value:
            return value
        code = value.strip().upper()
        qs = Department.objects.filter(code__iexact=code)
        if self.instance:
            qs = qs.exclude(pk=self.instance.pk)
        if qs.exists():
            raise serializers.ValidationError("A department with this code already exists.")
        return code

class ProjectComponentSerializer(serializers.ModelSerializer):
    total_cost = serializers.DecimalField(max_digits=10, decimal_places=2, read_only=True)

    class Meta:
        model = ProjectComponent
        fields = [
            "id",
            "project",
            "name",
            "component_type",
            "specification",
            "quantity",
            "unit_cost",
            "total_cost",
            "is_optional",
            "display_order",
        ]
        read_only_fields = ["id", "total_cost"]
        extra_kwargs = {"project": {"required": False}}


class ProjectImageSerializer(serializers.ModelSerializer):
    class Meta:
        model = ProjectImage
        fields = [
            "id",
            "project",
            "image",
            "alt_text",
            "is_primary",
            "display_order",
            "created_at",
        ]
        read_only_fields = ["id", "created_at"]


class ProjectVideoSerializer(serializers.ModelSerializer):
    class Meta:
        model = ProjectVideo
        fields = [
            "id",
            "project",
            "title",
            "video_url",
            "video_file",
            "created_at",
        ]
        read_only_fields = ["id", "created_at"]


class ProjectSerializer(serializers.ModelSerializer):
    department_name = serializers.CharField(source="department.name", read_only=True)
    department_code = serializers.CharField(source="department.code", read_only=True)
    components = ProjectComponentSerializer(many=True, required=False)
    images = ProjectImageSerializer(many=True, read_only=True)
    videos = ProjectVideoSerializer(many=True, read_only=True)

    class Meta:
        model = Project
        fields = [
            "id",
            "department",
            "department_name",
            "department_code",
            "title",
            "slug",
            "project_code",
            "project_type",
            "domain",
            "difficulty_level",
            "thumbnail_image",
            "short_description",
            "abstract",
            "description",
            "tech_stack",
            "deliverables",
            "abstract_file",
            "documentation_file",
            "synopsis_file",
            "estimated_budget",
            "duration_weeks",
            "average_rating",
            "review_count",
            "is_featured",
            "is_active",
            "components",
            "images",
            "videos",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "slug", "average_rating", "review_count", "created_at", "updated_at"]

        def to_internal_value(self, data):
            """
            Safely converts QueryDict to a shallow dict so uploaded files (BufferedRandom)
            are not deep-copied, while parsing JSON strings for list/nested fields.
            """
            if hasattr(data, "getlist"):
                plain_data = {}
                for key in data.keys():
                    values = data.getlist(key)
                    plain_data[key] = values[0] if len(values) == 1 else values
                data = plain_data
            elif isinstance(data, dict):
                data = dict(data)

            for json_field in ["tech_stack", "deliverables", "components"]:
                val = data.get(json_field)
                if isinstance(val, str) and val.strip():
                    try:
                        data[json_field] = json.loads(val)
                    except json.JSONDecodeError:
                        pass

            return super().to_internal_value(data)


    def validate_project_code(self, value):
        code = value.strip().upper()
        qs = Project.objects.filter(project_code__iexact=code)
        if self.instance:
            qs = qs.exclude(pk=self.instance.pk)
        if qs.exists():
            raise serializers.ValidationError("A project with this project_code already exists.")
        return code

    @transaction.atomic
    def create(self, validated_data):
        components_data = validated_data.pop("components", [])
        project = Project.objects.create(**validated_data)

        for idx, comp in enumerate(components_data):
            comp.pop("project", None)
            comp.setdefault("display_order", idx)
            ProjectComponent.objects.create(project=project, **comp)

        return project

    @transaction.atomic
    def update(self, instance, validated_data):
        components_data = validated_data.pop("components", None)

        for attr, value in validated_data.items():
            setattr(instance, attr, value)
        instance.save()

        # If components list is passed on PUT, replace existing component list cleanly
        if components_data is not None:
            instance.components.all().delete()
            for idx, comp in enumerate(components_data):
                comp.pop("project", None)
                comp.setdefault("display_order", idx)
                ProjectComponent.objects.create(project=instance, **comp)
            instance.recalculate_budget()

        return instance
    
    
class MentorBriefSerializer(serializers.ModelSerializer):
    """Lightweight nested serializer to embed inside ProjectSerializer or InternshipSerializer."""

    class Meta:
        model = Mentor
        fields = [
            "id",
            "name",
            "slug",
            "designation",
            "qualification",
            "specialization",
            "experience_years",
            "profile_image",
            "linkedin_url",
            "average_rating",
        ]

class MentorSerializer(serializers.ModelSerializer):
    # Writeable ID lists to assign projects/internships directly from Mentor API
    project_ids = serializers.PrimaryKeyRelatedField(
        source="projects",
        queryset=Project.objects.all(),
        many=True,
        required=False,
    )
    # Uncomment once Internship model is imported:
    # internship_ids = serializers.PrimaryKeyRelatedField(
    #     source="internships",
    #     queryset=Internship.objects.all(),
    #     many=True,
    #     required=False,
    # )

    assigned_projects = serializers.SerializerMethodField(read_only=True)
    # assigned_internships = serializers.SerializerMethodField(read_only=True)

    class Meta:
        model = Mentor
        fields = [
            "id",
            "name",
            "slug",
            "designation",
            "qualification",
            "specialization",
            "experience_years",
            "bio",
            "profile_image",
            "email",
            "phone",
            "linkedin_url",
            "projects_guided_count",
            "average_rating",
            "display_order",
            "is_featured",
            "is_active",
            "project_ids",
            # "internship_ids",
            "assigned_projects",
            # "assigned_internships",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "slug", "created_at", "updated_at"]
        
        
    def create(self, validated_data):
        projects = validated_data.pop("projects", None)
        # internships = validated_data.pop("internships", None)

        mentor = Mentor.objects.create(**validated_data)

        if projects is not None:
            mentor.projects.set(projects)
        # if internships is not None:
        #     mentor.internships.set(internships)

        return mentor

    def update(self, instance, validated_data):
        projects = validated_data.pop("projects", None)
        # internships = validated_data.pop("internships", None)

        for attr, value in validated_data.items():
            setattr(instance, attr, value)
        instance.save()

        if projects is not None:
            instance.projects.set(projects)
        # if internships is not None:
        #     instance.internships.set(internships)

        return instance


    def get_assigned_projects(self, obj):
        return [
            {"id": p.id, "title": p.title, "project_code": p.project_code}
            for p in obj.projects.all()
        ]

    # def get_assigned_internships(self, obj):
    #     return [
    #         {"id": i.id, "title": i.title}
    #         for i in obj.internships.all()
    #     ]