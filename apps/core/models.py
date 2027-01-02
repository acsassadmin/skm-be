from django.db import models
from django.conf import settings
from django.utils import timezone
from datetime import timedelta


class Contact(models.Model):
    full_name = models.CharField(max_length=150)
    email_address = models.EmailField()
    message = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "Contact Message"
        verbose_name_plural = "Contact Messages"

    def __str__(self):
        return f"{self.full_name} ({self.email_address})"


class Enquiry(models.Model):
    REFERRAL_CHOICES = [
        ("google", "Google / Search Engine"),
        ("social_media", "Social Media"),
        ("referral", "Friend / Colleague Referral"),
        ("advertisement", "Online Advertisement"),
        ("other", "Other"),
    ]

    SUBJECT_CHOICES = [
        ("product_enquiry", "Product enquiry"),
        ("custom_engineering_project", "Custom engineering project"),
        ("training_internship", "Training / internship"),
        ("institutional_collaboration", "Institutional collaboration"),
        ("service_maintenance", "Service & maintenance"),
        ("other", "Other"),
    ]

    full_name = models.CharField(max_length=150)
    email_address = models.EmailField()
    phone_number = models.CharField(max_length=20)
    company_name = models.CharField(
        max_length=200, blank=True, help_text="Optional: Company or Organization Name"
    )
    subject = models.CharField(
        max_length=100,
        choices=SUBJECT_CHOICES,
    )
    message = models.TextField()
    how_did_you_hear_about_us = models.CharField(
        max_length=50,
        choices=REFERRAL_CHOICES,
        blank=True,
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "Enquiry"
        verbose_name_plural = "Enquiries"

    def __str__(self):
        return f"{self.subject} - {self.full_name}"

class AnnouncementQuerySet(models.QuerySet):
    def sync_expired_landing_pages(self):
        cutoff = timezone.now() - timedelta(hours=24)
        self.filter(
            show_landing_page=True,
            landing_page_activated_at__lte=cutoff,
        ).update(show_landing_page=False, landing_page_activated_at=None)

    def active_on_landing_page(self):
        self.sync_expired_landing_pages()
        return self.filter(show_landing_page=True)


class Announcement(models.Model):
    subject = models.CharField(max_length=255)
    title = models.CharField(max_length=255)
    announcement = models.TextField()
    recipients = models.JSONField(default=list)
    badge_text = models.CharField(max_length=100, default="Announcement")
    action_url = models.URLField(blank=True, null=True)
    action_text = models.CharField(max_length=100, default="Learn More")
    show_landing_page = models.BooleanField(default=False)
    landing_page_activated_at = models.DateTimeField(blank=True, null=True)
    created_at = models.DateTimeField(auto_now_add=True)

    objects = AnnouncementQuerySet.as_manager()
    
    def save(self, *args, **kwargs):
        if self.show_landing_page:
            # Set activation timestamp only when first enabled (or if missing)
            if not self.landing_page_activated_at:
                self.landing_page_activated_at = timezone.now()
            # If re-saved after 24 hours have already passed, deactivate it
            elif timezone.now() - self.landing_page_activated_at >= timedelta(hours=24):
                self.show_landing_page = False
                self.landing_page_activated_at = None
        else:
            self.landing_page_activated_at = None

        super().save(*args, **kwargs)

    @property
    def is_landing_page_active(self) -> bool:
        if not self.show_landing_page or not self.landing_page_activated_at:
            return False
        return (timezone.now() - self.landing_page_activated_at) < timedelta(hours=24)
    
    def __str__(self):
        return self.title


class UserActivity(models.Model):
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, 
        on_delete=models.SET_NULL, 
        null=True, 
        db_index=True
    )
    action = models.CharField(max_length=100)  # e.g., "LOGIN", "LOGOUT", "POST /invoices/"
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    timestamp = models.DateTimeField(auto_now_add=True, db_index=True)

    def __str__(self):
        return f"{self.user} - {self.action} ({self.timestamp})"
