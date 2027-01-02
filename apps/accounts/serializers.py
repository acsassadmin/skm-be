from django.contrib.auth import authenticate, get_user_model
from django.contrib.auth.password_validation import validate_password
from django.db import transaction
from rest_framework import serializers
from rest_framework_simplejwt.tokens import RefreshToken
from decimal import Decimal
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
            raise serializers.ValidationError(
                {"name": "Unable to generate a valid role code from name."}
            )

        qs = Role.objects.filter(code=generated_code)
        if self.instance:
            qs = qs.exclude(pk=self.instance.pk)
        if qs.exists():
            raise serializers.ValidationError(
                {"code": f"Role with code '{generated_code}' already exists."}
            )

        attrs["code"] = generated_code
        return attrs


class SubModuleSerializer(serializers.ModelSerializer):
    module_name = serializers.CharField(source="module.name", read_only=True)

    class Meta:
        model = SubModule
        fields = ["id", "module", "module_name", "name", "navigate_route", "is_active"]
        read_only_fields = ["id", "module_name"]


class ModuleSerializer(serializers.ModelSerializer):
    sub_modules = SubModuleSerializer(many=True, read_only=True)

    class Meta:
        model = Module
        fields = ["id", "name", "navigate_route", "is_active", "sub_modules"]
        read_only_fields = ["id", "sub_modules"]


class RoleSubModulePermissionSerializer(serializers.ModelSerializer):
    role_name = serializers.CharField(source="role.name", read_only=True)
    role_code = serializers.CharField(source="role.code", read_only=True)
    module_name = serializers.CharField(
        source="sub_module.module.name", read_only=True
    )
    submodule_name = serializers.CharField(source="submodule.name", read_only=True)
    navigate_route = serializers.CharField(
        source="sub_module.navigate_route", read_only=True
    )

    class Meta:
        model = RoleSubModulePermission
        fields = [
            "id",
            "role",
            "role_name",
            "role_code",
            "sub_module",
            "submodule_name",
            "module_name",
            "navigate_route",
            "is_view",
            "is_upload",
            "is_update",
            "is_delete",
            "is_download",
        ]
        read_only_fields = [
            "id",
            "role_name",
            "role_code",
            "submodule_name",
            "module_name",
            "navigate_route",
        ]


class RoleModulePermissionSerializer(serializers.ModelSerializer):
    role_name = serializers.CharField(source="role.name", read_only=True)
    role_code = serializers.CharField(source="role.code", read_only=True)
    module_name = serializers.CharField(source="module.name", read_only=True)
    navigate_route = serializers.CharField(
        source="module.navigate_route", read_only=True
    )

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
        read_only_fields = [
            "id",
            "role_name",
            "role_code",
            "module_name",
            "navigate_route",
        ]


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
        read_only_fields = [
            "id",
            "date_joined",
            "is_email_verified",
            "is_phone_verified",
        ]


class RegisterSerializer(serializers.ModelSerializer):
    password = serializers.CharField(write_only=True, min_length=8)
    role_code = serializers.CharField(
        write_only=True, required=False, default="CUSTOMER"
    )
    username = serializers.CharField(required=False, allow_blank=True)

    # Address / Dealer fields
    company_name = serializers.CharField(
        write_only=True, required=False, allow_blank=True
    )
    gstin = serializers.CharField(write_only=True, required=False, allow_blank=True)
    address_line = serializers.CharField(
        write_only=True, required=False, allow_blank=True
    )
    city = serializers.CharField(write_only=True, required=False, allow_blank=True)
    state = serializers.CharField(write_only=True, required=False, allow_blank=True)
    pincode = serializers.CharField(write_only=True, required=False, allow_blank=True)

    # Shared Academic & Personal fields (Used by both STUDENT and FACULTY)
    college_name = serializers.CharField(
        write_only=True, required=False, allow_blank=True
    )
    university_name = serializers.CharField(
        write_only=True, required=False, allow_blank=True
    )
    date_of_birth = serializers.DateField(
        write_only=True, required=False, allow_null=True
    )
    gender = serializers.ChoiceField(
        choices=StudentProfile.Gender.choices,
        write_only=True,
        required=False,
        allow_blank=True,
    )
    resume = serializers.FileField(write_only=True, required=False, allow_null=True)

    # Student-only fields
    degree = serializers.CharField(write_only=True, required=False, allow_blank=True)
    course = serializers.CharField(write_only=True, required=False, allow_blank=True)
    year_of_completion = serializers.IntegerField(
        write_only=True, required=False, allow_null=True
    )
    skills = serializers.CharField(write_only=True, required=False, allow_blank=True)
    domain_interest = serializers.CharField(
        write_only=True, required=False, allow_blank=True
    )

    # Faculty-only fields
    department = serializers.CharField(
        write_only=True, required=False, allow_blank=True
    )
    designation = serializers.ChoiceField(
        choices=FacultyProfile.Designation.choices,
        write_only=True,
        required=False,
        allow_blank=True,
    )
    employee_id = serializers.CharField(
        write_only=True, required=False, allow_blank=True
    )
    highest_qualification = serializers.CharField(
        write_only=True, required=False, allow_blank=True
    )
    specialization = serializers.CharField(
        write_only=True, required=False, allow_blank=True
    )
    years_of_experience = serializers.IntegerField(
        write_only=True, required=False, default=0
    )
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
            return Role.objects.get(
                code=code, is_active=True, is_self_registerable=True
            )
        except Role.DoesNotExist:
            raise serializers.ValidationError(
                f"Role '{code}' does not exist, is inactive, or cannot self-register."
            )

    def validate_resume(self, file):
        if not file:
            return file
        allowed_extensions = [".pdf", ".doc", ".docx"]
        if not any(file.name.lower().endswith(ext) for ext in allowed_extensions):
            raise serializers.ValidationError(
                "Only PDF, DOC, and DOCX files are allowed."
            )
        if file.size > 5 * 1024 * 1024:
            raise serializers.ValidationError("Resume file size must be under 5MB.")
        return file

    def validate_photo(self, file):
        if not file:
            return file
        allowed_extensions = [".jpg", ".jpeg", ".png", ".webp"]
        if not any(file.name.lower().endswith(ext) for ext in allowed_extensions):
            raise serializers.ValidationError(
                "Only JPG, JPEG, PNG, and WEBP images are allowed."
            )
        if file.size > 2 * 1024 * 1024:
            raise serializers.ValidationError("Photo size must be under 2MB.")
        return file

    def validate(self, attrs):
        role_val = attrs.get("role_code")
        role_code = (
            role_val.code if hasattr(role_val, "code") else str(role_val)
        ).upper()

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
        role = (
            role_val
            if isinstance(role_val, Role)
            else Role.objects.get(
                code=str(role_val).upper(), is_active=True, is_self_registerable=True
            )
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
            "designation": validated_data.pop("designation", None)
            or FacultyProfile.Designation.ASSISTANT_PROFESSOR,
            "employee_id": validated_data.pop("employee_id", "").strip(),
            "highest_qualification": validated_data.pop(
                "highest_qualification", ""
            ).strip(),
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
                company_name=company_name
                if role_code == "DEALER"
                else common_profile_data["college_name"],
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
            raise serializers.ValidationError(
                {"detail": "This account has been deactivated."}
            )
        if not user.is_approved:
            raise serializers.ValidationError(
                {"detail": "Account pending admin approval."}
            )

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
    channel = serializers.ChoiceField(
        choices=OTPVerification.Channel.choices, default="EMAIL"
    )
    purpose = serializers.ChoiceField(
        choices=OTPVerification.Purpose.choices, default="REGISTER"
    )


class VerifyOTPSerializer(serializers.Serializer):
    target = (
        models.CharField(max_length=255)
        if False
        else serializers.CharField(max_length=255)
    )
    otp_code = serializers.CharField(max_length=6)
    purpose = serializers.ChoiceField(
        choices=OTPVerification.Purpose.choices, default="REGISTER"
    )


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
            raise serializers.ValidationError(
                {"confirm_password": "Passwords do not match."}
            )
        validate_password(attrs["new_password"])
        return attrs
class CustomerManagementSerializer(serializers.ModelSerializer):
    role_details = RoleSerializer(source="roles", many=True, read_only=True)
    total_orders = serializers.IntegerField(read_only=True, default=0)
    total_spent = serializers.DecimalField(
        max_digits=12, decimal_places=2, read_only=True, default=Decimal("0.00")
    )
    is_dealer = serializers.SerializerMethodField()

    class Meta:
        model = User
        fields = [
            "id",
            "email",
            "full_name",
            "phone",
            "is_active",
            "is_approved",
            "is_dealer",
            "role_details",
            "total_orders",
            "total_spent",
            "date_joined",
        ]
        read_only_fields = fields

    def get_is_dealer(self, obj) -> bool:
        return any(r.code == "DEALER" and r.is_active for r in obj.roles.all())
class DealerManagementSerializer(serializers.ModelSerializer):
    role_details = RoleSerializer(source="roles", many=True, read_only=True)
    business_address = serializers.SerializerMethodField()
    total_orders = serializers.IntegerField(read_only=True, default=0)
    total_spent = serializers.DecimalField(
        max_digits=12, decimal_places=2, read_only=True, default=Decimal("0.00")
    )

    class Meta:
        model = User
        fields = [
            "id",
            "email",
            "full_name",
            "phone",
            "is_active",
            "is_approved",
            "role_details",
            "business_address",
            "total_orders",
            "total_spent",
            "date_joined",
        ]
        read_only_fields = fields

    def get_business_address(self, obj):
        addr = obj.addresses.first()
        return UserAddressSerializer(addr).data if addr else None