from django.db import transaction
from django.contrib.auth.password_validation import validate_password
from django.contrib.auth import authenticate, get_user_model
from rest_framework import serializers
from rest_framework_simplejwt.tokens import RefreshToken

from .models import *

User = get_user_model()

class RoleSerializer(serializers.ModelSerializer):
    class Meta:
        model = Role
        fields = "__all__"
        read_only_fields = ["id", "created_at"]
        
    def validate(self, attrs):
        name = attrs.get("name", getattr(self.instance, "name", ""))
        raw_code = attrs.get("code")
        generated_code = (
            raw_code.strip().replace("-", "_").upper()
            if raw_code
            else slugify(name).replace("-", "_").upper()[:50]
        )
        if not generated_code:
            raise serializers.ValidationError({"name": "Unable to generate a valid role code from name."})

        qs = Role.objects.filter(code=generated_code)
        if self.instance:
            qs = qs.exclude(pk=self.instance.pk)
        if qs.exists():
            raise serializers.ValidationError({"code": f"Role with code '{generated_code}' already exists."})

        attrs["code"] = generated_code
        return attrs
    
class ModuleSerializer(serializers.ModelSerializer):
    class Meta:
        model = Module
        fields = ["id", "name", "navigate_route", "is_active"]
        read_only_fields = ["id"]


class RoleModulePermissionSerializer(serializers.ModelSerializer):
    role_name = serializers.CharField(source="role.name", read_only=True)
    role_code = serializers.CharField(source="role.code", read_only=True)
    module_name = serializers.CharField(source="module.name", read_only=True)
    navigate_route = serializers.CharField(source="module.navigate_route", read_only=True)

    class Meta:
        model = RoleModulePermission
        fields = [
            "id",
            "role",
            "role_name",
            "role_code",
            "module",
            "module_name",
            "navigate_route",
            "is_view",
            "is_upload",
            "is_update",
            "is_delete",
            "is_download",
        ]
        read_only_fields = ["id", "role_name", "role_code", "module_name", "navigate_route"]
        
class StudentProfileSerializer(serializers.ModelSerializer):
    class Meta:
        model = StudentProfile
        fields = [
            "id",
            "college_name",
            "university_name",
            "degree",
            "course",
            "year_of_completion",
            "roll_number",
            "date_of_birth",
            "gender",
            "resume",
            "skills",
            "domain_interest",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "created_at", "updated_at"]

class FacultyProfileSerializer(serializers.ModelSerializer):
    class Meta:
        model = FacultyProfile
        fields = [
            "id",
            "college_name",
            "university_name",
            "department",
            "designation",
            "employee_id",
            "highest_qualification",
            "specialization",
            "years_of_experience",
            "date_of_birth",
            "gender",
            "resume",
            "id_proof",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "created_at", "updated_at"]



class UserSerializer(serializers.ModelSerializer):
    role_details = RoleSerializer(source="roles", many=True, read_only=True)
    student_profile = StudentProfileSerializer(read_only=True)
    faculty_profile = FacultyProfileSerializer(read_only=True)

    class Meta:
        model = User
        fields = [
            "id",
            "email",
            "username",
            "full_name",
            "phone",
            "photo",
            "roles",
            "role_details",
            "is_email_verified",
            "is_phone_verified",
            "is_approved",
            "is_active",
            "is_superuser",
            "date_joined",
            "student_profile",
            "faculty_profile",
        ]
        read_only_fields = ["id", "date_joined", "is_email_verified", "is_phone_verified"]



class RegisterSerializer(serializers.ModelSerializer):
    password = serializers.CharField(write_only=True, min_length=8)
    role_code = serializers.CharField(write_only=True, required=False, default="CUSTOMER")
    username = serializers.CharField(required=False, allow_blank=True)

    # Address / Dealer fields
    company_name = serializers.CharField(write_only=True, required=False, allow_blank=True)
    gstin = serializers.CharField(write_only=True, required=False, allow_blank=True)
    address_line = serializers.CharField(write_only=True, required=False, allow_blank=True)
    city = serializers.CharField(write_only=True, required=False, allow_blank=True)
    state = serializers.CharField(write_only=True, required=False, allow_blank=True)
    pincode = serializers.CharField(write_only=True, required=False, allow_blank=True)

    # Shared Academic & Personal fields (Used by both STUDENT and FACULTY)
    college_name = serializers.CharField(write_only=True, required=False, allow_blank=True)
    university_name = serializers.CharField(write_only=True, required=False, allow_blank=True)
    date_of_birth = serializers.DateField(write_only=True, required=False, allow_null=True)
    gender = serializers.ChoiceField(
        choices=StudentProfile.Gender.choices, write_only=True, required=False, allow_blank=True
    )
    resume = serializers.FileField(write_only=True, required=False, allow_null=True)

    # Student-only fields
    degree = serializers.CharField(write_only=True, required=False, allow_blank=True)
    course = serializers.CharField(write_only=True, required=False, allow_blank=True)
    year_of_completion = serializers.IntegerField(write_only=True, required=False, allow_null=True)
    skills = serializers.CharField(write_only=True, required=False, allow_blank=True)
    domain_interest = serializers.CharField(write_only=True, required=False, allow_blank=True)

    # Faculty-only fields
    department = serializers.CharField(write_only=True, required=False, allow_blank=True)
    designation = serializers.ChoiceField(
        choices=FacultyProfile.Designation.choices, write_only=True, required=False, allow_blank=True
    )
    employee_id = serializers.CharField(write_only=True, required=False, allow_blank=True)
    highest_qualification = serializers.CharField(write_only=True, required=False, allow_blank=True)
    specialization = serializers.CharField(write_only=True, required=False, allow_blank=True)
    years_of_experience = serializers.IntegerField(write_only=True, required=False, default=0)
    id_proof = serializers.FileField(write_only=True, required=False, allow_null=True)

    class Meta:
        model = User
        fields = [
            "email",
            "username",
            "full_name",
            "phone",
            "photo",
            "password",
            "role_code",
            # Address / Dealer
            "company_name",
            "gstin",
            "address_line",
            "city",
            "state",
            "pincode",
            # Shared Academic & Personal
            "college_name",
            "university_name",
            "date_of_birth",
            "gender",
            "resume",
            # Student-only
            "degree",
            "course",
            "year_of_completion",
            "skills",
            "domain_interest",
            # Faculty-only
            "department",
            "designation",
            "employee_id",
            "highest_qualification",
            "specialization",
            "years_of_experience",
            "id_proof",
        ]

    def validate_role_code(self, value):
        code = value.upper().strip()
        if code == "ADMIN":
            raise serializers.ValidationError("Cannot self-register as ADMIN.")
        try:
            return Role.objects.get(code=code, is_active=True, is_self_registerable=True)
        except Role.DoesNotExist:
            raise serializers.ValidationError(f"Role '{code}' does not exist, is inactive, or cannot self-register.")

    def validate_resume(self, file):
        if not file:
            return file
        allowed_extensions = [".pdf", ".doc", ".docx"]
        if not any(file.name.lower().endswith(ext) for ext in allowed_extensions):
            raise serializers.ValidationError("Only PDF, DOC, and DOCX files are allowed.")
        if file.size > 5 * 1024 * 1024:
            raise serializers.ValidationError("Resume file size must be under 5MB.")
        return file

    def validate_photo(self, file):
        if not file:
            return file
        allowed_extensions = [".jpg", ".jpeg", ".png", ".webp"]
        if not any(file.name.lower().endswith(ext) for ext in allowed_extensions):
            raise serializers.ValidationError("Only JPG, JPEG, PNG, and WEBP images are allowed.")
        if file.size > 2 * 1024 * 1024:
            raise serializers.ValidationError("Photo size must be under 2MB.")
        return file

    def validate(self, attrs):
        role_val = attrs.get("role_code")
        role_code = (role_val.code if hasattr(role_val, "code") else str(role_val)).upper()

        if role_code == "STUDENT":
            required_student_fields = [
                "phone",
                "college_name",
                "degree",
                "course",
                "year_of_completion",
                "address_line",
                "city",
                "state",
                "pincode",
                "resume",
            ]
            errors = {
                field: "This field is required for student registration."
                for field in required_student_fields
                if not attrs.get(field)
            }
            if errors:
                raise serializers.ValidationError(errors)

        elif role_code == "FACULTY":
            required_faculty_fields = [
                "phone",
                "college_name",
                "department",
                "designation",
                "highest_qualification",
                "address_line",
                "city",
                "state",
                "pincode",
            ]
            errors = {
                field: "This field is required for faculty registration."
                for field in required_faculty_fields
                if not attrs.get(field)
            }
            if errors:
                raise serializers.ValidationError(errors)

        return attrs

    @transaction.atomic
    def create(self, validated_data):
        role_val = validated_data.pop("role_code", "CUSTOMER")
        role = role_val if isinstance(role_val, Role) else Role.objects.get(
            code=str(role_val).upper(), is_active=True, is_self_registerable=True
        )
        role_code = role.code

        # 1. Extract Address / Dealer fields
        company_name = validated_data.pop("company_name", "").strip()
        gstin = validated_data.pop("gstin", "").strip()
        address_line = validated_data.pop("address_line", "").strip()
        city = validated_data.pop("city", "").strip()
        state = validated_data.pop("state", "").strip()
        pincode = validated_data.pop("pincode", "").strip()

        # 2. Extract Shared Academic & Personal fields
        common_profile_data = {
            "college_name": validated_data.pop("college_name", "").strip(),
            "university_name": validated_data.pop("university_name", "").strip(),
            "date_of_birth": validated_data.pop("date_of_birth", None),
            "gender": validated_data.pop("gender", "").strip(),
            "resume": validated_data.pop("resume", None),
        }

        # 3. Extract Student-only fields
        student_only_data = {
            "degree": validated_data.pop("degree", "").strip(),
            "course": validated_data.pop("course", "").strip(),
            "year_of_completion": validated_data.pop("year_of_completion", None),
            "skills": validated_data.pop("skills", "").strip(),
            "domain_interest": validated_data.pop("domain_interest", "").strip(),
        }

        # 4. Extract Faculty-only fields
        faculty_only_data = {
            "department": validated_data.pop("department", "").strip(),
            "designation": validated_data.pop("designation", None) or FacultyProfile.Designation.ASSISTANT_PROFESSOR,
            "employee_id": validated_data.pop("employee_id", "").strip(),
            "highest_qualification": validated_data.pop("highest_qualification", "").strip(),
            "specialization": validated_data.pop("specialization", "").strip(),
            "years_of_experience": validated_data.pop("years_of_experience", 0),
            "id_proof": validated_data.pop("id_proof", None),
        }

        # 5. Create User
        user = User.objects.create_user(
            username=validated_data["email"],
            email=validated_data["email"],
            phone=validated_data.get("phone", ""),
            full_name=validated_data["full_name"],
            password=validated_data["password"],
            photo=validated_data.get("photo", None),
            is_approved=not role.requires_approval,
        )
        user.roles.add(role)

        # 6. Create Role-Specific Profile
        if role_code == "STUDENT":
            StudentProfile.objects.create(
                user=user,
                **common_profile_data,
                **student_only_data,
            )
        elif role_code == "FACULTY":
            FacultyProfile.objects.create(
                user=user,
                **common_profile_data,
                **faculty_only_data,
            )

        # 7. Auto-create Default UserAddress
        if address_line and city and state and pincode:
            UserAddress.objects.create(
                user=user,
                address_type=(
                    UserAddress.AddressType.OFFICE
                    if role_code in ["DEALER", "FACULTY"]
                    else UserAddress.AddressType.HOME
                ),
                full_name=user.full_name,
                phone=user.phone,
                company_name=company_name if role_code == "DEALER" else common_profile_data["college_name"],
                gstin=gstin if role_code == "DEALER" else "",
                address_line=address_line,
                city=city,
                state=state,
                pincode=pincode,
                is_default=True,
            )

        return user



class LoginSerializer(serializers.Serializer):
    email = serializers.EmailField()
    password = serializers.CharField(write_only=True)

    def validate(self, attrs):
        email = attrs.get("email")
        password = attrs.get("password")

        user = authenticate(username=email, password=password)
        if not user:
            raise serializers.ValidationError({"detail": "Invalid email or password."})
        if not user.is_active:
            raise serializers.ValidationError({"detail": "This account has been deactivated."})
        if not user.is_approved:
            raise serializers.ValidationError({"detail": "Account pending admin approval."})

        self.user = user
        return attrs

    def get_tokens(self):
        refresh = RefreshToken.for_user(self.user)
        return {
            "access": str(refresh.access_token),
            "refresh": str(refresh),
            "user": UserSerializer(self.user).data,
        }


class SendOTPSerializer(serializers.Serializer):
    target = serializers.CharField(max_length=255)
    channel = serializers.ChoiceField(choices=OTPVerification.Channel.choices, default="EMAIL")
    purpose = serializers.ChoiceField(choices=OTPVerification.Purpose.choices, default="REGISTER")


class VerifyOTPSerializer(serializers.Serializer):
    target = models.CharField(max_length=255) if False else serializers.CharField(max_length=255)
    otp_code = serializers.CharField(max_length=6)
    purpose = serializers.ChoiceField(choices=OTPVerification.Purpose.choices, default="REGISTER")


class UserAddressSerializer(serializers.ModelSerializer):
    class Meta:
        model = UserAddress
        fields = [
            "id",
            "address_type",
            "full_name",
            "phone",
            "company_name",
            "gstin",
            "address_line",
            "city",
            "state",
            "pincode",
            "is_default",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "created_at", "updated_at"]

    def validate_pincode(self, value):
        cleaned = value.strip()
        if not cleaned.isdigit() or len(cleaned) != 6:
            raise serializers.ValidationError("Enter a valid 6-digit Indian PIN code.")
        return cleaned

    def validate_gstin(self, value):
        cleaned = value.strip().upper()
        if cleaned and len(cleaned) != 15:
            raise serializers.ValidationError("GSTIN must be exactly 15 characters.")
        return cleaned
    
    
class ForgotPasswordSerializer(serializers.Serializer):
    email = serializers.EmailField()

class ResetPasswordSerializer(serializers.Serializer):
    uid = serializers.CharField()
    token = serializers.CharField()
    new_password = serializers.CharField(write_only=True, min_length=8)
    confirm_password = serializers.CharField(write_only=True, min_length=8)

    def validate(self, attrs):
        if attrs["new_password"] != attrs["confirm_password"]:
            raise serializers.ValidationError({"confirm_password": "Passwords do not match."})
        validate_password(attrs["new_password"])
        return attrs
    
class InternshipProgramSerializer(serializers.ModelSerializer):
    class Meta:
        model = InternshipProgram
        fields = [
            "id",
            "title",
            "department",
            "description",
            "default_duration_days",
            "fee",
            "is_active",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "created_at", "updated_at"]


class InternshipRegistrationSerializer(serializers.ModelSerializer):
    # Read-only nested/pulled details from User, StudentProfile, and FacultyProfile
    user_details = UserSerializer(source="user", read_only=True)
    program_details = InternshipProgramSerializer(source="program", read_only=True)
    mentor_name = serializers.CharField(source="assigned_mentor.user.full_name", read_only=True)
    mentor_department = serializers.CharField(source="assigned_mentor.department", read_only=True)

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
            "mentor_department",
            "applicant_type",
            # Student-specific
            "current_year",
            "current_semester",
            "noc_document",
            # Graduate-specific
            "employment_status",
            "graduation_document",
            # Common docs
            "id_proof",
            # Program & Schedule
            "program",
            "program_details",
            "custom_domain",
            "mode",
            "batch_preference",
            "duration_days",
            "preferred_start_date",
            "actual_start_date",
            "actual_end_date",
            # Workflow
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

    def validate_graduation_document(self, file):
        return self._validate_document(file, field_label="Graduation Document", max_mb=5)

    def validate(self, attrs):
        request = self.context.get("request")
        user = getattr(request, "user", None)

        # Ensure the logged-in user has completed their StudentProfile (academic details & resume)
        # if user and user.is_authenticated and not hasattr(user, "student_profile"):
        #     raise serializers.ValidationError(
        #         {"detail": "Please complete your Student/Academic profile before applying for an internship."}
        #     )

        # Ensure either a predefined program OR a custom domain is provided
        program = attrs.get("program", getattr(self.instance, "program", None))
        custom_domain = attrs.get("custom_domain", getattr(self.instance, "custom_domain", "")).strip()
        if not program and not custom_domain:
            raise serializers.ValidationError(
                {"program": "Please select an internship program or enter a custom domain."}
            )

        # Conditional validation based on Applicant Type (STUDENT vs GRADUATE)
        applicant_type = attrs.get(
            "applicant_type",
            getattr(self.instance, "applicant_type", InternshipRegistration.ApplicantType.STUDENT),
        )

        if applicant_type == InternshipRegistration.ApplicantType.STUDENT:
            errors = {}
            if not attrs.get("current_year", getattr(self.instance, "current_year", None)):
                errors["current_year"] = "Current year of study is required for current students."
            if not attrs.get("current_semester", getattr(self.instance, "current_semester", None)):
                errors["current_semester"] = "Current semester is required for current students."
            if errors:
                raise serializers.ValidationError(errors)

        elif applicant_type == InternshipRegistration.ApplicantType.GRADUATE:
            errors = {}
            if not attrs.get("employment_status", getattr(self.instance, "employment_status", "")):
                errors["employment_status"] = "Current employment status is required for passed-out candidates."
            if not attrs.get("graduation_document", getattr(self.instance, "graduation_document", None)):
                errors["graduation_document"] = "Provisional certificate, degree, or final marksheet is required for passed-out candidates."
            if errors:
                raise serializers.ValidationError(errors)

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
        assigned_mentor = attrs.get("assigned_mentor", getattr(self.instance, "assigned_mentor", None))

        if status == InternshipRegistration.ApplicationStatus.APPROVED and not assigned_mentor:
            raise serializers.ValidationError(
                {"assigned_mentor": "A faculty mentor must be assigned before approving the internship."}
            )
        return attrs