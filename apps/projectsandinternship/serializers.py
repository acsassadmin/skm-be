import json

from accounts.serializers import UserSerializer
from django.db import transaction
from django.utils import timezone
from rest_framework import serializers
from accounts.models import *
from .models import *
import re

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
            raise serializers.ValidationError(
                "A department with this name already exists."
            )
        return name

    def validate_code(self, value):
        if not value:
            return value
        code = value.strip().upper()
        qs = Department.objects.filter(code__iexact=code)
        if self.instance:
            qs = qs.exclude(pk=self.instance.pk)
        if qs.exists():
            raise serializers.ValidationError(
                "A department with this code already exists."
            )
        return code


class ProjectComponentSerializer(serializers.ModelSerializer):
    total_cost = serializers.DecimalField(
        max_digits=10, decimal_places=2, read_only=True
    )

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
            "project_cost",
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
        read_only_fields = [
            "id",
            "slug",
            "average_rating",
            "review_count",
            "created_at",
            "updated_at",
        ]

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
            raise serializers.ValidationError(
                "A project with this project_code already exists."
            )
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


class ProjectOrderSerializer(serializers.ModelSerializer):
    """Read serializer returning full project order, student, mentor, and payment details."""

    project_title = serializers.CharField(source="project.title", read_only=True)
    catalog_project_code = serializers.CharField(
        source="project.project_code", read_only=True
    )
    student_name = serializers.SerializerMethodField()
    student_email = serializers.SerializerMethodField()
    student_phone = serializers.SerializerMethodField()
    college_name = serializers.SerializerMethodField()
    course = serializers.SerializerMethodField()
    year_of_completion = serializers.SerializerMethodField()
    mentor_name = serializers.CharField(
        source="assigned_mentor.name", read_only=True, default=None
    )
    mentor_designation = serializers.CharField(
        source="assigned_mentor.designation", read_only=True, default=None
    )
    reviewed_by_name = serializers.CharField(
        source="reviewed_by.full_name", read_only=True, default=None
    )
    balance_amount = serializers.DecimalField(
        max_digits=10, decimal_places=2, read_only=True
    )
    is_fully_paid = serializers.BooleanField(read_only=True)
    payment = serializers.SerializerMethodField()

    class Meta:
        model = ProjectOrders
        fields = [
            "id",
            "project_code",
            "project",
            "project_title",
            "catalog_project_code",
            "student",
            "student_name",
            "student_email",
            "student_phone",
            "college_name",
            "course",
            "year_of_completion",
            "message",
            "preferred_start_date",
            "enquiry_status",
            "rejection_reason",
            "reviewed_by",
            "reviewed_by_name",
            "reviewed_at",
            "assigned_mentor",
            "mentor_name",
            "mentor_designation",
            "total_budget",
            "amount_paid",
            "balance_amount",
            "is_fully_paid",
            "progress_status",
            "delivered_at",
            "admin_notes",
            "payment",
            "created_at",
            "updated_at",
        ]
        read_only_fields = fields

    def _get_payment_order(self, obj):
        orders = list(obj.payment_orders.all())
        if not orders:
            return None
        return max(orders, key=lambda order: (order.created_at, order.id))

    def _get_buyer_user(self, obj):
        if obj.student_id:
            return obj.student.user
        order = self._get_payment_order(obj)
        return order.user if order else None

    def get_student_name(self, obj):
        user = self._get_buyer_user(obj)
        if not user:
            return ""
        return user.full_name or user.email or user.username

    def get_student_email(self, obj):
        user = self._get_buyer_user(obj)
        return user.email if user else ""

    def get_student_phone(self, obj):
        user = self._get_buyer_user(obj)
        return user.phone if user else ""

    def get_college_name(self, obj):
        return obj.student.college_name if obj.student_id else ""

    def get_course(self, obj):
        return obj.student.course if obj.student_id else ""

    def get_year_of_completion(self, obj):
        return obj.student.year_of_completion if obj.student_id else None

    def get_payment(self, obj):
        order = self._get_payment_order(obj)
        if not order:
            return None

        transactions = list(order.transactions.all())
        txn = (
            max(transactions, key=lambda item: (item.created_at, item.id))
            if transactions
            else None
        )

        screenshot_url = ""
        if txn and txn.payment_screenshot:
            try:
                screenshot_url = (
                    self.context["request"].build_absolute_uri(txn.payment_screenshot.url)
                    if self.context.get("request")
                    else txn.payment_screenshot.url
                )
            except (KeyError, ValueError):
                screenshot_url = txn.payment_screenshot.url

        transaction_data = None
        if txn:
            transaction_data = {
                "id": txn.id,
                "transaction_number": txn.transaction_number,
                "gateway": txn.gateway,
                "status": txn.status,
                "amount": str(txn.amount),
                "utr_number": txn.utr_number,
                "payer_upi_or_mobile": txn.payer_upi_or_mobile,
                "payment_screenshot": screenshot_url,
                "verified_by_email": (
                    txn.verified_by.email if txn.verified_by_id else ""
                ),
                "verified_at": (
                    txn.verified_at.isoformat() if txn.verified_at else None
                ),
                "admin_remarks": txn.admin_remarks,
                "created_at": txn.created_at.isoformat() if txn.created_at else None,
                "updated_at": txn.updated_at.isoformat() if txn.updated_at else None,
            }

        return {
            "order_id": order.id,
            "order_number": order.order_number,
            "order_status": order.status,
            "payment_status": order.payment_status,
            "amount": str(order.total_amount),
            "transaction": transaction_data,
        }


class StudentProjectOrderCreateSerializer(serializers.ModelSerializer):
    """Used by logged-in students when submitting a new project enquiry/order."""

    class Meta:
        model = ProjectOrders
        fields = [
            "project",
            "message",
            "preferred_start_date",
        ]

    def validate(self, attrs):
        request = self.context.get("request")
        student = getattr(request.user, "student_profile", None)
        if not student:
            raise serializers.ValidationError(
                "Please complete your student profile before applying for a project."
            )

        project = attrs["project"]
        if not project.is_active:
            raise serializers.ValidationError(
                {
                    "project": "This project is currently inactive and not accepting enquiries."
                }
            )

        already_active = ProjectOrders.objects.filter(
            project=project,
            student=student,
            enquiry_status__in=[
                ProjectOrders.EnquiryStatus.PENDING,
                ProjectOrders.EnquiryStatus.ACCEPTED,
            ],
        ).exists()
        if already_active:
            raise serializers.ValidationError(
                "You already have a pending or accepted enquiry for this project."
            )

        attrs["student"] = student
        return attrs


class AdminProjectOrderUpdateSerializer(serializers.ModelSerializer):
    """Used by admins to accept/reject enquiries, assign a mentor, update budget/payments, and track progress."""

    class Meta:
        model = ProjectOrders
        fields = [
            "enquiry_status",
            "rejection_reason",
            "assigned_mentor",
            "total_budget",
            "amount_paid",
            "progress_status",
            "admin_notes",
        ]

    def validate(self, attrs):
        instance = self.instance
        new_status = attrs.get("enquiry_status", instance.enquiry_status)
        rejection_reason = attrs.get("rejection_reason", instance.rejection_reason)
        progress_status = attrs.get("progress_status", instance.progress_status)
        total_budget = attrs.get("total_budget", instance.total_budget)
        amount_paid = attrs.get("amount_paid", instance.amount_paid)

        # Require rejection reason when rejecting
        if new_status == ProjectOrders.EnquiryStatus.REJECTED and not rejection_reason:
            raise serializers.ValidationError(
                {
                    "rejection_reason": "Please provide a reason when rejecting this enquiry."
                }
            )

        # Prevent assigning mentor or updating progress if enquiry is not accepted
        if new_status != ProjectOrders.EnquiryStatus.ACCEPTED:
            if "assigned_mentor" in attrs and attrs["assigned_mentor"] is not None:
                raise serializers.ValidationError(
                    {"assigned_mentor": "Accept the enquiry before assigning a mentor."}
                )
            if (
                "progress_status" in attrs
                and progress_status != ProjectOrders.ProgressStatus.NOT_STARTED
            ):
                raise serializers.ValidationError(
                    {
                        "progress_status": "Project progress can only be updated after acceptance."
                    }
                )

        if total_budget < 0 or amount_paid < 0:
            raise serializers.ValidationError(
                "Budget and paid amounts cannot be negative."
            )

        if amount_paid > total_budget:
            raise serializers.ValidationError(
                {"amount_paid": "Amount paid cannot exceed the total project budget."}
            )

        return attrs

    def update(self, instance, validated_data):
        request = self.context.get("request")
        new_status = validated_data.get("enquiry_status")

        if new_status and new_status != instance.enquiry_status:
            instance.reviewed_by = request.user
            instance.reviewed_at = timezone.now()
            if new_status == ProjectOrders.EnquiryStatus.ACCEPTED:
                instance.rejection_reason = ""

        return super().update(instance, validated_data)


class InternshipProgramSerializer(serializers.ModelSerializer):
    internship_type_name = serializers.CharField(
        source="internship_type.name", read_only=True, default=None
    )
    internship_type_code = serializers.CharField(
        source="internship_type.code", read_only=True, default=None
    )

    class Meta:
        model = InternshipProgram
        fields = [
            "id",
            "title",
            "department",
            "internship_type",
            "internship_type_name",
            "internship_type_code",
            "description",
            "default_duration_days",
            "fee",
            "is_active",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "created_at", "updated_at"]

class InternshipTypeSerializer(serializers.ModelSerializer):
    class Meta:
        model = InternshipType
        fields = [
            "id",
            "name",
            "code",
            "description",
            "is_paid_by_student",
            "is_active",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "created_at", "updated_at"]

    def validate(self, attrs):
        name = attrs.get("name", getattr(self.instance, "name", ""))
        raw_code = attrs.get("code")
        generated_code = (
            raw_code.strip().replace("-", "_").upper()[:50]
            if raw_code
            else slugify(name).replace("-", "_").upper()[:50]
        )
        if not generated_code:
            raise serializers.ValidationError(
                {"name": "Unable to generate a valid code from name."}
            )

        qs = InternshipType.objects.filter(code=generated_code)
        if self.instance:
            qs = qs.exclude(pk=self.instance.pk)
        if qs.exists():
            raise serializers.ValidationError(
                {"code": f"Internship type '{generated_code}' already exists."}
            )

        attrs["code"] = generated_code
        return attrs
AADHAAR_REGEX = r"^[2-9]{1}[0-9]{11}$"
class InternshipRegistrationSerializer(serializers.ModelSerializer):
    user_details = UserSerializer(source="user", read_only=True)
    program_details = InternshipProgramSerializer(source="program", read_only=True)
    internship_type_details = InternshipTypeSerializer(
        source="internship_type", read_only=True
    )
    mentor_name = serializers.CharField(
        source="assigned_mentor.name", read_only=True, default=None
    )
    mentor_specialization = serializers.CharField(
        source="assigned_mentor.specialization", read_only=True, default=None
    )
    otp_code = serializers.CharField(
        write_only=True, max_length=6, required=False, allow_blank=True
    )

    class Meta:
        model = InternshipRegistration
        fields = [
            "id",
            "registration_id",
            "application_number",
            "user",
            "user_details",
            "assigned_mentor",
            "mentor_name",
            "mentor_specialization",
            "applicant_type",
            "internship_type",
            "internship_type_details",
            "otp_code",
            "is_email_otp_verified",
            "current_year",
            "current_semester",
            "noc_document",
            "bonafide_document",
            "employment_status",
            "graduation_document",
            "id_proof",
            "aadhaar_number",
            "aadhaar_document",
            "program",
            "program_details",
            "custom_domain",
            "mode",
            "batch_preference",
            "duration_days",
            "preferred_start_date",
            "actual_start_date",
            "actual_end_date",
            "status",
            "admin_remarks",
            "created_at",
            "updated_at",
        ]
        read_only_fields = [
            "id",
            "registration_id",
            "application_number",
            "user",
            "assigned_mentor",
            "is_email_otp_verified",
            "actual_start_date",
            "actual_end_date",
            "status",
            "admin_remarks",
            "created_at",
            "updated_at",
        ]

    def _validate_document(self, file, field_label="Document", max_mb=5):
        if not file:
            return file
        allowed_extensions = [".pdf", ".jpg", ".jpeg", ".png"]
        if not any(file.name.lower().endswith(ext) for ext in allowed_extensions):
            raise serializers.ValidationError(
                f"{field_label} must be a PDF, JPG, JPEG, or PNG file."
            )
        if file.size > max_mb * 1024 * 1024:
            raise serializers.ValidationError(
                f"{field_label} file size must be under {max_mb}MB."
            )
        return file

    def validate_id_proof(self, file):
        return self._validate_document(file, field_label="ID Proof", max_mb=5)

    def validate_noc_document(self, file):
        return self._validate_document(file, field_label="NOC Document", max_mb=5)

    def validate_bonafide_document(self, file):
        return self._validate_document(
            file, field_label="Bonafide Certificate", max_mb=5
        )

    def validate_aadhaar_document(self, file):
        return self._validate_document(file, field_label="Aadhaar Document", max_mb=5)

    def validate_aadhaar_number(self, value):
        if not value:
            return ""
        cleaned = value.strip().replace(" ", "")
        if not re.match(AADHAAR_REGEX, cleaned):
            raise serializers.ValidationError("Enter a valid 12-digit Aadhaar number.")
        return cleaned

    def validate_graduation_document(self, file):
        return self._validate_document(
            file, field_label="Graduation Document", max_mb=5
        )

    def validate(self, attrs):
        request = self.context.get("request")
        user = getattr(request, "user", None)

        # 1. Ensure the logged-in user has completed their StudentProfile
        if user and user.is_authenticated and not hasattr(user, "student_profile"):
            raise serializers.ValidationError(
                {
                    "detail": "Please complete your Student/Academic profile before applying for an internship."
                }
            )

        # 2. Ensure either a predefined program OR a custom domain is provided
        program = attrs.get("program", getattr(self.instance, "program", None))
        custom_domain = attrs.get(
            "custom_domain", getattr(self.instance, "custom_domain", "")
        ).strip()
        if not program and not custom_domain:
            raise serializers.ValidationError(
                {
                    "program": "Please select an internship program or enter a custom domain."
                }
            )

        # Prevent a user from registering for the same internship program more than once
        if program and user and user.is_authenticated:
            duplicate_qs = InternshipRegistration.objects.filter(
                user=user, program=program
            )
            if self.instance is not None:
                duplicate_qs = duplicate_qs.exclude(pk=self.instance.pk)
            if duplicate_qs.exists():
                raise serializers.ValidationError(
                    {
                        "program": "You have already registered for this internship program."
                    }
                )

        # 3. Resolve dynamic internship_type (from payload or inherited from selected program)
        internship_type = attrs.get(
            "internship_type", getattr(self.instance, "internship_type", None)
        )
        if not internship_type and program and program.internship_type:
            internship_type = program.internship_type
            attrs["internship_type"] = internship_type

        if not internship_type:
            raise serializers.ValidationError(
                {"internship_type": "Please select a valid internship type."}
            )
        if not internship_type.is_active:
            raise serializers.ValidationError(
                {"internship_type": "Selected internship type is currently inactive."}
            )

        # 4. Conditional validation based on Applicant Type (STUDENT vs GRADUATE)
        applicant_type = attrs.get(
            "applicant_type",
            getattr(
                self.instance,
                "applicant_type",
                InternshipRegistration.ApplicantType.STUDENT,
            ),
        )

        if applicant_type == InternshipRegistration.ApplicantType.STUDENT:
            errors = {}
            if not attrs.get(
                "current_year", getattr(self.instance, "current_year", None)
            ):
                errors["current_year"] = (
                    "Current year of study is required for current students."
                )
            if not attrs.get(
                "current_semester", getattr(self.instance, "current_semester", None)
            ):
                errors["current_semester"] = (
                    "Current semester is required for current students."
                )
            if errors:
                raise serializers.ValidationError(errors)

        elif applicant_type == InternshipRegistration.ApplicantType.GRADUATE:
            errors = {}
            if not attrs.get(
                "employment_status", getattr(self.instance, "employment_status", "")
            ):
                errors["employment_status"] = (
                    "Current employment status is required for passed-out candidates."
                )
            if not attrs.get(
                "graduation_document",
                getattr(self.instance, "graduation_document", None),
            ):
                errors["graduation_document"] = (
                    "Provisional certificate, degree, or final marksheet is required for passed-out candidates."
                )
            if errors:
                raise serializers.ValidationError(errors)

        # 5. Require Aadhaar (number or uploaded copy)
        aadhaar_num = attrs.get(
            "aadhaar_number", getattr(self.instance, "aadhaar_number", "")
        )
        aadhaar_doc = attrs.get(
            "aadhaar_document", getattr(self.instance, "aadhaar_document", None)
        )
        if not aadhaar_num and not aadhaar_doc:
            raise serializers.ValidationError(
                {
                    "aadhaar_number": "Please provide your 12-digit Aadhaar number or upload your Aadhaar copy."
                }
            )

        # 6. Verify Email OTP on new registration (POST)
        if self.instance is None:
            otp_code = attrs.pop("otp_code", "").strip()
            if not otp_code:
                raise serializers.ValidationError(
                    {"otp_code": "Email verification OTP is required."}
                )
            if not user or not user.is_authenticated:
                raise serializers.ValidationError({"detail": "Authentication required."})

            otp_obj = (
                OTPVerification.objects.filter(
                    target__iexact=user.email,
                    channel=OTPVerification.Channel.EMAIL,
                    purpose=OTPVerification.Purpose.INTERNSHIP,
                    otp_code=otp_code,
                    is_used=False,
                )
                .order_by("-created_at")
                .first()
            )
            if not otp_obj or not otp_obj.is_valid():
                raise serializers.ValidationError(
                    {"otp_code": "Invalid or expired email verification OTP."}
                )

            OTPVerification.objects.filter(
                target__iexact=user.email,
                purpose=OTPVerification.Purpose.INTERNSHIP,
            ).delete()
            attrs["is_email_otp_verified"] = True
        else:
            attrs.pop("otp_code", None)

        return attrs


class InternshipAdminActionSerializer(serializers.ModelSerializer):
    """Used by Admin/Faculty to approve/reject registrations, assign mentors, and set dates."""

    class Meta:
        model = InternshipRegistration
        fields = [
            "assigned_mentor",
            "status",
            "actual_start_date",
            "actual_end_date",
            "admin_remarks",
        ]

    def validate(self, attrs):
        status = attrs.get("status", getattr(self.instance, "status", None))
        assigned_mentor = attrs.get(
            "assigned_mentor", getattr(self.instance, "assigned_mentor", None)
        )

        if (
            status == InternshipRegistration.ApplicationStatus.APPROVED
            and not assigned_mentor
        ):
            raise serializers.ValidationError(
                {
                    "assigned_mentor": "A faculty mentor must be assigned before approving the internship."
                }
            )
        return attrs


class InternshipAttendanceSerializer(serializers.ModelSerializer):
    application_number = serializers.CharField(
        source="registration.application_number", read_only=True
    )
    student_name = serializers.CharField(source="user.full_name", read_only=True)
    student_email = serializers.EmailField(source="user.email", read_only=True)
    program_title = serializers.SerializerMethodField(read_only=True)
    marked_by_name = serializers.CharField(
        source="marked_by.full_name", read_only=True, default=None
    )

    class Meta:
        model = InternshipAttendance
        fields = [
            "id",
            "registration",
            "application_number",
            "user",
            "student_name",
            "student_email",
            "program_title",
            "day_number",
            "date",
            "status",
            "remarks",
            "marked_by",
            "marked_by_name",
            "marked_at",
            "updated_at",
        ]
        read_only_fields = [
            "id",
            "registration",
            "user",
            "day_number",
            "date",
            "marked_by",
            "marked_at",
            "updated_at",
        ]

    def get_program_title(self, obj):
        return (
            obj.registration.program.title
            if obj.registration.program
            else obj.registration.custom_domain
        )


class MarkAttendanceSerializer(serializers.Serializer):
    """Used by Mentor or Admin to mark single or bulk attendance records."""

    attendance_id = serializers.IntegerField()
    status = serializers.ChoiceField(
        choices=InternshipAttendance.AttendanceStatus.choices
    )
    remarks = serializers.CharField(required=False, allow_blank=True, default="")


class InternshipCertificateSerializer(serializers.ModelSerializer):
    user_id = serializers.IntegerField(source="user.id", read_only=True)
    student_id = serializers.IntegerField(
        source="student.id", read_only=True, default=None
    )
    student_name = serializers.CharField(source="user.full_name", read_only=True)
    student_email = serializers.EmailField(source="user.email", read_only=True)
    student_photo = serializers.ImageField(source="user.photo", read_only=True)
    college_name = serializers.CharField(
        source="student.college_name", read_only=True, default=""
    )
    application_number = serializers.CharField(
        source="registration.application_number", read_only=True
    )
    program_title = serializers.SerializerMethodField(read_only=True)
    duration_days = serializers.IntegerField(
        source="registration.duration_days", read_only=True
    )
    mentor_name = serializers.CharField(
        source="registration.assigned_mentor.name", read_only=True, default=None
    )
    verification_url = serializers.SerializerMethodField(read_only=True)

    class Meta:
        model = InternshipCertificate
        fields = [
            "id",
            "registration",
            "application_number",
            "user_id",
            "student_id",
            "student_name",
            "student_email",
            "student_photo",
            "college_name",
            "certificate_number",
            "verification_token",
            "verification_url",
            "program_title",
            "duration_days",
            "mentor_name",
            "issued_date",
            "qr_code",
            "certificate_pdf",
            "activity_video_url",
            "activity_video_file",
            "is_revoked",
            "remarks",
            "created_at",
        ]

        read_only_fields = [
            "id",
            "application_number",
            "user_id",
            "student_id",
            "student_name",
            "student_email",
            "student_photo",
            "college_name",
            "certificate_number",
            "verification_token",
            "verification_url",
            "program_title",
            "duration_days",
            "mentor_name",
            "issued_date",
            "qr_code",
            "certificate_pdf",
            "created_at",
        ]

    def validate_activity_video_file(self, value):
        if value:
            allowed_extensions = [".mp4", ".mov", ".avi", ".mkv", ".webm"]
            if not any(value.name.lower().endswith(ext) for ext in allowed_extensions):
                raise serializers.ValidationError(
                    "Unsupported video format. Allowed formats: MP4, MOV, AVI, MKV, WEBM."
                )
        return value

    def validate(self, attrs):
        video_url = attrs.get("activity_video_url")
        video_file = attrs.get("activity_video_file")

        if video_url and video_file:
            raise serializers.ValidationError(
                "Please provide either an activity video URL or upload a video file, not both."
            )
        return attrs

    def update(self, instance, validated_data):
        # Clear the opposite field if admin switches between file upload and URL
        if validated_data.get("activity_video_file"):
            instance.activity_video_url = ""
        elif validated_data.get("activity_video_url"):
            instance.activity_video_file = None

        return super().update(instance, validated_data)

    def get_program_title(self, obj):
        return (
            obj.registration.program.title
            if obj.registration.program
            else obj.registration.custom_domain
        )

    def get_verification_url(self, obj):
        request = self.context.get("request")
        base_url = request.build_absolute_uri("/").rstrip("/") if request else ""
        return obj.get_verification_url(base_url=base_url)
class InternshipDailyReportSerializer(serializers.ModelSerializer):
    application_number = serializers.CharField(
        source="registration.application_number", read_only=True
    )
    student_name = serializers.CharField(source="user.full_name", read_only=True)
    student_email = serializers.EmailField(source="user.email", read_only=True)
    program_title = serializers.SerializerMethodField(read_only=True)
    mentor_name = serializers.CharField(
        source="registration.assigned_mentor.name", read_only=True, default=None
    )
    reviewed_by_name = serializers.CharField(
        source="reviewed_by.full_name", read_only=True, default=None
    )

    class Meta:
        model = InternshipDailyReport
        fields = [
            "id",
            "registration",
            "application_number",
            "user",
            "student_name",
            "student_email",
            "program_title",
            "mentor_name",
            "attendance",
            "day_number",
            "report_date",
            "check_in_time",
            "check_out_time",
            "total_hours",
            "daily_target",
            "work_summary",
            "issues_or_blockers",
            "proof_attachment",
            "review_status",
            "supervisor_remarks",
            "supervisor_rating",
            "reviewed_by",
            "reviewed_by_name",
            "reviewed_at",
            "created_at",
            "updated_at",
        ]
        read_only_fields = [
            "id",
            "user",
            "attendance",
            "total_hours",
            "review_status",
            "supervisor_remarks",
            "supervisor_rating",
            "reviewed_by",
            "reviewed_at",
            "created_at",
            "updated_at",
        ]

    def get_program_title(self, obj):
        return (
            obj.registration.program.title
            if obj.registration.program
            else obj.registration.custom_domain
        )

    def validate(self, attrs):
        request = self.context.get("request")
        registration = attrs.get(
            "registration", getattr(self.instance, "registration", None)
        )
        report_date = attrs.get(
            "report_date", getattr(self.instance, "report_date", None)
        )
        check_in = attrs.get(
            "check_in_time", getattr(self.instance, "check_in_time", None)
        )
        check_out = attrs.get(
            "check_out_time", getattr(self.instance, "check_out_time", None)
        )

        if not registration:
            raise serializers.ValidationError(
                {"registration": "Internship registration is required."}
            )

        # Ensure the intern owns this registration (unless admin)
        if request and not (
            request.user.is_superuser or request.user.has_role("ADMIN")
        ):
            if registration.user_id != request.user.id:
                raise serializers.ValidationError(
                    {"registration": "You can only submit daily reports for your own internship."}
                )

        if registration.status not in [
            InternshipRegistration.ApplicationStatus.APPROVED,
            InternshipRegistration.ApplicationStatus.ONGOING,
            InternshipRegistration.ApplicationStatus.COMPLETED,
        ]:
            raise serializers.ValidationError(
                {
                    "registration": "Daily reports can only be logged for approved or ongoing internships."
                }
            )

        if check_in and check_out and check_out <= check_in:
            raise serializers.ValidationError(
                {"check_out_time": "Check-out time must be later than check-in time."}
            )

        # Prevent duplicate report for the same registration + date
        qs = InternshipDailyReport.objects.filter(
            registration=registration, report_date=report_date
        )
        if self.instance:
            qs = qs.exclude(pk=self.instance.pk)
        if qs.exists():
            raise serializers.ValidationError(
                {
                    "report_date": f"A daily report for {report_date} already exists. Please update that entry instead."
                }
            )

        return attrs


class SupervisorDailyReportReviewSerializer(serializers.ModelSerializer):
    """Used by Supervisor / Assigned Mentor / Admin to sign off on a daily log."""

    class Meta:
        model = InternshipDailyReport
        fields = [
            "review_status",
            "supervisor_remarks",
            "supervisor_rating",
            "check_in_time",
            "check_out_time",
        ]

    def validate_supervisor_rating(self, value):
        if value is not None and not (1 <= value <= 5):
            raise serializers.ValidationError("Supervisor rating must be between 1 and 5.")
        return value
