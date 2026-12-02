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

class InternProfileSerializer(serializers.ModelSerializer):
    class Meta:
        model = InternProfile
        fields = ["college_name", "course", "resume"]
        
class UserSerializer(serializers.ModelSerializer):
    role_details = RoleSerializer(source="roles", many=True, read_only=True)
    intern_profile = InternProfileSerializer(read_only=True)

    class Meta:
        model = User
        fields = [
            "id",
            "email",
            "username",
            "full_name",
            "phone",
            "roles",
            "role_details",
            "intern_profile",
            "is_email_verified",
            "is_phone_verified",
            "is_approved",
            "is_active",
            "is_superuser",
            "date_joined",
        ]
        read_only_fields = ["id", "date_joined", "is_email_verified", "is_phone_verified"]

class RegisterSerializer(serializers.ModelSerializer):
    password = serializers.CharField(write_only=True, min_length=8)
    role_code = serializers.CharField(write_only=True, required=False, default="CUSTOMER")
    
    # Optional address fields (used by DEALER / CUSTOMER / INTERN if needed)
    company_name = serializers.CharField(write_only=True, required=False, allow_blank=True)
    gstin = serializers.CharField(write_only=True, required=False, allow_blank=True)
    address_line = serializers.CharField(write_only=True, required=False, allow_blank=True)
    city = serializers.CharField(write_only=True, required=False, allow_blank=True)
    state = serializers.CharField(write_only=True, required=False, allow_blank=True)
    pincode = serializers.CharField(write_only=True, required=False, allow_blank=True)

    # Optional intern-specific fields
    college_name = serializers.CharField(write_only=True, required=False, allow_blank=True)
    course = serializers.CharField(write_only=True, required=False, allow_blank=True)
    resume = serializers.FileField(write_only=True, required=False, allow_null=True) 

    class Meta:
        model = User
        fields = [
            "email", "username", "full_name", "phone", "password", "role_code",
            "company_name", "gstin", "address_line", "city", "state", "pincode",
            "college_name", "course", "resume",
        ]
        extra_kwargs = {
            "username": {"required": False},  # Since create() sets username = email
        }

    def validate_role_code(self, value):
        code = value.upper()
        if code == "ADMIN":
            raise serializers.ValidationError("Cannot self-register as ADMIN.")
        try:
            return Role.objects.get(code=code, is_active=True, is_self_registerable=True)
        except Role.DoesNotExist:
            raise serializers.ValidationError(f"Role '{code}' does not exist or is inactive.")

    # def create(self, validated_data):
    #     role_obj = validated_data.pop("role_code")
    #     password = validated_data.pop("password")

    #     user = User(**validated_data)
    #     user.is_approved = not role_obj.requires_approval
    #     user.set_password(password)
    #     user.save()
    #     user.roles.add(role_obj)
    #     return user
    # def create(self, validated_data):
    #     # role_code = validated_data.pop("role_code", "CUSTOMER").upper()
    #     role_val = validated_data.pop("role_code", "CUSTOMER")
    #     # role_code = validated_data.pop("role_code", "CUSTOMER").upper()
    #     role_code = (role_val.code if hasattr(role_val, "code") else str(role_val)).upper()
    #     company_name = validated_data.pop("company_name", "").strip()
    #     gstin = validated_data.pop("gstin", "").strip()
    #     address_line = validated_data.pop("address_line", "").strip()
    #     city = validated_data.pop("city", "").strip()
    #     state = validated_data.pop("state", "").strip()
    #     pincode = validated_data.pop("pincode", "").strip()

    #     role = Role.objects.get(code=role_code, is_active=True, is_self_registerable=True)
    #     user = User.objects.create_user(
    #         username=validated_data["email"],
    #         email=validated_data["email"],
    #         phone=validated_data.get("phone", ""),
    #         full_name=validated_data["full_name"],
    #         password=validated_data["password"],
    #         is_approved=not role.requires_approval,  # False for DEALER/FACULTY, True for CUSTOMER
    #     )
    #     user.roles.add(role)

    #     # Auto-create default UserAddress if address/business details were provided at signup
    #     if address_line and city and state and pincode:
    #         UserAddress.objects.create(
    #             user=user,
    #             address_type=UserAddress.AddressType.OFFICE if role_code == "DEALER" else UserAddress.AddressType.HOME,
    #             full_name=user.full_name,
    #             phone=user.phone,
    #             company_name=company_name,
    #             gstin=gstin,
    #             address_line=address_line,
    #             city=city,
    #             state=state,
    #             pincode=pincode,
    #             is_default=True,
    #         )
    #     return user
    
    def create(self, validated_data):
        role = validated_data.pop("role_code")
        if isinstance(role, str):
            role = Role.objects.get(code=role.upper(), is_active=True, is_self_registerable=True)

        company_name = validated_data.pop("company_name", "").strip()
        gstin = validated_data.pop("gstin", "").strip()
        address_line = validated_data.pop("address_line", "").strip()
        city = validated_data.pop("city", "").strip()
        state = validated_data.pop("state", "").strip()
        pincode = validated_data.pop("pincode", "").strip()

        college_name = validated_data.pop("college_name", "").strip()
        course = validated_data.pop("course", "").strip()
        resume = validated_data.pop("resume", None)

        user = User.objects.create_user(
            username=validated_data["email"],
            email=validated_data["email"],
            phone=validated_data.get("phone", ""),
            full_name=validated_data["full_name"],
            password=validated_data["password"],
            is_approved=not role.requires_approval,
        )
        user.roles.add(role)

        if address_line and city and state and pincode:
            UserAddress.objects.create(
                user=user,
                address_type=UserAddress.AddressType.OFFICE if role.code == "DEALER" else UserAddress.AddressType.HOME,
                full_name=user.full_name,
                phone=user.phone,
                company_name=company_name,
                gstin=gstin,
                address_line=address_line,
                city=city,
                state=state,
                pincode=pincode,
                is_default=True,
            )

        # Save intern details if you create an InternProfile model
        if role.code == "INTERN":
            InternProfile.objects.create(
                user=user,
                college_name=college_name,
                course=course,
                resume=resume,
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