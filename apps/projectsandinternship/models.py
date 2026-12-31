import io
import uuid
from datetime import timedelta
from decimal import Decimal

import qrcode
from accounts.models import StudentProfile, User
from django.core.files.base import ContentFile
from django.db import models
from django.urls import reverse
from django.utils import timezone
from django.utils.text import slugify


class Department(models.Model):
    name = models.CharField(
        max_length=150, unique=True
    )  # e.g., Computer Science and Engineering
    code = models.CharField(
        max_length=20, unique=True, blank=True
    )  # e.g., CSE, ECE, MECH
    slug = models.SlugField(max_length=160, unique=True, blank=True)
    description = models.TextField(blank=True)
    icon = models.ImageField(upload_to="academics/departments/", null=True, blank=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["name"]

    def save(self, *args, **kwargs):
        if not self.slug:
            self.slug = slugify(self.name)
        if self.code:
            self.code = self.code.strip().upper()
        else:
            # Auto-generate short code from uppercase initials if not provided (e.g., "Computer Science" -> "CS")
            initials = "".join(
                word[0] for word in self.name.split() if word[0].isalpha()
            ).upper()
            self.code = (initials or slugify(self.name)[:6]).upper()
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.name} ({self.code})"


class Mentor(models.Model):
    """Independent Faculty or Industry Mentor assignable to any Project or Internship."""

    name = models.CharField(max_length=150)
    slug = models.SlugField(max_length=160, unique=True, blank=True)
    designation = models.CharField(
        max_length=120, blank=True
    )  # e.g., Senior Embedded Engineer, AI Research Lead
    qualification = models.CharField(
        max_length=150, blank=True
    )  # e.g., M.Tech, Ph.D. in AI/ML
    specialization = models.CharField(
        max_length=200, blank=True
    )  # e.g., IoT, Embedded Systems, Full-Stack, Deep Learning
    experience_years = models.PositiveIntegerField(default=0)
    bio = models.TextField(blank=True)
    profile_image = models.ImageField(
        upload_to="academics/mentors/", null=True, blank=True
    )
    email = models.EmailField(unique=True, null=True, blank=True)
    phone = models.CharField(max_length=20, blank=True)
    linkedin_url = models.URLField(blank=True)

    # Stats & Flags
    projects_guided_count = models.PositiveIntegerField(default=0)
    average_rating = models.DecimalField(
        max_digits=3, decimal_places=2, default=Decimal("0.00")
    )
    display_order = models.PositiveIntegerField(default=0)
    is_featured = models.BooleanField(default=False)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["display_order", "-is_featured", "name"]

    def save(self, *args, **kwargs):
        if not self.slug:
            base_slug = slugify(self.name)
            slug = base_slug
            counter = 1
            while Mentor.objects.filter(slug=slug).exclude(pk=self.pk).exists():
                slug = f"{base_slug}-{counter}"
                counter += 1
            self.slug = slug
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.name} ({self.designation})" if self.designation else self.name


class Project(models.Model):
    class ProjectType(models.TextChoices):
        FINAL_YEAR = "FINAL_YEAR", "Final Year Project"
        MINI_PROJECT = "MINI_PROJECT", "Mini Project"
        RESEARCH = "RESEARCH", "Research / IEEE Project"
        # INDUSTRY = "INDUSTRY", "Industry / Real-Time Project"

    class DifficultyLevel(models.TextChoices):
        BEGINNER = "BEGINNER", "Beginner"
        INTERMEDIATE = "INTERMEDIATE", "Intermediate"
        ADVANCED = "ADVANCED", "Advanced"

    mentors = models.ManyToManyField(
        Mentor,
        blank=True,
        related_name="projects",
    )

    department = models.ForeignKey(
        Department, on_delete=models.PROTECT, related_name="projects"
    )
    title = models.CharField(max_length=200)
    slug = models.SlugField(max_length=220, unique=True, blank=True)
    project_code = models.CharField(
        max_length=60, unique=True, db_index=True
    )  # e.g., PRJ-CSE-001
    project_type = models.CharField(
        max_length=20, choices=ProjectType.choices, default=ProjectType.FINAL_YEAR
    )
    domain = models.CharField(
        max_length=120, blank=True
    )  # e.g., IoT, AI/ML, Embedded, Web, Robotics
    difficulty_level = models.CharField(
        max_length=20,
        choices=DifficultyLevel.choices,
        default=DifficultyLevel.INTERMEDIATE,
    )

    thumbnail_image = models.ImageField(
        upload_to="academics/projects/thumbnails/",
        blank=True,
        null=True,
    )
    short_description = models.CharField(max_length=300, blank=True)
    abstract = models.TextField(
        help_text="Detailed project abstract & problem statement"
    )
    description = models.TextField(
        blank=True, help_text="System architecture, working methodology & features"
    )
    tech_stack = models.JSONField(
        default=list, blank=True
    )  # e.g., ["Python", "ESP32", "React", "MQTT"]
    deliverables = models.JSONField(
        default=list, blank=True
    )  # e.g., ["Source Code", "Circuit Diagram", "IEEE Paper", "PPT"]

    # Documentation & Abstract Files
    abstract_file = models.FileField(
        upload_to="academics/projects/abstracts/",
        blank=True,
        null=True,
        help_text="Public or downloadable abstract PDF",
    )
    documentation_file = models.FileField(
        upload_to="academics/projects/docs/",
        blank=True,
        null=True,
        help_text="Complete project report / user manual / circuit diagram",
    )
    synopsis_file = models.FileField(
        upload_to="academics/projects/synopsis/",
        blank=True,
        null=True,
    )

    # Budget & Timeline
    estimated_budget = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=Decimal("0.00"),
        help_text="Total estimated project cost (auto-updated from components or set manually)",
    )

    project_cost = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=Decimal("0.00"),
        help_text=" Total  project cost ",
    )

    duration_weeks = models.PositiveIntegerField(default=8)

    # Engagement & Flags (Matching Product structure)
    average_rating = models.DecimalField(
        max_digits=3,
        decimal_places=2,
        default=Decimal("0.00"),
    )
    review_count = models.PositiveIntegerField(default=0)
    is_featured = models.BooleanField(default=False)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]

    def save(self, *args, **kwargs):
        if not self.slug:
            base_slug = slugify(self.title)
            self.slug = f"{base_slug}-{self.project_code.lower()}"
        super().save(*args, **kwargs)

    def recalculate_budget(self):
        """Recalculates estimated_budget from its component list if components exist."""
        total = sum((item.unit_cost * item.quantity) for item in self.components.all())
        if total > 0:
            self.estimated_budget = total
            self.save(update_fields=["estimated_budget", "updated_at"])

    def __str__(self):
        return f"{self.title} ({self.project_code})"


class ProjectComponent(models.Model):
    """Bill of Materials (BOM) / Hardware & Software Component List for a Project."""

    class ComponentType(models.TextChoices):
        HARDWARE = "HARDWARE", "Hardware / Sensor / Controller"
        SOFTWARE = "SOFTWARE", "Software / Cloud / API"
        CONSUMABLE = "CONSUMABLE", "Consumable / Accessories"

    project = models.ForeignKey(
        Project, on_delete=models.CASCADE, related_name="components"
    )
    name = models.CharField(max_length=150)  # e.g., ESP32 DevKit V1, DHT11 Sensor
    component_type = models.CharField(
        max_length=20, choices=ComponentType.choices, default=ComponentType.HARDWARE
    )
    specification = models.CharField(
        max_length=255, blank=True
    )  # e.g., 3.3V Wi-Fi + Bluetooth Dual Core
    quantity = models.PositiveIntegerField(default=1)
    unit_cost = models.DecimalField(
        max_digits=10, decimal_places=2, default=Decimal("0.00")
    )
    is_optional = models.BooleanField(default=False)
    display_order = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["display_order", "id"]

    @property
    def total_cost(self) -> Decimal:
        return self.unit_cost * self.quantity

    def save(self, *args, **kwargs):
        super().save(*args, **kwargs)
        self.project.recalculate_budget()

    def delete(self, *args, **kwargs):
        project = self.project
        super().delete(*args, **kwargs)
        project.recalculate_budget()

    def __str__(self):
        return f"{self.name} x{self.quantity} ({self.project.project_code})"


class ProjectImage(models.Model):
    """Project prototype photos, block diagrams, and UI screenshots."""

    project = models.ForeignKey(
        Project, on_delete=models.CASCADE, related_name="images"
    )
    image = models.ImageField(upload_to="academics/projects/images/")
    alt_text = models.CharField(max_length=150, blank=True)
    is_primary = models.BooleanField(default=False)
    display_order = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-is_primary", "display_order", "id"]

    def save(self, *args, **kwargs):
        if self.is_primary:
            ProjectImage.objects.filter(project=self.project, is_primary=True).exclude(
                pk=self.pk
            ).update(is_primary=False)
        super().save(*args, **kwargs)


class ProjectVideo(models.Model):
    """Project working demo videos & explanation links."""

    project = models.ForeignKey(
        Project, on_delete=models.CASCADE, related_name="videos"
    )
    title = models.CharField(max_length=150)
    video_url = models.URLField(blank=True)
    video_file = models.FileField(
        upload_to="academics/projects/videos/", blank=True, null=True
    )
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.title} ({self.project.project_code})"


class ProjectOrders(models.Model):
    """Tracks a student's project application, admin approval, mentor assignment, payment, and progress."""

    class EnquiryStatus(models.TextChoices):
        PENDING = "PENDING", "Pending Review"
        ACCEPTED = "ACCEPTED", "Accepted"
        REJECTED = "REJECTED", "Rejected"

    class ProgressStatus(models.TextChoices):
        NOT_STARTED = "NOT_STARTED", "Not Started"
        PLANNING = "PLANNING", "Requirement & Planning"
        IN_PROGRESS = "IN_PROGRESS", "In Progress"
        TESTING = "TESTING", "Testing & Documentation"
        COMPLETED = "COMPLETED", "Completed"
        DELIVERED = "DELIVERED", "Delivered"

    # Reference Code (e.g., PJ-2026-A1B2C3)
    project_code = models.CharField(
        max_length=30, unique=True, db_index=True, blank=True
    )

    # Core Links
    project = models.ForeignKey(
        Project,
        on_delete=models.CASCADE,
        related_name="applications",
    )
    student = models.ForeignKey(
        StudentProfile,
        on_delete=models.CASCADE,
        related_name="project_applications",
        null=True,
        blank=True,
    )

    # Step 1: Student Application Details
    message = models.TextField(
        blank=True,
        help_text="Student's note or custom requirements when applying",
    )
    preferred_start_date = models.DateField(null=True, blank=True)

    # Step 2: Admin Decision (Accept / Reject)
    enquiry_status = models.CharField(
        max_length=20,
        choices=EnquiryStatus.choices,
        default=EnquiryStatus.PENDING,
        db_index=True,
    )
    rejection_reason = models.TextField(
        blank=True,
        help_text="Reason provided by admin if application is rejected",
    )
    reviewed_by = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="reviewed_project_applications",
    )
    reviewed_at = models.DateTimeField(null=True, blank=True)

    # Step 3: Post-Acceptance Assignment, Budget & Payment
    assigned_mentor = models.ForeignKey(
        Mentor,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="project_applications",
        help_text="Mentor assigned by admin once accepted",
    )
    total_budget = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=Decimal("0.00"),
        help_text="Final agreed project budget (defaults to project.project_cost if not set)",
    )
    amount_paid = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=Decimal("0.00"),
        help_text="Total fee paid by the student so far",
    )

    delivered_at = models.DateTimeField(null=True, blank=True)

    # Step 4: Execution Tracking
    progress_status = models.CharField(
        max_length=20,
        choices=ProgressStatus.choices,
        default=ProgressStatus.NOT_STARTED,
        db_index=True,
    )
    admin_notes = models.TextField(
        blank=True,
        help_text="Internal remarks by admin",
    )

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "Project Application"
        verbose_name_plural = "Project Applications"
        # constraints = [
        #     models.UniqueConstraint(
        #         fields=["project", "student"],
        #         condition=models.Q(application_status__in=["PENDING", "ACCEPTED"]),
        #         name="unique_active_application_per_student_project",
        #     )
        # ]

    @property
    def balance_amount(self) -> Decimal:
        """Remaining fee payable by the student."""
        return max(self.total_budget - self.amount_paid, Decimal("0.00"))

    @property
    def is_fully_paid(self) -> bool:
        return self.total_budget > 0 and self.amount_paid >= self.total_budget

    def save(self, *args, **kwargs):
        if not self.project_code:
            year = timezone.now().year
            short_uid = uuid.uuid4().hex[:6].upper()
            self.project_code = f"PJ-{year}-{short_uid}"

        # Default total_budget from the selected project's project_cost if not manually set
        if self.total_budget == Decimal("0.00") and self.project_id:
            self.total_budget = self.project.project_cost

        # Auto-set delivered_at and increment mentor's guided count once on delivery
        if (
            self.progress_status == self.ProgressStatus.DELIVERED
            and not self.delivered_at
        ):
            self.delivered_at = timezone.now()
            if self.assigned_mentor_id:
                Mentor.objects.filter(pk=self.assigned_mentor_id).update(
                    projects_guided_count=models.F("projects_guided_count") + 1
                )

        super().save(*args, **kwargs)

    def __str__(self):
        buyer = (
            self.student.user.full_name
            if self.student_id
            else "Online Buyer"
        )
        return (
            f"{self.project_code} | "
            f"{buyer} - {self.project.title} ({self.enquiry_status})"
        )
class InternshipType(models.Model):
    """Dynamic Internship Type master table (e.g., Paid, Unpaid, Stipend-Based, In-Plant Training, Academic)."""

    name = models.CharField(max_length=100, unique=True)
    code = models.SlugField(max_length=50, unique=True, blank=True)
    description = models.TextField(blank=True)
    is_paid_by_student = models.BooleanField(
        default=False,
        help_text="True if student pays a training fee; False if free/stipend-based",
    )
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["name"]

    def save(self, *args, **kwargs):
        if not self.code and self.name:
            self.code = slugify(self.name).replace("-", "_").upper()[:50]
        elif self.code:
            self.code = self.code.strip().replace("-", "_").upper()[:50]
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.name} ({self.code})"

class InternshipProgram(models.Model):
    """Predefined internship tracks/domains offered on the portal."""

    title = models.CharField(
        max_length=150
    )  # e.g., Full Stack Web Development, AI/ML, IoT
    department = models.CharField(
        max_length=100, blank=True
    )  # e.g., CSE, ECE, Mechanical
    internship_type = models.ForeignKey(
        InternshipType,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="programs",
    )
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
    application_number = models.CharField(
        max_length=25, unique=True, blank=True, db_index=True
    )

    # Linked User & Allocated Faculty Mentor
    user = models.ForeignKey(
        User, on_delete=models.CASCADE, related_name="internship_registrations"
    )
    assigned_mentor = models.ForeignKey(
        Mentor,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="mentored_internships",
    )

    # Applicant Category Switch
    applicant_type = models.CharField(
        max_length=15, choices=ApplicantType.choices, default=ApplicantType.STUDENT
    )
    internship_type = models.ForeignKey(
        InternshipType,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="registrations",
    )
    is_email_otp_verified = models.BooleanField(default=False)

    # Current Student-Specific Fields (Null/Blank if Graduate)
    current_year = models.PositiveSmallIntegerField(null=True, blank=True)
    current_semester = models.PositiveSmallIntegerField(null=True, blank=True)
    noc_document = models.FileField(upload_to="internships/noc/", null=True, blank=True)
    bonafide_document = models.FileField(
        upload_to="internships/bonafide/",
        null=True,
        blank=True,
        help_text="College Bonafide Certificate (for current students)",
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
    aadhaar_number = models.CharField(max_length=12, blank=True)
    aadhaar_document = models.FileField(
        upload_to="internships/aadhaar/",
        null=True,
        blank=True,
    )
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

    # def save(self, *args, **kwargs):
    #     if not self.application_number:
    #         year = timezone.now().year
    #         short_uid = uuid.uuid4().hex[:6].upper()
    #         self.application_number = f"INT-{year}-{short_uid}"
    #     super().save(*args, **kwargs)

    def __str__(self):
        domain_name = self.program.title if self.program else self.custom_domain
        return f"{self.application_number} - {self.user.full_name} ({domain_name})"

    def generate_attendance_schedule(self, skip_sundays=True):
        """
        Generates daily InternshipAttendance rows for `self.duration_days`
        starting from `actual_start_date` (or `preferred_start_date`).
        """
        start_date = self.actual_start_date or self.preferred_start_date
        if not start_date or not self.duration_days:
            return

        # Auto-fill actual_start_date if empty
        if not self.actual_start_date:
            self.actual_start_date = start_date

        records = []
        current_date = start_date
        day_count = 1

        while day_count <= self.duration_days:
            # Skip Sundays (weekday() == 6) if skip_sundays=True
            if skip_sundays and current_date.weekday() == 6:
                current_date += timedelta(days=1)
                continue

            records.append(
                InternshipAttendance(
                    registration=self,
                    user=self.user,
                    day_number=day_count,
                    date=current_date,
                    status=InternshipAttendance.AttendanceStatus.PENDING,
                )
            )
            last_working_date = current_date
            day_count += 1
            current_date += timedelta(days=1)

        # Auto-set actual_end_date if empty
        if records and not self.actual_end_date:
            self.actual_end_date = last_working_date

        InternshipAttendance.objects.bulk_create(records, ignore_conflicts=True)

    def save(self, *args, **kwargs):
        if not self.application_number:
            year = timezone.now().year
            short_uid = uuid.uuid4().hex[:6].upper()
            self.application_number = f"INT-{year}-{short_uid}"

        is_approving = False
        if self.pk:
            old_status = (
                InternshipRegistration.objects.filter(pk=self.pk)
                .values_list("status", flat=True)
                .first()
            )
            if (
                old_status != self.ApplicationStatus.APPROVED
                and self.status == self.ApplicationStatus.APPROVED
            ):
                is_approving = True
        elif self.status == self.ApplicationStatus.APPROVED:
            is_approving = True

        # Ensure start/end dates are populated before saving
        if is_approving and not self.actual_start_date:
            self.actual_start_date = self.preferred_start_date

        super().save(*args, **kwargs)

        if is_approving:
            self.generate_attendance_schedule(skip_sundays=True)


class InternshipAttendance(models.Model):
    """Daily attendance sheet for an approved InternshipRegistration."""

    class AttendanceStatus(models.TextChoices):
        PENDING = "PENDING", "Not Marked"
        PRESENT = "PRESENT", "Present"
        ABSENT = "ABSENT", "Absent"
        LATE = "LATE", "Late"
        HALF_DAY = "HALF_DAY", "Half Day"
        EXCUSED = "EXCUSED", "Excused / Leave"
        HOLIDAY = "HOLIDAY", "Holiday"
        MEDICAL_ISSUE = "MEDICAL_ISSUE", "Medical Issue"

    registration = models.ForeignKey(
        InternshipRegistration,
        on_delete=models.CASCADE,
        related_name="attendance_records",
    )
    user = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name="internship_attendances",
    )
    day_number = models.PositiveIntegerField(
        help_text="Sequential working day number (Day 1, Day 2, ...)"
    )
    date = models.DateField(db_index=True)
    status = models.CharField(
        max_length=15,
        choices=AttendanceStatus.choices,
        default=AttendanceStatus.PENDING,
        db_index=True,
    )
    remarks = models.CharField(max_length=255, blank=True)

    # Audit trail: Mentor or Admin who marked the attendance
    marked_by = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="marked_internship_attendances",
    )
    marked_at = models.DateTimeField(null=True, blank=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["date", "day_number"]
        unique_together = ("registration", "date")
        verbose_name = "Internship Attendance"
        verbose_name_plural = "Internship Attendances"

    def __str__(self):
        return (
            f"{self.registration.application_number} | "
            f"Day {self.day_number} ({self.date}) - {self.status}"
        )


class InternshipCertificate(models.Model):
    """Completion certificate with QR verification and student photo for an InternshipRegistration."""

    registration = models.OneToOneField(
        InternshipRegistration,
        on_delete=models.CASCADE,
        related_name="certificate",
    )
    user = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name="internship_certificates",
        null=True,
        blank=True,
    )
    student = models.ForeignKey(
        StudentProfile,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="internship_certificates",
    )
    certificate_number = models.CharField(
        max_length=35, unique=True, db_index=True, blank=True
    )
    verification_token = models.UUIDField(
        default=uuid.uuid4, unique=True, editable=False, db_index=True
    )
    issued_date = models.DateField(default=timezone.localdate)
    issued_by = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="issued_internship_certificates",
    )

    qr_code = models.ImageField(
        upload_to="internships/certificates/qr/", blank=True, null=True
    )
    certificate_pdf = models.FileField(
        upload_to="internships/certificates/pdfs/", blank=True, null=True
    )
    is_revoked = models.BooleanField(default=False)
    remarks = models.CharField(max_length=255, blank=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    activity_video_url = models.URLField(blank=True)
    activity_video_file = models.FileField(
        upload_to="internships/certificates/videos/", blank=True, null=True
    )

    class Meta:
        ordering = ["-issued_date", "-created_at"]

    def get_verification_url(self, base_url="https://yourdomain.com"):
        path = reverse(
            "verify-internship-certificate",
            kwargs={"token": self.verification_token},
        )
        return f"{base_url.rstrip('/')}{path}"

    def generate_qr_image(self, base_url="https://yourdomain.com"):
        qr = qrcode.QRCode(
            version=1,
            error_correction=qrcode.constants.ERROR_CORRECT_M,
            box_size=8,
            border=2,
        )
        qr.add_data(self.get_verification_url(base_url=base_url))
        qr.make(fit=True)
        img = qr.make_image(fill_color="black", back_color="white")

        buffer = io.BytesIO()
        img.save(buffer, format="PNG")
        filename = f"qr_{self.certificate_number}.png"
        self.qr_code.save(filename, ContentFile(buffer.getvalue()), save=False)

    def save(self, *args, **kwargs):
        # Auto-map user & student_profile from registration
        if self.registration_id:
            if not self.user_id:
                self.user = self.registration.user
            if not self.student_id:
                self.student = getattr(self.registration.user, "student_profile", None)

        if not self.certificate_number:
            year = timezone.now().year
            short_uid = uuid.uuid4().hex[:6].upper()
            self.certificate_number = f"CERT-INT-{year}-{short_uid}"
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.certificate_number} - {self.registration.user.full_name}"
class InternshipDailyReport(models.Model):
    """Digital replacement for the manual paper daily internship logbook."""

    class ReviewStatus(models.TextChoices):
        SUBMITTED = "SUBMITTED", "Submitted / Pending Review"
        APPROVED = "APPROVED", "Approved by Supervisor"
        REVISION_REQUIRED = "REVISION_REQUIRED", "Revision Required"

    registration = models.ForeignKey(
        InternshipRegistration,
        on_delete=models.CASCADE,
        related_name="daily_reports",
    )
    user = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name="internship_daily_reports",
    )
    attendance = models.OneToOneField(
        InternshipAttendance,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="daily_report",
        help_text="Auto-linked to matching day's attendance record if available",
    )

    day_number = models.PositiveIntegerField(default=1)
    report_date = models.DateField(db_index=True)

    # Manual paper logbook columns
    check_in_time = models.TimeField()
    check_out_time = models.TimeField(null=True, blank=True)
    total_hours = models.DecimalField(
        max_digits=4,
        decimal_places=2,
        default=Decimal("0.00"),
        help_text="Auto-calculated from check_in_time and check_out_time",
    )

    daily_target = models.TextField(
        help_text="Planned target / task assigned for the day"
    )
    work_summary = models.TextField(
        blank=True,
        help_text="Actual tasks completed, observations, or components tested",
    )
    issues_or_blockers = models.TextField(blank=True)
    proof_attachment = models.FileField(
        upload_to="internships/daily_reports/%Y/%m/",
        null=True,
        blank=True,
        help_text="Optional photo/circuit/code screenshot for the day's log",
    )

    # Supervisor / Mentor Sign-off
    review_status = models.CharField(
        max_length=20,
        choices=ReviewStatus.choices,
        default=ReviewStatus.SUBMITTED,
        db_index=True,
    )
    supervisor_remarks = models.TextField(blank=True)
    supervisor_rating = models.PositiveSmallIntegerField(
        null=True,
        blank=True,
        help_text="Optional 1-5 daily performance rating by supervisor",
    )
    reviewed_by = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="reviewed_internship_reports",
    )
    reviewed_at = models.DateTimeField(null=True, blank=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["report_date", "day_number"]
        unique_together = ("registration", "report_date")
        verbose_name = "Internship Daily Report"
        verbose_name_plural = "Internship Daily Reports"

    def save(self, *args, **kwargs):
        # Auto-link matching InternshipAttendance record & day_number if present
        if self.registration_id and self.report_date:
            att = InternshipAttendance.objects.filter(
                registration_id=self.registration_id,
                date=self.report_date,
            ).first()
            if att:
                self.attendance = att
                self.day_number = att.day_number

        # Auto-calculate total_hours when both check_in_time and check_out_time exist
        if self.check_in_time and self.check_out_time:
            from datetime import datetime

            dt_in = datetime.combine(self.report_date, self.check_in_time)
            dt_out = datetime.combine(self.report_date, self.check_out_time)
            if dt_out > dt_in:
                diff_hours = Decimal(str((dt_out - dt_in).total_seconds() / 3600))
                self.total_hours = diff_hours.quantize(Decimal("0.01"))

        super().save(*args, **kwargs)

    def __str__(self):
        return (
            f"{self.registration.application_number} | "
            f"Day {self.day_number} ({self.report_date})"
        )
