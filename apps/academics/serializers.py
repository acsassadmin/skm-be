import os
import re
from django.db import transaction
from rest_framework import serializers
from accounts.models import Role, User
from .models import College, CollegeMoU
from utils.email_service import send_spoc_welcome_email
ALLOWED_SCOPE_AREAS = {
    "FINAL_YEAR_PROJECTS",
    "INTERNSHIPS",
    "FDP",
    "GUEST_LECTURES",
    "WORKSHOPS",
    "LAB_SETUP",
}

ALLOWED_MOU_EXTENSIONS = {".pdf", ".jpg", ".jpeg", ".png", ".doc", ".docx"}
MAX_MOU_FILE_SIZE_BYTES = 10 * 1024 * 1024  # 10 MB


class CollegeSerializer(serializers.ModelSerializer):
    faculty_user_email = serializers.EmailField(source="faculty_user.email", read_only=True)
    total_mous = serializers.IntegerField(read_only=True, default=0)
    active_mous = serializers.IntegerField(read_only=True, default=0)
    create_spoc_login = serializers.BooleanField(default=False, write_only=True, required=False)
    spoc_initial_password = serializers.SerializerMethodField(read_only=True)

    class Meta:
        model = College
        fields = [
            "id",
            "college_code",
            "name",
            "affiliation_university",
            "city",
            "state",
            "pincode",
            "address",
            "website",
            "coordinator_name",
            "coordinator_designation",
            "coordinator_email",
            "coordinator_phone",
            "faculty_user",
            "faculty_user_email",
            "create_spoc_login",
            "spoc_initial_password",
            "is_active",
            "total_mous",
            "active_mous",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "college_code", "created_at", "updated_at"]

    def get_spoc_initial_password(self, obj):
        return getattr(obj, "_generated_spoc_password", None)

    def validate_faculty_user(self, user):
        if user is None:
            return user
        if not user.roles.filter(code="FACULTY", is_active=True).exists():
            raise serializers.ValidationError("Assigned user must have an active FACULTY role.")
        return user

    def _provision_spoc_user(self, validated_data, instance=None):
        email = (validated_data.get("coordinator_email") or getattr(instance, "coordinator_email", "")).strip().lower()
        name = (validated_data.get("coordinator_name") or getattr(instance, "coordinator_name", "")).strip()
        phone = (validated_data.get("coordinator_phone") or getattr(instance, "coordinator_phone", "")).strip()

        faculty_role, _ = Role.objects.get_or_create(
            code="FACULTY",
            defaults={"name": "Faculty", "requires_approval": True, "is_active": True},
        )

        digits = re.sub(r"\D", "", phone)
        temp_password = f"SKM@{digits[-4:] if len(digits) >= 4 else '2026'}"

        user = User.objects.filter(email=email).first()
        generated_pw = None
        if not user:
            user = User.objects.create_user(
                email=email,
                username=email,
                password=temp_password,
                full_name=name,
                phone=phone,
                is_active=True,
                is_approved=True,
            )
            generated_pw = temp_password
        else:
            user.is_active = True
            user.is_approved = True
            user.save(update_fields=["is_active", "is_approved"])

        user.roles.add(faculty_role)
        return user, generated_pw

    @transaction.atomic
    def create(self, validated_data):
        create_spoc = validated_data.pop("create_spoc_login", False)
        generated_pw = None
        if create_spoc and not validated_data.get("faculty_user"):
            spoc_user, generated_pw = self._provision_spoc_user(validated_data)
            validated_data["faculty_user"] = spoc_user

        college = super().create(validated_data)
        if generated_pw and college.faculty_user:
            college._generated_spoc_password = generated_pw
            transaction.on_commit(
                lambda: send_spoc_welcome_email(
                    recipient_email=college.faculty_user.email,
                    coordinator_name=college.coordinator_name,
                    college_name=college.name,
                    college_code=college.college_code,
                    temporary_password=generated_pw,
                )
            )
        return college

    @transaction.atomic
    def update(self, instance, validated_data):
        create_spoc = validated_data.pop("create_spoc_login", False)
        generated_pw = None
        if create_spoc and not validated_data.get("faculty_user") and not instance.faculty_user:
            spoc_user, generated_pw = self._provision_spoc_user(validated_data, instance=instance)
            validated_data["faculty_user"] = spoc_user

        college = super().update(instance, validated_data)
        if generated_pw:
            college._generated_spoc_password = generated_pw
        return college


class CollegeMoUSerializer(serializers.ModelSerializer):
    college_name = serializers.CharField(source="college.name", read_only=True)
    college_code = serializers.CharField(source="college.college_code", read_only=True)
    created_by_email = serializers.EmailField(source="created_by.email", read_only=True)
    is_currently_valid = serializers.BooleanField(read_only=True)

    class Meta:
        model = CollegeMoU
        fields = [
            "id",
            "college",
            "college_code",
            "college_name",
            "mou_number",
            "title",
            "scope_areas",
            "signed_date",
            "valid_from",
            "valid_until",
            "status",
            "is_currently_valid",
            "mou_document",
            "terms_summary",
            "created_by",
            "created_by_email",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "mou_number", "created_by", "created_at", "updated_at"]

    def validate_scope_areas(self, value):
        if value in (None, ""):
            return []
        if not isinstance(value, list):
            raise serializers.ValidationError("scope_areas must be a list of collaboration areas.")
        normalized = [str(item).strip().upper() for item in value if str(item).strip()]
        invalid = [item for item in normalized if item not in ALLOWED_SCOPE_AREAS]
        if invalid:
            raise serializers.ValidationError(
                f"Invalid scope_areas: {invalid}. Allowed values: {sorted(ALLOWED_SCOPE_AREAS)}."
            )
        return normalized

    def validate_mou_document(self, file_obj):
        if not file_obj:
            return file_obj
        ext = os.path.splitext(file_obj.name)[1].lower()
        if ext not in ALLOWED_MOU_EXTENSIONS:
            raise serializers.ValidationError(
                f"Unsupported file format '{ext}'. Allowed: {', '.join(sorted(ALLOWED_MOU_EXTENSIONS))}."
            )
        if file_obj.size > MAX_MOU_FILE_SIZE_BYTES:
            raise serializers.ValidationError("MoU document size cannot exceed 10 MB.")
        return file_obj

    def validate(self, attrs):
        valid_from = attrs.get("valid_from", getattr(self.instance, "valid_from", None))
        valid_until = attrs.get("valid_until", getattr(self.instance, "valid_until", None))
        if valid_from and valid_until and valid_until < valid_from:
            raise serializers.ValidationError(
                {"valid_until": "Valid until date cannot be earlier than valid from date."}
            )
        return attrs
