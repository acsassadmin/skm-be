import uuid
from decimal import Decimal

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.utils import timezone
from django.utils.text import slugify
from django.core.validators import FileExtensionValidator

from .validators import validate_video_duration

User = get_user_model()


class Category(models.Model):
    name = models.CharField(max_length=120, unique=True)
    slug = models.SlugField(max_length=140, unique=True, blank=True)
    parent = models.ForeignKey(
        "self",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="subcategories",
    )
    description = models.TextField(blank=True)
    image = models.ImageField(upload_to="categories/", blank=True, null=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name_plural = "Categories"
        ordering = ["name"]

    def save(self, *args, **kwargs):
        if not self.slug:
            self.slug = slugify(self.name)
        super().save(*args, **kwargs)

    def __str__(self):
        return self.name


class ProductType(models.Model):
    name = models.CharField(max_length=500)

    def __str__(self):
        return self.name


class Product(models.Model):
    category = models.ForeignKey(
        Category, on_delete=models.PROTECT, related_name="products"
    )
    product_type = models.ForeignKey(
        ProductType,
        on_delete=models.PROTECT,
        related_name="products",
        null=True,
        blank=True,
    )
    name = models.CharField(max_length=200)
    slug = models.SlugField(max_length=220, unique=True, blank=True)
    sku = models.CharField(max_length=60, unique=True, db_index=True)
    hsn_code = models.CharField(max_length=20, blank=True)
    brand = models.CharField(max_length=100, blank=True)
    thumbnail_image = models.ImageField(
        upload_to="products/thumbnails/",
        blank=True,
        null=True,
    )
    short_description = models.CharField(max_length=300, blank=True)
    description = models.TextField()
    specifications = models.JSONField(default=list, blank=True)

    # Dual Pricing (Section 3.8) & GST (Section 3.6)
    customer_price = models.DecimalField(max_digits=10, decimal_places=2)
    dealer_price = models.DecimalField(max_digits=10, decimal_places=2)
    gst_rate = models.DecimalField(max_digits=5, decimal_places=2, default=18.00)

    # Inventory & Warranty (Sections 3.7 & 3.12)
    stock_quantity = models.PositiveIntegerField(default=0)
    low_stock_threshold = models.PositiveIntegerField(default=5)
    warranty_months = models.PositiveIntegerField(default=12)
    average_rating = models.DecimalField(
        max_digits=3,
        decimal_places=2,
        default=Decimal("0.00"),
    )
    view_count = models.PositiveBigIntegerField(default=0)
    review_count = models.PositiveIntegerField(default=0)

    is_featured = models.BooleanField(default=False)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["is_active", "-view_count"]),
            models.Index(fields=["is_active", "-average_rating", "-review_count"]),
        ]

    def save(self, *args, **kwargs):
        if not self.slug:
            base_slug = slugify(self.name)
            self.slug = f"{base_slug}-{self.sku.lower()}"
        super().save(*args, **kwargs)

    @property
    def in_stock(self) -> bool:
        return self.stock_quantity > 0

    @property
    def is_low_stock(self) -> bool:
        return 0 < self.stock_quantity <= self.low_stock_threshold

    def __str__(self):
        return f"{self.name} ({self.sku})"


class ProductImage(models.Model):
    product = models.ForeignKey(
        Product, on_delete=models.CASCADE, related_name="images"
    )
    image = models.ImageField(upload_to="products/images/")
    alt_text = models.CharField(max_length=150, blank=True)
    is_primary = models.BooleanField(default=False)
    display_order = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-is_primary", "display_order", "id"]

    def save(self, *args, **kwargs):
        if self.is_primary:
            ProductImage.objects.filter(product=self.product, is_primary=True).exclude(
                pk=self.pk
            ).update(is_primary=False)
        super().save(*args, **kwargs)


class ProductVideo(models.Model):
    product = models.ForeignKey(
        Product, on_delete=models.CASCADE, related_name="videos"
    )
    title = models.CharField(max_length=150)
    video_url = models.URLField(blank=True)
    # video_file = models.FileField(upload_to="products/videos/", blank=True, null=True)
    video_file = models.FileField(
        upload_to="products/videos/",
        blank=True,
        null=True,
        validators=[
            FileExtensionValidator(allowed_extensions=["mp4", "mov", "webm", "mkv"]),
            validate_video_duration,
        ],
    )
    created_at = models.DateTimeField(auto_now_add=True)


class Warranty(models.Model):
    class Status(models.TextChoices):
        ACTIVE = "ACTIVE", "Active"
        EXPIRED = "EXPIRED", "Expired"
        VOID = "VOID", "Void"
        CLAIMED = "CLAIMED", "Claimed"

    order_item = models.OneToOneField(
        "orders.OrderItem",
        on_delete=models.PROTECT,
        related_name="warranty",
        null=True,
        blank=True,
    )
    product = models.ForeignKey(
        Product,
        on_delete=models.PROTECT,
        related_name="warranties",
    )
    serial_number = models.CharField(max_length=100, blank=True, db_index=True)
    warranty_months = models.PositiveIntegerField(default=12)

    start_date = models.DateField()
    end_date = models.DateField(db_index=True)

    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.ACTIVE,
        db_index=True,
    )

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "catalogue_warranty"
        ordering = ["-created_at"]

    def __str__(self):
        ref = self.serial_number or f"Item#{self.order_item_id or self.pk}"
        return f"Warranty ({self.product.sku} - {ref})"


class WarrantyClaim(models.Model):
    class Status(models.TextChoices):
        OPEN = "OPEN", "Open"
        UNDER_REVIEW = "UNDER_REVIEW", "Under Review"
        APPROVED = "APPROVED", "Approved"
        REJECTED = "REJECTED", "Rejected"
        RESOLVED = "RESOLVED", "Resolved"

    class Resolution(models.TextChoices):
        PENDING = "PENDING", "Pending"
        REPAIRED = "REPAIRED", "Repaired"
        REPLACED = "REPLACED", "Replaced"
        REJECTED = "REJECTED", "Rejected"

    warranty = models.ForeignKey(
        Warranty,
        on_delete=models.PROTECT,
        related_name="claims",
    )
    claim_number = models.CharField(
        max_length=32,
        unique=True,
        db_index=True,
        editable=False,
    )
    issue_description = models.TextField()
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.OPEN,
        db_index=True,
    )
    resolution = models.CharField(
        max_length=20,
        choices=Resolution.choices,
        default=Resolution.PENDING,
    )
    replacement_serial = models.CharField(max_length=100, blank=True)

    reported_at = models.DateTimeField(auto_now_add=True)
    resolved_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "catalogue_warranty_claim"
        ordering = ["-reported_at"]

    def save(self, *args, **kwargs):
        if not self.claim_number:
            date_str = timezone.now().strftime("%Y%m%d")
            suffix = uuid.uuid4().hex[:6].upper()
            self.claim_number = f"CLM-{date_str}-{suffix}"
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.claim_number} ({self.warranty})"


class InventoryLog(models.Model):
    """
    Immutable audit ledger for every stock change (Section 3.7).
    """

    class TransactionType(models.TextChoices):
        OPENING_STOCK = "OPENING_STOCK", "Opening Stock"
        RESTOCK = "RESTOCK", "Purchase / Restock (+)"
        ORDER_DEDUCT = "ORDER_DEDUCT", "Order Placed (-)"
        ORDER_RESTORE = "ORDER_RESTORE", "Order Cancelled / Returned (+)"
        ADJUSTMENT = "ADJUSTMENT", "Manual Adjustment (+/-)"
        DAMAGED = "DAMAGED", "Damaged / Write-off (-)"
        EXCEL_IMPORT = "EXCEL_IMPORT", "Bulk Excel Sync"

    product = models.ForeignKey(
        Product, on_delete=models.CASCADE, related_name="inventory_logs"
    )
    transaction_type = models.CharField(
        max_length=20, choices=TransactionType.choices, db_index=True
    )
    quantity_change = models.IntegerField(
        help_text="Positive for stock added, negative for stock deducted."
    )
    stock_before = models.PositiveIntegerField()
    stock_after = models.PositiveIntegerField()
    reference_id = models.CharField(
        max_length=100,
        blank=True,
        db_index=True,
        help_text="Order number, PO number, or Excel batch reference.",
    )
    notes = models.CharField(max_length=255, blank=True)
    performed_by = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="inventory_actions",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at", "-id"]

    def __str__(self):
        sign = "+" if self.quantity_change > 0 else ""
        return f"{self.product.sku} | {self.transaction_type} ({sign}{self.quantity_change})"


class ProductReview(models.Model):
    class Status(models.TextChoices):
        PENDING = "PENDING", "Pending"
        APPROVED = "APPROVED", "Approved"
        REJECTED = "REJECTED", "Rejected"

    product = models.ForeignKey(
        Product,
        on_delete=models.CASCADE,
        related_name="reviews",
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="reviews",
    )
    order_item = models.OneToOneField(
        "orders.OrderItem",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="review",
    )

    rating = models.PositiveSmallIntegerField(
        validators=[MinValueValidator(1), MaxValueValidator(5)]
    )
    title = models.CharField(max_length=150, blank=True)
    comment = models.TextField(blank=True)

    is_verified_purchase = models.BooleanField(default=False, db_index=True)
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.PENDING,
        db_index=True,
    )
    admin_reply = models.TextField(blank=True)
    replied_at = models.DateTimeField(null=True, blank=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["product", "user"],
                name="unique_user_product_review",
            )
        ]

    def __str__(self):
        return f"{self.product.name} - {self.rating}★ by {self.user.email}"


class ReviewImage(models.Model):
    review = models.ForeignKey(
        ProductReview,
        on_delete=models.CASCADE,
        related_name="images",
    )
    image = models.ImageField(upload_to="reviews/images/")
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"Image for review #{self.review_id}"
