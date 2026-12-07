from django.db import models
from django.utils.text import slugify
from decimal import Decimal

class Department(models.Model):
    name = models.CharField(max_length=150, unique=True)  # e.g., Computer Science and Engineering
    code = models.CharField(max_length=20, unique=True, blank=True)  # e.g., CSE, ECE, MECH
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
            initials = "".join(word[0] for word in self.name.split() if word[0].isalpha()).upper()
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
    project_code = models.CharField(max_length=60, unique=True, db_index=True)  # e.g., PRJ-CSE-001
    project_type = models.CharField(
        max_length=20, choices=ProjectType.choices, default=ProjectType.FINAL_YEAR
    )
    domain = models.CharField(max_length=120, blank=True)  # e.g., IoT, AI/ML, Embedded, Web, Robotics
    difficulty_level = models.CharField(
        max_length=20, choices=DifficultyLevel.choices, default=DifficultyLevel.INTERMEDIATE
    )

    thumbnail_image = models.ImageField(
        upload_to="academics/projects/thumbnails/",
        blank=True,
        null=True,
    )
    short_description = models.CharField(max_length=300, blank=True)
    abstract = models.TextField(help_text="Detailed project abstract & problem statement")
    description = models.TextField(blank=True, help_text="System architecture, working methodology & features")
    tech_stack = models.JSONField(default=list, blank=True)  # e.g., ["Python", "ESP32", "React", "MQTT"]
    deliverables = models.JSONField(default=list, blank=True)  # e.g., ["Source Code", "Circuit Diagram", "IEEE Paper", "PPT"]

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
        total = sum(
            (item.unit_cost * item.quantity) for item in self.components.all()
        )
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
    specification = models.CharField(max_length=255, blank=True)  # e.g., 3.3V Wi-Fi + Bluetooth Dual Core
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
            ProjectImage.objects.filter(
                project=self.project, is_primary=True
            ).exclude(pk=self.pk).update(is_primary=False)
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


