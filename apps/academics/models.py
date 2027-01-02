import datetime
from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
import io
import uuid
import qrcode
from django.core.files.base import ContentFile
from django.urls import reverse
from django.utils import timezone

class College(models.Model):
    college_code = models.CharField(max_length=50, unique=True, blank=True)
    name = models.CharField(max_length=191, db_index=True)
    affiliation_university = models.CharField(max_length=191, blank=True, default="")
    city = models.CharField(max_length=100, db_index=True)
    state = models.CharField(max_length=100, default="Tamil Nadu")
    pincode = models.CharField(max_length=15, blank=True, default="")
    address = models.TextField(blank=True, default="")
    website = models.URLField(max_length=255, blank=True, default="")

    # Primary College SPOC / Placement Officer / HoD Details (no login required)
    coordinator_name = models.CharField(max_length=150)
    coordinator_designation = models.CharField(max_length=120, blank=True, default="")
    coordinator_email = models.EmailField(max_length=191)
    coordinator_phone = models.CharField(max_length=20)

    # Optional link to a FACULTY User account (used later if college logs in)
    faculty_user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="managed_colleges",
    )

    is_active = models.BooleanField(default=True, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "academics_college"
        ordering = ["-created_at"]

    def save(self, *args, **kwargs):
        super().save(*args, **kwargs)
        if not self.college_code:
            year = datetime.date.today().year
            self.college_code = f"CLG-{year}-{self.pk:04d}"
            super().save(update_fields=["college_code"])

    def __str__(self):
        return f"{self.college_code} - {self.name}"


class CollegeMoU(models.Model):
    class MoUStatus(models.TextChoices):
        DRAFT = "DRAFT", "Draft"
        ACTIVE = "ACTIVE", "Active"
        EXPIRED = "EXPIRED", "Expired"
        TERMINATED = "TERMINATED", "Terminated"
        RENEWED = "RENEWED", "Renewed"

    college = models.ForeignKey(
        College,
        on_delete=models.CASCADE,
        related_name="mous",
    )
    mou_number = models.CharField(max_length=80, unique=True, blank=True)
    title = models.CharField(max_length=191)
    # e.g. ["FINAL_YEAR_PROJECTS", "INTERNSHIPS", "FDP", "GUEST_LECTURES", "WORKSHOPS"]
    scope_areas = models.JSONField(default=list, blank=True)

    signed_date = models.DateField(null=True, blank=True)
    valid_from = models.DateField()
    valid_until = models.DateField()

    status = models.CharField(
        max_length=20,
        choices=MoUStatus.choices,
        default=MoUStatus.ACTIVE,
        db_index=True,
    )
    mou_document = models.FileField(
        upload_to="academics/mous/%Y/%m/",
        null=True,
        blank=True,
    )
    terms_summary = models.TextField(blank=True, default="")

    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="created_mous",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "academics_college_mou"
        ordering = ["-valid_from", "-created_at"]

    def clean(self):
        if self.valid_from and self.valid_until and self.valid_until < self.valid_from:
            raise ValidationError(
                {
                    "valid_until": "Valid until date cannot be earlier than valid from date."
                }
            )

    def save(self, *args, **kwargs):
        self.full_clean()
        super().save(*args, **kwargs)
        if not self.mou_number:
            year = (self.signed_date or self.valid_from or datetime.date.today()).year
            self.mou_number = f"SKM/MOU/{year}/{self.pk:04d}"
            super().save(update_fields=["mou_number"])

    @property
    def is_currently_valid(self):
        today = datetime.date.today()
        return (
            self.status == self.MoUStatus.ACTIVE
            and self.valid_from <= today <= self.valid_until
        )

    def __str__(self):
        return f"{self.mou_number} ({self.college.name})"


# FDP and guest lecture models


class AcademicEvent(models.Model):
    class EventType(models.TextChoices):
        FDP = "FDP", "Faculty Development Program (FDP)"
        GUEST_LECTURE = "GUEST_LECTURE", "Guest Lecture"
        WORKSHOP = "WORKSHOP", "Technical Workshop"
        HANDS_ON_TRAINING = "HANDS_ON_TRAINING", "Hands-on Training"

    class EventMode(models.TextChoices):
        ONLINE = "ONLINE", "Online"
        ON_COLLEGE_CAMPUS = "ON_COLLEGE_CAMPUS", "On College Campus"
        ON_COMPANY_CAMPUS = "ON_COMPANY_CAMPUS", "On Company Campus"
        HYBRID = "HYBRID", "Hybrid"
    class FundType(models.TextChoices):
        SELF_FUNDED = "SELF_FUNDED", "Self-Funded / Participant Fee"
        COLLEGE_FUNDED = "COLLEGE_FUNDED", "College Sponsored / Funded"
        GOVT_FUNDED = "GOVT_FUNDED", "Government Funded (AICTE / TNSDC / MSME)"
        SKM_SPONSORED = "SKM_SPONSORED", "SKM Electronics Sponsored (Free)"
        INDUSTRY_SPONSORED = "INDUSTRY_SPONSORED", "Industry / CSR Sponsored"
        OTHER = "OTHER", "Other"
    class EventStatus(models.TextChoices):
        DRAFT = "DRAFT", "Draft"
        UPCOMING = "UPCOMING", "Upcoming (Open for Registration)"
        ONGOING = "ONGOING", "Ongoing"
        COMPLETED = "COMPLETED", "Completed"
        WAITING_FOR_APPROVAL = "WAITING_FOR_APPROVAL", "Waiting for Approval"

    event_code = models.CharField(max_length=50, unique=True, blank=True)
    title = models.CharField(max_length=191, db_index=True)
    event_type = models.CharField(
        max_length=25,
        choices=EventType.choices,
        default=EventType.FDP,
        db_index=True,
    )
    department = models.CharField(max_length=120, blank=True, default="", db_index=True)
    description = models.TextField(blank=True, default="")
    fund_type = models.CharField(
        max_length=30,
        choices=FundType.choices,
        default=FundType.SELF_FUNDED,
        db_index=True,
    )
    # Resource Person / Speaker Details
    speaker_name = models.CharField(max_length=150)
    speaker_designation = models.CharField(max_length=150, blank=True, default="")
    speaker_organization = models.CharField(max_length=150, default="SKM Electronics")

    # Schedule & Venue
    mode = models.CharField(
        max_length=25,
        choices=EventMode.choices,
        default=EventMode.ON_COLLEGE_CAMPUS,
        db_index=True,
    )
    venue_or_meeting_link = models.CharField(max_length=255, blank=True, default="")
    start_datetime = models.DateTimeField(db_index=True)
    end_datetime = models.DateTimeField()
    registration_deadline = models.DateTimeField(null=True, blank=True)

    # Capacity & Host College (optional if conducted at a partner college)
    max_participants = models.PositiveIntegerField(default=100)
    college = models.ForeignKey(
        College,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="hosted_events",
    )
    banner_image = models.ImageField(
        upload_to="academics/events/%Y/%m/",
        null=True,
        blank=True,
    )
    brochure = models.FileField(
        upload_to="academics/events/brochures/%Y/%m/",
        null=True,
        blank=True,
    )

    status = models.CharField(
        max_length=25,
        choices=EventStatus.choices,
        default=EventStatus.UPCOMING,
        db_index=True,
    )
    is_active = models.BooleanField(default=True, db_index=True)

    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="created_academic_events",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "academics_event"
        ordering = ["-start_datetime", "-created_at"]

    def clean(self):
        if (
            self.start_datetime
            and self.end_datetime
            and self.end_datetime < self.start_datetime
        ):
            raise ValidationError(
                {
                    "end_datetime": "End date/time cannot be earlier than start date/time."
                }
            )
        if (
            self.registration_deadline
            and self.start_datetime
            and self.registration_deadline > self.start_datetime
        ):
            raise ValidationError(
                {
                    "registration_deadline": "Registration deadline cannot be after the event start time."
                }
            )

    def save(self, *args, **kwargs):
        self.full_clean()
        super().save(*args, **kwargs)
        if not self.event_code:
            year = (
                self.start_datetime.year
                if self.start_datetime
                else datetime.date.today().year
            )
            self.event_code = f"EVT-{year}-{self.pk:04d}"
            super().save(update_fields=["event_code"])

    def __str__(self):
        return f"{self.event_code} - {self.title}"


class AcademicEventRegistration(models.Model):
    class ParticipantType(models.TextChoices):
        FACULTY = "FACULTY", "Faculty / Professor"
        STUDENT = "STUDENT", "Student"
        INDUSTRY = "INDUSTRY", "Industry / Other"

    class RegistrationStatus(models.TextChoices):
        REGISTERED = "REGISTERED", "Registered"
        CANCELLED = "CANCELLED", "Cancelled"

    registration_code = models.CharField(max_length=50, unique=True, blank=True)
    event = models.ForeignKey(
        AcademicEvent,
        on_delete=models.CASCADE,
        related_name="registrations",
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="event_registrations",
    )

    # Participant Snapshot (supports both logged-in users & direct external registration)
    participant_name = models.CharField(max_length=150)
    participant_email = models.EmailField(max_length=191, db_index=True)
    participant_phone = models.CharField(max_length=20)
    participant_type = models.CharField(
        max_length=20,
        choices=ParticipantType.choices,
        default=ParticipantType.FACULTY,
    )
    college_name = models.CharField(max_length=191)
    department = models.CharField(max_length=120, blank=True, default="")
    designation_or_roll_no = models.CharField(max_length=100, blank=True, default="")
    university_roll_no = models.CharField(
        max_length=60,
        blank=True,
        default="",
        db_index=True,
        help_text="University registration / roll number (for students)",
    )
    status = models.CharField(
        max_length=20,
        choices=RegistrationStatus.choices,
        default=RegistrationStatus.REGISTERED,
        db_index=True,
    )

    registered_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "academics_event_registration"
        ordering = ["-registered_at"]
        unique_together = ("event", "participant_email")

    def save(self, *args, **kwargs):
        super().save(*args, **kwargs)
        if not self.registration_code:
            year = datetime.date.today().year
            self.registration_code = f"REG-{year}-{self.pk:04d}"
            super().save(update_fields=["registration_code"])

    def __str__(self):
        return f"{self.registration_code} - {self.participant_name} ({self.event.event_code})"


PREFIX_MAP = {
    "FDP": "FDP",
    "GUEST_LECTURE": "GL",
    "WORKSHOP": "WS",
    "HANDS_ON_TRAINING": "TRN",
}
class AcademicEventCertificate(models.Model):
    """QR-code verifiable completion/participation certificate for FDP, Guest Lectures, and Workshops."""

    registration = models.OneToOneField(
        AcademicEventRegistration,
        on_delete=models.CASCADE,
        related_name="certificate",
    )
    event = models.ForeignKey(
        AcademicEvent,
        on_delete=models.CASCADE,
        related_name="certificates",
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="academic_event_certificates",
    )

    certificate_number = models.CharField(
        max_length=40, unique=True, db_index=True, blank=True
    )
    verification_token = models.UUIDField(
        default=uuid.uuid4, unique=True, editable=False, db_index=True
    )
    issued_date = models.DateField(default=timezone.localdate)
    issued_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="issued_academic_event_certificates",
    )

    qr_code = models.ImageField(
        upload_to="academics/certificates/qr/", blank=True, null=True
    )
    certificate_pdf = models.FileField(
        upload_to="academics/certificates/pdfs/", blank=True, null=True
    )
    is_revoked = models.BooleanField(default=False)
    remarks = models.CharField(max_length=255, blank=True, default="")

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "academics_event_certificate"
        ordering = ["-issued_date", "-created_at"]

    def get_verification_url(self, base_url="http://127.0.0.1:8001"):
        path = reverse(
            "verify-academic-event-certificate",
            kwargs={"token": self.verification_token},
        )
        return f"{base_url.rstrip('/')}{path}"

    def generate_qr_image(self, base_url="http://127.0.0.1:8001"):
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
        if self.registration_id:
            if not self.event_id:
                self.event = self.registration.event
            if not self.user_id and self.registration.user_id:
                self.user = self.registration.user

        if not self.certificate_number:
            year = timezone.now().year
            prefix =  PREFIX_MAP.get(self.event.event_type, "EVT") if self.event_id else "EVT"
            short_uid = uuid.uuid4().hex[:6].upper()
            self.certificate_number = f"CERT-{prefix}-{year}-{short_uid}"
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.certificate_number} - {self.registration.participant_name}"


class CampusEventRequest(models.Model):
    class TargetAudience(models.TextChoices):
        FACULTY = "FACULTY", "Faculty Members"
        STUDENTS = "STUDENTS", "Students"
        BOTH = "BOTH", "Both Faculty & Students"

    class RequestStatus(models.TextChoices):
        PENDING = "PENDING", "Pending Review"
        APPROVED = "APPROVED", "Approved"
        SCHEDULED = "SCHEDULED", "Scheduled"
        REJECTED = "REJECTED", "Rejected"

    request_code = models.CharField(max_length=50, unique=True, blank=True)
    college = models.ForeignKey(
        College,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="event_requests",
    )
    requested_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="submitted_event_requests",
    )

    college_name = models.CharField(max_length=191)
    contact_person_name = models.CharField(max_length=150)
    contact_email = models.EmailField(max_length=191)
    contact_phone = models.CharField(max_length=20)

    event_type = models.CharField(
        max_length=25,
        choices=AcademicEvent.EventType.choices,
        default=AcademicEvent.EventType.GUEST_LECTURE,
    )
    proposed_topic = models.CharField(max_length=191)
    department = models.CharField(max_length=120, blank=True, default="")
    target_audience = models.CharField(
        max_length=20,
        choices=TargetAudience.choices,
        default=TargetAudience.STUDENTS,
    )
    expected_participants = models.PositiveIntegerField(default=50)
    preferred_date = models.DateField()
    mode = models.CharField(
        max_length=20,
        choices=AcademicEvent.EventMode.choices,
        default=AcademicEvent.EventMode.ON_COLLEGE_CAMPUS,
    )
    remarks = models.TextField(blank=True, default="")

    # Admin Review & Conversion
    status = models.CharField(
        max_length=20,
        choices=RequestStatus.choices,
        default=RequestStatus.PENDING,
        db_index=True,
    )
    admin_remarks = models.TextField(blank=True, default="")
    linked_event = models.OneToOneField(
        AcademicEvent,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="source_request",
    )

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "academics_campus_event_request"
        ordering = ["-created_at"]

    def save(self, *args, **kwargs):
        super().save(*args, **kwargs)
        if not self.request_code:
            year = datetime.date.today().year
            self.request_code = f"REQ-{year}-{self.pk:04d}"
            super().save(update_fields=["request_code"])

    def __str__(self):
        return f"{self.request_code} - {self.college_name} ({self.proposed_topic})"


# government traininig programme information
class GovtTrainingProgramme(models.Model):
    class SchemeCategory(models.TextChoices):
        NAAN_MUDHALVAN = "NAAN_MUDHALVAN", "Naan Mudhalvan (Tamil Nadu)"
        AICTE = "AICTE", "AICTE Training / ATAL"
        MSME = "MSME", "MSME Skill Development"
        SKILL_INDIA = "SKILL_INDIA", "Skill India / PMKVY / NSDC"
        NIELIT = "NIELIT", "NIELIT / MeitY"
        TNSDC = "TNSDC", "TNSDC (Tamil Nadu Skill Development)"
        OTHER = "OTHER", "Other Central / State Govt Scheme"

    class ProgrammeMode(models.TextChoices):
        ONLINE = "ONLINE", "Online"
        OFFLINE = "OFFLINE", "Offline / Classroom"
        HYBRID = "HYBRID", "Hybrid"

    class ProgrammeStatus(models.TextChoices):
        UPCOMING = "UPCOMING", "Upcoming"
        OPEN = "OPEN", "Open for Application"
        ONGOING = "ONGOING", "Ongoing"
        CLOSED = "CLOSED", "Closed"

    programme_code = models.CharField(max_length=50, unique=True, blank=True)
    title = models.CharField(max_length=191, db_index=True)
    scheme_category = models.CharField(
        max_length=30,
        choices=SchemeCategory.choices,
        default=SchemeCategory.OTHER,
        db_index=True,
    )
    organizing_body = models.CharField(
        max_length=191,
        help_text="e.g. TNSDC, MSME-DI Chennai, AICTE, NIELIT Chennai",
    )
    department_or_domain = models.CharField(
        max_length=120,
        blank=True,
        default="",
        db_index=True,
        help_text="e.g. Embedded Systems, IoT, VLSI, EV Technology, ECE/EEE",
    )

    summary = models.TextField(blank=True, default="")
    eligibility_criteria = models.TextField(
        blank=True,
        default="",
        help_text="e.g. Final-year B.E./B.Tech ECE/EEE students or Diploma holders",
    )
    benefits_and_certification = models.TextField(
        blank=True,
        default="",
        help_text="e.g. Free Govt-certified training, stipend details, placement support",
    )

    mode = models.CharField(
        max_length=20,
        choices=ProgrammeMode.choices,
        default=ProgrammeMode.OFFLINE,
        db_index=True,
    )
    venue_or_location = models.CharField(max_length=191, blank=True, default="")
    duration_text = models.CharField(
        max_length=100,
        blank=True,
        default="",
        help_text="e.g. 6 Weeks / 120 Hours",
    )
    is_free_of_cost = models.BooleanField(default=True)
    fee_details = models.CharField(
        max_length=150, blank=True, default="Free (Govt Sponsored)"
    )

    application_deadline = models.DateField(null=True, blank=True, db_index=True)
    start_date = models.DateField(null=True, blank=True)
    end_date = models.DateField(null=True, blank=True)

    official_portal_url = models.URLField(max_length=255, blank=True, default="")
    brochure_pdf = models.FileField(
        upload_to="academics/govt_programmes/%Y/%m/",
        null=True,
        blank=True,
    )

    # Optional SKM Contact Person if SKM Electronics is a training partner / facilitator
    skm_contact_person = models.CharField(max_length=150, blank=True, default="")
    skm_contact_phone = models.CharField(max_length=20, blank=True, default="")

    status = models.CharField(
        max_length=20,
        choices=ProgrammeStatus.choices,
        default=ProgrammeStatus.OPEN,
        db_index=True,
    )
    is_featured = models.BooleanField(default=False, db_index=True)
    is_active = models.BooleanField(default=True, db_index=True)

    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="created_govt_programmes",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "academics_govt_training_programme"
        ordering = ["-is_featured", "-created_at"]

    def clean(self):
        if self.start_date and self.end_date and self.end_date < self.start_date:
            raise ValidationError(
                {"end_date": "End date cannot be earlier than start date."}
            )

    def save(self, *args, **kwargs):
        self.full_clean()
        super().save(*args, **kwargs)
        if not self.programme_code:
            year = datetime.date.today().year
            self.programme_code = f"GOVT-{year}-{self.pk:04d}"
            super().save(update_fields=["programme_code"])

    def __str__(self):
        return f"{self.programme_code} - {self.title}"

    


class JournalPublication(models.Model):
    class Status(models.TextChoices):
        PENDING = "PENDING", "Pending Approval"
        APPROVED = "APPROVED", "Approved"
        REJECTED = "REJECTED", "Rejected"

    submitted_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="journal_publications",
    )
    title = models.CharField(max_length=500)
    authors = models.CharField(max_length=500)
    journal_name = models.CharField(max_length=255)
    volume = models.CharField(max_length=50, blank=True, default="")
    issue = models.CharField(max_length=50, blank=True, default="")
    pages = models.CharField(max_length=50, blank=True, default="")
    publication_date = models.DateField(null=True, blank=True)
    doi = models.CharField(max_length=255, blank=True, default="")
    issn = models.CharField(max_length=50, blank=True, default="")
    publication_url = models.URLField(blank=True, default="")
    abstract = models.TextField(blank=True, default="")
    indexing = models.CharField(max_length=255, blank=True, default="")

    # Approval workflow fields
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.PENDING,
        db_index=True,
    )
    admin_remarks = models.TextField(blank=True, default="")
    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="reviewed_journal_publications",
    )
    reviewed_at = models.DateTimeField(null=True, blank=True)

    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-publication_date", "-created_at"]

    def __str__(self):
        return f"{self.title} ({self.status})"


class UserPublicationRestriction(models.Model):
    """Tracks users blocked by admin from submitting journal publications."""
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="publication_restriction",
    )
    is_restricted = models.BooleanField(default=True)
    reason = models.TextField(blank=True, default="")
    restricted_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="restricted_publication_users",
    )
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"{self.user} - Restricted: {self.is_restricted}"
    
class Tender(models.Model):
    STATUS_CHOICES = [
        ("OPEN", "Open"),
        ("UPCOMING", "Upcoming"),
        ("CLOSED", "Closed"),
    ]

    tender_number = models.CharField(max_length=100, unique=True)
    title = models.CharField(max_length=255)
    issuing_authority = models.CharField(max_length=255, blank=True)
    estimated_value = models.DecimalField(max_digits=14, decimal_places=2, null=True, blank=True)
    submission_deadline = models.DateField(null=True, blank=True)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default="OPEN")
    document = models.FileField(upload_to="tenders/documents/", null=True, blank=True)
    description = models.TextField(blank=True)
    is_active = models.BooleanField(default=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.tender_number} - {self.title}"