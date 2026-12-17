import datetime
from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models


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
            raise ValidationError({"valid_until": "Valid until date cannot be earlier than valid from date."})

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
