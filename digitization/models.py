# digitization/models.py
import uuid
from django.db import models
from django.contrib.auth.models import User
from django.utils import timezone
from decimal import Decimal

from profiles.models import RecipientProfile
from payments.models import PaymentStatus, PaymentMethod


class DigitizationOrderType(models.Model):
    """Reference data: individual ($40) or bundle ($350 for 10)."""
    name = models.CharField(max_length=100, unique=True)
    slug = models.SlugField(max_length=100, unique=True)
    price = models.DecimalField(max_digits=10, decimal_places=2)
    max_items = models.PositiveIntegerField(default=1)
    description = models.TextField(blank=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        verbose_name = "Digitization Order Type"
        verbose_name_plural = "Digitization Order Types"
        ordering = ["price"]

    def __str__(self):
        return f"{self.name} (${self.price})"


class DigitizationPayment(models.Model):
    """Payment record for certificate digitization orders (recipient-side product)."""
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='digitization_payments')
    recipient_profile = models.ForeignKey(
        RecipientProfile, on_delete=models.CASCADE, related_name='digitization_payments'
    )
    order_type = models.ForeignKey(
        DigitizationOrderType, on_delete=models.PROTECT, related_name='payments'
    )
    cart_snapshot = models.JSONField(help_text='Snapshot of items and prices at checkout time.')
    subtotal = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal('0.00'))
    total = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal('0.00'))
    status = models.ForeignKey(PaymentStatus, on_delete=models.PROTECT, related_name='digitization_payments')
    payment_method = models.ForeignKey(
        PaymentMethod, on_delete=models.PROTECT, related_name='digitization_payments'
    )
    order_id = models.CharField(max_length=255, null=True, blank=True, unique=True)
    payment_id = models.CharField(max_length=255, null=True, blank=True)
    idempotency_key = models.CharField(max_length=255, unique=True)
    created_at = models.DateTimeField(auto_now_add=True)
    paid_at = models.DateTimeField(null=True, blank=True)
    metadata = models.JSONField(null=True, blank=True)

    class Meta:
        verbose_name = "Digitization Payment"
        verbose_name_plural = "Digitization Payments"
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=['order_id']),
            models.Index(fields=['idempotency_key']),
            models.Index(fields=['status', 'created_at']),
        ]

    def __str__(self):
        return f"DigitizationPayment #{self.id} — {self.user.email} — ${self.total}"

    @staticmethod
    def generate_idempotency_key(user_id):
        return f"dig-{user_id}-{uuid.uuid4()}"


class DigitizedCertificate(models.Model):
    """
    A physical certificate that has been uploaded for digitization.
    Published immediately on payment but flagged as pending_review.
    Staff may contact the recipient if a higher-quality file is needed.
    This is NOT a verification process — it is purely digitization.
    """
    REVIEW_STATUS_CHOICES = [
        ('pending_review', 'Pending Review'),
        ('reviewed', 'Reviewed'),
        ('needs_resubmission', 'Needs Resubmission'),
    ]

    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='digitized_certificates')
    recipient_profile = models.ForeignKey(
        RecipientProfile, on_delete=models.CASCADE, related_name='digitized_certificates'
    )
    payment = models.ForeignKey(
        DigitizationPayment, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='certificates'
    )

    # Certificate details provided by the recipient
    title = models.CharField(max_length=255, help_text='Name of the course or certification.')
    issuer_name = models.CharField(max_length=255, help_text='Name of the institution that issued the physical cert.')
    issue_date = models.DateField(null=True, blank=True)
    expiration_date = models.DateField(null=True, blank=True)
    description = models.TextField(blank=True)

    # Uploaded file (PDF, image, HTML, etc.)
    file = models.FileField(upload_to='digitization/certificates/')

    # Contact info for staff follow-up (not shared with issuers)
    contact_email = models.EmailField(help_text='Email for staff to contact if higher quality is needed.')
    contact_phone = models.CharField(max_length=30, blank=True)

    # Status flags
    is_published = models.BooleanField(
        default=False,
        help_text='Set to True once payment is approved. Certificate becomes publicly visible.'
    )
    review_status = models.CharField(
        max_length=30, choices=REVIEW_STATUS_CHOICES, default='pending_review'
    )
    staff_notes = models.TextField(
        blank=True,
        help_text='Internal notes added by staff during review. Not shown to recipient.'
    )
    created_at = models.DateTimeField(default=timezone.now)
    published_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        verbose_name = "Digitized Certificate"
        verbose_name_plural = "Digitized Certificates"
        ordering = ["-created_at"]

    def __str__(self):
        return f"#{self.id} — {self.title} ({self.issuer_name})"

    def publish(self):
        """Mark certificate as published (called on payment approval)."""
        if not self.is_published:
            self.is_published = True
            self.published_at = timezone.now()
            self.save(update_fields=["is_published", "published_at"])
