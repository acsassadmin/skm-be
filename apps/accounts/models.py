from django.contrib.auth.models import AbstractUser
from django.db import models
from django.utils import timezone
from django.utils.text import slugify
import uuid


class Role(models.Model):
    """
    Dynamic Role table.
    Initial seeded codes: ADMIN, CUSTOMER, DEALER, STUDENT, FACULTY
    Future phase codes: FREELANCER, CONTENT_MANAGER, etc.
    """
    name = models.CharField(max_length=50, unique=True)         
    code = models.SlugField(max_length=50, unique=True,blank=True)         
    description = models.TextField(blank=True)
    requires_approval = models.BooleanField(default=False)      
    is_self_registerable = models.BooleanField(default=True) 
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def save(self, *args, **kwargs):
        if not self.code and self.name:
            self.code = slugify(self.name).replace("-", "_").upper()[:50]
        else:
            self.code = self.code.strip().replace("-", "_").upper()
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.name} ({self.code})"

class Module(models.Model):
    name=models.CharField(max_length=100)
    navigate_route=models.CharField(max_length=150,null=True,blank=True)
    is_active = models.BooleanField(default=True)
    
    def __str__(self):
        return f"{self.name}-{self.navigate_route}"
    
class RoleModulePermission(models.Model):
    
    role = models.ForeignKey(Role, on_delete=models.CASCADE, related_name="module_permissions")
    module = models.ForeignKey(Module, on_delete=models.CASCADE, related_name="role_permissions")
    
    is_view = models.BooleanField(default=True)
    is_upload = models.BooleanField(default=False)    
    is_update = models.BooleanField(default=False)    
    is_delete = models.BooleanField(default=False)
    is_download = models.BooleanField(default=False)  

    class Meta:
        unique_together = ("role", "module")

    def __str__(self):
        return f"{self.role.code} -> {self.module.name}"
    
class User(AbstractUser):
    email = models.EmailField(unique=True)
    phone = models.CharField(max_length=15, blank=True, db_index=True)
    full_name = models.CharField(max_length=150)
    photo = models.ImageField(upload_to="users/photos/", null=True, blank=True) 

    # Dynamic Role Link (supports multiple roles per user)
    roles = models.ManyToManyField(Role, related_name="users", blank=True)

    is_email_verified = models.BooleanField(default=False)
    is_phone_verified = models.BooleanField(default=False)
    is_approved = models.BooleanField(default=True)

    USERNAME_FIELD = "email"
    REQUIRED_FIELDS = ["username", "full_name"]

    def has_role(self, role_code: str) -> bool:
        if self.is_superuser:
            return True
        return self.roles.filter(code=role_code.upper(), is_active=True).exists()

    @property
    def role_codes(self) -> list[str]:
        return list(self.roles.filter(is_active=True).values_list("code", flat=True))

    def __str__(self):
        return self.email
    
class OTPVerification(models.Model):
    class Channel(models.TextChoices):
        EMAIL = "EMAIL", "Email"
        PHONE = "PHONE", "Phone"

    class Purpose(models.TextChoices):
        REGISTER = "REGISTER", "Registration"
        LOGIN = "LOGIN", "Login"
        RESET_PASSWORD = "RESET_PASSWORD", "Reset Password"

    target = models.CharField(max_length=255, db_index=True)  # Email or Phone
    channel = models.CharField(max_length=10, choices=Channel.choices, default=Channel.EMAIL)
    purpose = models.CharField(max_length=20, choices=Purpose.choices, default=Purpose.REGISTER)
    otp_code = models.CharField(max_length=6)
    is_used = models.BooleanField(default=False)
    expires_at = models.DateTimeField()
    created_at = models.DateTimeField(auto_now_add=True)

    def is_valid(self) -> bool:
        return not self.is_used and timezone.now() <= self.expires_at

    def __str__(self):
        return f"{self.target} - {self.purpose} ({self.otp_code})"
    
class UserAddress(models.Model):
    """Saved shipping/billing addresses & optional GSTIN for Customers & Dealers."""

    class AddressType(models.TextChoices):
        HOME = "HOME", "Home"
        OFFICE = "OFFICE", "Office / Warehouse"
        OTHER = "OTHER", "Other"

    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="addresses")
    address_type = models.CharField(
        max_length=15, choices=AddressType.choices, default=AddressType.HOME
    )
    full_name = models.CharField(max_length=150)
    phone = models.CharField(max_length=15)
    company_name = models.CharField(max_length=150, blank=True)
    gstin = models.CharField(max_length=20, blank=True)
    address_line = models.TextField()
    city = models.CharField(max_length=100)
    state = models.CharField(max_length=100)
    pincode = models.CharField(max_length=15)
    is_default = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-is_default", "-updated_at"]

    def save(self, *args, **kwargs):
        if self.gstin:
            self.gstin = self.gstin.upper().strip()
        if self.is_default:
            UserAddress.objects.filter(user=self.user, is_default=True).exclude(pk=self.pk).update(
                is_default=False
            )
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.full_name} - {self.city} ({self.user.email})"
    
class StudentProfile(models.Model):
    class Gender(models.TextChoices):
        MALE = "MALE", "Male"
        FEMALE = "FEMALE", "Female"
        OTHER = "OTHER", "Other"

    user = models.OneToOneField(
        User, on_delete=models.CASCADE, related_name="student_profile"
    )

    # Academic Details
    college_name = models.CharField(max_length=255)
    university_name = models.CharField(max_length=255, blank=True)
    degree = models.CharField(max_length=100)  # e.g., B.Tech, B.Sc, MBA
    course = models.CharField(max_length=150)  # e.g., Computer Science, Mechanical
    year_of_completion = models.PositiveIntegerField()  # e.g., 2026
    roll_number = models.CharField(max_length=50, blank=True)

    # Personal & Location Details
    date_of_birth = models.DateField(null=True, blank=True)
    gender = models.CharField(
        max_length=10, choices=Gender.choices, blank=True
    )
    address = models.TextField()
    city = models.CharField(max_length=100)
    state = models.CharField(max_length=100)
    pincode = models.CharField(max_length=15)

    # Career & Portfolio Details
    resume = models.FileField(upload_to="students/resumes/")
    skills = models.TextField(blank=True, help_text="Comma-separated skills e.g. Python, Django, React")
    domain_interest = models.CharField(max_length=150, blank=True) 

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"{self.user.full_name} - {self.college_name} ({self.year_of_completion})"

class FacultyProfile(models.Model):
    class Gender(models.TextChoices):
        MALE = "MALE", "Male"
        FEMALE = "FEMALE", "Female"
        OTHER = "OTHER", "Other"

    class Designation(models.TextChoices):
        PROFESSOR = "PROFESSOR", "Professor"
        ASSOCIATE_PROFESSOR = "ASSOCIATE_PROFESSOR", "Associate Professor"
        ASSISTANT_PROFESSOR = "ASSISTANT_PROFESSOR", "Assistant Professor"
        LECTURER = "LECTURER", "Lecturer"
        HOD = "HOD", "Head of Department (HOD)"
        VISITING_FACULTY = "VISITING_FACULTY", "Visiting Faculty"
        OTHER = "OTHER", "Other"

    user = models.OneToOneField(
        User, on_delete=models.CASCADE, related_name="faculty_profile"
    )

    # Academic & Institutional Details
    college_name = models.CharField(max_length=255)
    university_name = models.CharField(max_length=255, blank=True)
    department = models.CharField(max_length=150)
    designation = models.CharField(
        max_length=30, choices=Designation.choices, default=Designation.ASSISTANT_PROFESSOR
    )
    employee_id = models.CharField(max_length=50, blank=True)
    highest_qualification = models.CharField(max_length=100)
    specialization = models.CharField(max_length=200, blank=True)
    years_of_experience = models.PositiveIntegerField(default=0)

    # Personal & Verification Details
    date_of_birth = models.DateField(null=True, blank=True)
    gender = models.CharField(max_length=10, choices=Gender.choices, blank=True)
    resume = models.FileField(upload_to="faculty/resumes/", null=True, blank=True)
    id_proof = models.FileField(upload_to="faculty/id_proofs/", null=True, blank=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"{self.user.full_name} ({self.get_designation_display()}) - {self.college_name}"

class InternshipProgram(models.Model):
    """Predefined internship tracks/domains offered on the portal."""

    title = models.CharField(max_length=150)  # e.g., Full Stack Web Development, AI/ML, IoT
    department = models.CharField(max_length=100, blank=True)  # e.g., CSE, ECE, Mechanical
    description = models.TextField(blank=True)
    default_duration_days = models.PositiveIntegerField(default=30)
    fee = models.DecimalField(max_digits=10, decimal_places=2, default=0.00)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"{self.title} ({self.default_duration_days} Days)"


class InternshipRegistration(models.Model):
    """
    Handles internship registrations for both Current Students and Passed-Out Graduates.
    Base academic details (college, degree, course, year_of_completion, roll_number, resume)
    are pulled from User -> StudentProfile.
    """

    class ApplicantType(models.TextChoices):
        STUDENT = "STUDENT", "Current Student"
        GRADUATE = "GRADUATE", "Graduated / Passed Out"

    class InternshipMode(models.TextChoices):
        ONLINE = "ONLINE", "Online"
        OFFLINE = "OFFLINE", "Offline"
        HYBRID = "HYBRID", "Hybrid"

    class BatchSlot(models.TextChoices):
        REGULAR = "REGULAR", "Regular (Daytime)"
        MORNING = "MORNING", "Morning Batch"
        EVENING = "EVENING", "Evening Batch"
        WEEKEND = "WEEKEND", "Weekend Batch"

    class EmploymentStatus(models.TextChoices):
        FRESHER = "FRESHER", "Fresher / Job Seeker"
        WORKING = "WORKING", "Working Professional"
        CAREER_BREAK = "CAREER_BREAK", "Career Break"

    class ApplicationStatus(models.TextChoices):
        PENDING = "PENDING", "Pending Review"
        APPROVED = "APPROVED", "Approved"
        REJECTED = "REJECTED", "Rejected"
        ONGOING = "ONGOING", "Ongoing"
        COMPLETED = "COMPLETED", "Completed"
        DROPPED = "DROPPED", "Dropped"

    # Unique Tracking Identifiers (for admin tracking & QR certificate verification)
    registration_id = models.UUIDField(default=uuid.uuid4, editable=False, unique=True)
    application_number = models.CharField(max_length=25, unique=True, blank=True, db_index=True)

    # Linked User & Allocated Faculty Mentor
    user = models.ForeignKey(
        User, on_delete=models.CASCADE, related_name="internship_registrations"
    )
    assigned_mentor = models.ForeignKey(
        FacultyProfile,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="mentored_internships",
    )

    # Applicant Category Switch
    applicant_type = models.CharField(
        max_length=15, choices=ApplicantType.choices, default=ApplicantType.STUDENT
    )

    # Current Student-Specific Fields (Null/Blank if Graduate)
    current_year = models.PositiveSmallIntegerField(null=True, blank=True)
    current_semester = models.PositiveSmallIntegerField(null=True, blank=True)
    noc_document = models.FileField(
        upload_to="internships/noc/", null=True, blank=True
    )

    # Passed-Out / Graduate-Specific Fields (Null/Blank if Student)
    employment_status = models.CharField(
        max_length=20, choices=EmploymentStatus.choices, blank=True
    )
    graduation_document = models.FileField(
        upload_to="internships/graduation_docs/",
        null=True,
        blank=True,
        help_text="Provisional certificate, degree certificate, or final semester marksheet",
    )

    # Common Verification Document (College ID for Students, Govt ID for Graduates)
    id_proof = models.FileField(upload_to="internships/id_proofs/")

    # Internship Program & Schedule Preferences
    program = models.ForeignKey(
        InternshipProgram,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="registrations",
    )
    custom_domain = models.CharField(
        max_length=150,
        blank=True,
        help_text="Used if applicant enters a custom domain instead of a predefined program",
    )
    mode = models.CharField(
        max_length=15, choices=InternshipMode.choices, default=InternshipMode.ONLINE
    )
    batch_preference = models.CharField(
        max_length=15, choices=BatchSlot.choices, default=BatchSlot.REGULAR
    )
    duration_days = models.PositiveIntegerField(default=30)
    preferred_start_date = models.DateField()
    actual_start_date = models.DateField(null=True, blank=True)
    actual_end_date = models.DateField(null=True, blank=True)

    # Application Workflow & Review
    status = models.CharField(
        max_length=15,
        choices=ApplicationStatus.choices,
        default=ApplicationStatus.PENDING,
        db_index=True,
    )
    admin_remarks = models.TextField(blank=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]

    def save(self, *args, **kwargs):
        if not self.application_number:
            year = timezone.now().year
            short_uid = uuid.uuid4().hex[:6].upper()
            self.application_number = f"INT-{year}-{short_uid}"
        super().save(*args, **kwargs)

    def __str__(self):
        domain_name = self.program.title if self.program else self.custom_domain
        return f"{self.application_number} - {self.user.full_name} ({domain_name})"