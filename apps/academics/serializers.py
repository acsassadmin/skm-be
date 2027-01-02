import os
import re

from accounts.models import Role, User
from django.db import transaction
from django.utils import timezone
from rest_framework import serializers

from utils.email_service import send_spoc_welcome_email

from .models import *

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
    faculty_user_email = serializers.EmailField(
        source="faculty_user.email", read_only=True
    )
    total_mous = serializers.IntegerField(read_only=True, default=0)
    active_mous = serializers.IntegerField(read_only=True, default=0)
    create_spoc_login = serializers.BooleanField(
        default=False, write_only=True, required=False
    )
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
            raise serializers.ValidationError(
                "Assigned user must have an active FACULTY role."
            )
        return user

    def _provision_spoc_user(self, validated_data, instance=None):
        email = (
            (
                validated_data.get("coordinator_email")
                or getattr(instance, "coordinator_email", "")
            )
            .strip()
            .lower()
        )
        name = (
            validated_data.get("coordinator_name")
            or getattr(instance, "coordinator_name", "")
        ).strip()
        phone = (
            validated_data.get("coordinator_phone")
            or getattr(instance, "coordinator_phone", "")
        ).strip()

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
        if (
            create_spoc
            and not validated_data.get("faculty_user")
            and not instance.faculty_user
        ):
            spoc_user, generated_pw = self._provision_spoc_user(
                validated_data, instance=instance
            )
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
        read_only_fields = [
            "id",
            "mou_number",
            "created_by",
            "created_at",
            "updated_at",
        ]

    def validate_scope_areas(self, value):
        if value in (None, ""):
            return []
        if not isinstance(value, list):
            raise serializers.ValidationError(
                "scope_areas must be a list of collaboration areas."
            )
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
        valid_until = attrs.get(
            "valid_until", getattr(self.instance, "valid_until", None)
        )
        if valid_from and valid_until and valid_until < valid_from:
            raise serializers.ValidationError(
                {
                    "valid_until": "Valid until date cannot be earlier than valid from date."
                }
            )
        return attrs


# FDP and Guest lecture
ALLOWED_BROCHURE_EXTENSIONS = {".pdf", ".jpg", ".jpeg", ".png", ".doc", ".docx"}
MAX_BROCHURE_FILE_SIZE_BYTES = 10 * 1024 * 1024 
class AcademicEventSerializer(serializers.ModelSerializer):
    college_name = serializers.CharField(
        source="college.name", read_only=True, default=None
    )
    college_code = serializers.CharField(
        source="college.college_code", read_only=True, default=None
    )
    fund_type_display = serializers.CharField(
        source="get_fund_type_display", read_only=True
    )
    registered_count = serializers.SerializerMethodField()
    seats_remaining = serializers.SerializerMethodField()
    is_registration_open = serializers.SerializerMethodField()

    class Meta:
        model = AcademicEvent
        fields = [
            "id",
            "event_code",
            "title",
            "event_type",
            "fund_type",
            "fund_type_display",
            "department",
            "description",
            "speaker_name",
            "speaker_designation",
            "speaker_organization",
            "mode",
            "venue_or_meeting_link",
            "start_datetime",
            "end_datetime",
            "registration_deadline",
            "max_participants",
            "registered_count",
            "seats_remaining",
            "is_registration_open",
            "college",
            "college_name",
            "college_code",
            "banner_image",
            "brochure",
            "status",
            "is_active",
            "created_by",
            "created_at",
            "updated_at",
        ]
        read_only_fields = [
            "id",
            "event_code",
            "registered_count",
            "seats_remaining",
            "is_registration_open",
            "created_by",
            "created_at",
            "updated_at",
        ]

    def validate_brochure(self, file_obj):
        if not file_obj:
            return file_obj
        ext = os.path.splitext(file_obj.name)[1].lower()
        if ext not in ALLOWED_BROCHURE_EXTENSIONS:
            raise serializers.ValidationError(
                f"Unsupported file format '{ext}'. Allowed: {', '.join(sorted(ALLOWED_BROCHURE_EXTENSIONS))}."
            )
        if file_obj.size > MAX_BROCHURE_FILE_SIZE_BYTES:
            raise serializers.ValidationError("Brochure size cannot exceed 10 MB.")
        return file_obj

    def get_registered_count(self, obj):
        # Uses annotated count if provided by view queryset, otherwise queries active registrations
        if hasattr(obj, "active_registrations_count"):
            return obj.active_registrations_count
        return obj.registrations.exclude(
            status=AcademicEventRegistration.RegistrationStatus.CANCELLED
        ).count()

    def get_seats_remaining(self, obj):
        remaining = obj.max_participants - self.get_registered_count(obj)
        return max(remaining, 0)

    def get_is_registration_open(self, obj):
        if not obj.is_active or obj.status != AcademicEvent.EventStatus.UPCOMING:
            return False
        now = timezone.now()
        deadline = obj.registration_deadline or obj.start_datetime
        if deadline and now > deadline:
            return False
        return self.get_seats_remaining(obj) > 0

    def validate(self, attrs):
        start_dt = attrs.get(
            "start_datetime", getattr(self.instance, "start_datetime", None)
        )
        end_dt = attrs.get("end_datetime", getattr(self.instance, "end_datetime", None))
        deadline = attrs.get(
            "registration_deadline",
            getattr(self.instance, "registration_deadline", None),
        )

        if start_dt and end_dt and end_dt < start_dt:
            raise serializers.ValidationError(
                {
                    "end_datetime": "End date/time cannot be earlier than start date/time."
                }
            )
        if deadline and start_dt and deadline > start_dt:
            raise serializers.ValidationError(
                {
                    "registration_deadline": "Registration deadline cannot be after event start time."
                }
            )
        return attrs


class AcademicEventRegistrationSerializer(serializers.ModelSerializer):
    event_code = serializers.CharField(source="event.event_code", read_only=True)
    event_title = serializers.CharField(source="event.title", read_only=True)
    event_type = serializers.CharField(source="event.event_type", read_only=True)
    event_start_datetime = serializers.DateTimeField(
        source="event.start_datetime", read_only=True
    )

    class Meta:
        model = AcademicEventRegistration
        fields = [
            "id",
            "registration_code",
            "event",
            "event_code",
            "event_title",
            "event_type",
            "event_start_datetime",
            "user",
            "participant_name",
            "participant_email",
            "participant_phone",
            "participant_type",
            "college_name",
            "department",
            "designation_or_roll_no",
            "university_roll_no",
            "status",
            "registered_at",
            "updated_at",
        ]
        read_only_fields = [
            "id",
            "registration_code",
            "user",
            "status",
            "registered_at",
            "updated_at",
        ]

    def validate_participant_email(self, value):
        return value.strip().lower()

    def validate(self, attrs):
        event = attrs.get("event")
        email = attrs.get("participant_email", "").strip().lower()

        if not self.instance and event:
            if (
                not event.is_active
                or event.status != AcademicEvent.EventStatus.UPCOMING
            ):
                raise serializers.ValidationError(
                    {"event": "Registrations are closed for this event."}
                )

            now = timezone.now()
            deadline = event.registration_deadline or event.start_datetime
            if deadline and now > deadline:
                raise serializers.ValidationError(
                    {"event": "The registration deadline for this event has passed."}
                )

            active_count = event.registrations.exclude(
                status=AcademicEventRegistration.RegistrationStatus.CANCELLED
            ).count()
            if active_count >= event.max_participants:
                raise serializers.ValidationError(
                    {"event": "This event has reached maximum participant capacity."}
                )

            if AcademicEventRegistration.objects.filter(
                event=event, participant_email__iexact=email
            ).exists():
                raise serializers.ValidationError(
                    {
                        "participant_email": "This email is already registered for this event."
                    }
                )

        return attrs


class GovtTrainingProgrammeSerializer(serializers.ModelSerializer):
    is_deadline_passed = serializers.SerializerMethodField()

    class Meta:
        model = GovtTrainingProgramme
        fields = [
            "id",
            "programme_code",
            "title",
            "scheme_category",
            "organizing_body",
            "department_or_domain",
            "summary",
            "eligibility_criteria",
            "benefits_and_certification",
            "mode",
            "venue_or_location",
            "duration_text",
            "is_free_of_cost",
            "fee_details",
            "application_deadline",
            "is_deadline_passed",
            "start_date",
            "end_date",
            "official_portal_url",
            "brochure_pdf",
            "skm_contact_person",
            "skm_contact_phone",
            "status",
            "is_featured",
            "is_active",
            "created_by",
            "created_at",
            "updated_at",
        ]
        read_only_fields = [
            "id",
            "programme_code",
            "is_deadline_passed",
            "created_by",
            "created_at",
            "updated_at",
        ]

    def get_is_deadline_passed(self, obj):
        if not obj.application_deadline:
            return False
        return datetime.date.today() > obj.application_deadline

    def validate(self, attrs):
        start_date = attrs.get("start_date", getattr(self.instance, "start_date", None))
        end_date = attrs.get("end_date", getattr(self.instance, "end_date", None))
        if start_date and end_date and end_date < start_date:
            raise serializers.ValidationError(
                {"end_date": "End date cannot be earlier than start date."}
            )
        return attrs


class CampusEventRequestSerializer(serializers.ModelSerializer):
    linked_event_code = serializers.CharField(
        source="linked_event.event_code", read_only=True, default=None
    )

    class Meta:
        model = CampusEventRequest
        fields = [
            "id",
            "request_code",
            "college",
            "requested_by",
            "college_name",
            "contact_person_name",
            "contact_email",
            "contact_phone",
            "event_type",
            "proposed_topic",
            "department",
            "target_audience",
            "expected_participants",
            "preferred_date",
            "mode",
            "remarks",
            "status",
            "admin_remarks",
            "linked_event",
            "linked_event_code",
            "created_at",
            "updated_at",
        ]
        read_only_fields = [
            "id",
            "request_code",
            "requested_by",
            "status",
            "admin_remarks",
            "linked_event",
            "linked_event_code",
            "created_at",
            "updated_at",
        ]

    def validate_contact_email(self, value):
        return value.strip().lower()

    def validate_expected_participants(self, value):
        if value < 1:

            raise serializers.ValidationError(
                "Expected participants must be at least 1."
            )

        return value

class CampusEventRequestReviewSerializer(serializers.Serializer):
    """Used by Admin to approve, schedule, or reject a college's campus event request."""

    status = serializers.ChoiceField(
        choices=CampusEventRequest.RequestStatus.choices,
        required=True,
    )
    admin_remarks = serializers.CharField(required=False, allow_blank=True, default="")
    linked_event = serializers.PrimaryKeyRelatedField(
        queryset=AcademicEvent.objects.all(),
        required=False,
        allow_null=True,
    )



class JournalPublicationSerializer(serializers.ModelSerializer):
    submitted_by_email = serializers.EmailField(source="submitted_by.email", read_only=True)
    reviewed_by_email = serializers.EmailField(source="reviewed_by.email", read_only=True, default=None)

    class Meta:
        model = JournalPublication
        fields = "__all__"
        read_only_fields = [
            "submitted_by",
            "status",
            "admin_remarks",
            "reviewed_by",
            "reviewed_at",
            "created_at",
            "updated_at",
        ]


class AdminJournalApprovalSerializer(serializers.Serializer):
    status = serializers.ChoiceField(
        choices=[
            JournalPublication.Status.APPROVED,
            JournalPublication.Status.REJECTED,
            JournalPublication.Status.PENDING,
        ]
    )
    admin_remarks = serializers.CharField(required=False, allow_blank=True, default="")


class UserPublicationRestrictionSerializer(serializers.ModelSerializer):
    user_email = serializers.EmailField(source="user.email", read_only=True)

    class Meta:
        model = UserPublicationRestriction
        fields = ["id", "user", "user_email", "is_restricted", "reason", "updated_at"]
        read_only_fields = ["updated_at"]
        
class TenderSerializer(serializers.ModelSerializer):
    status_display = serializers.CharField(source="get_status_display", read_only=True)

    class Meta:
        model = Tender
        fields = [
            "id",
            "tender_number",
            "title",
            "issuing_authority",
            "estimated_value",
            "submission_deadline",
            "status",
            "status_display",
            "document",
            "description",
            "is_active",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "created_at", "updated_at"]

class AcademicEventCertificateSerializer(serializers.ModelSerializer):
    participant_name = serializers.CharField(
        source="registration.participant_name", read_only=True
    )
    participant_email = serializers.EmailField(
        source="registration.participant_email", read_only=True
    )
    participant_type = serializers.CharField(
        source="registration.participant_type", read_only=True
    )
    college_name = serializers.CharField(
        source="registration.college_name", read_only=True
    )
    department = serializers.CharField(
        source="registration.department", read_only=True
    )
    designation_or_roll_no = serializers.CharField(
        source="registration.designation_or_roll_no", read_only=True
    )
    university_roll_no = serializers.CharField(
        source="registration.university_roll_no", read_only=True, default=""
    )
    registration_code = serializers.CharField(
        source="registration.registration_code", read_only=True
    )
    participant_photo = serializers.SerializerMethodField()
    event_code = serializers.CharField(source="event.event_code", read_only=True)
    event_title = serializers.CharField(source="event.title", read_only=True)
    event_type = serializers.CharField(source="event.event_type", read_only=True)
    event_start_datetime = serializers.DateTimeField(
        source="event.start_datetime", read_only=True
    )
    event_end_datetime = serializers.DateTimeField(
        source="event.end_datetime", read_only=True
    )
    verification_url = serializers.SerializerMethodField()

    class Meta:
        model = AcademicEventCertificate
        fields = [
            "id",
            "certificate_number",
            "verification_token",
            "verification_url",
            "registration",
            "registration_code",
            "event",
            "event_code",
            "event_title",
            "event_type",
            "event_start_datetime",
            "event_end_datetime",
            "user",
            "participant_name",
            "participant_email",
            "participant_type",
            "college_name",
            "department",
            "designation_or_roll_no",
            "university_roll_no",
            "participant_photo",
            "issued_date",
            "qr_code",
            "certificate_pdf",
            "is_revoked",
            "remarks",
            "created_at",
            "updated_at",
        ]
        read_only_fields = [
            "id",
            "certificate_number",
            "verification_token",
            "verification_url",
            "event",
            "user",
            "qr_code",
            "certificate_pdf",
            "created_at",
            "updated_at",
        ]

    def get_participant_photo(self, obj):
        user = obj.user or obj.registration.user
        if user and getattr(user, "photo", None):
            request = self.context.get("request")
            return request.build_absolute_uri(user.photo.url) if request else user.photo.url
        return None

    def get_verification_url(self, obj):
        request = self.context.get("request")
        base_url = (
            request.build_absolute_uri("/").rstrip("/")
            if request
            else "http://127.0.0.1:8001"
        )
        return obj.get_verification_url(base_url=base_url)