# payments/models.py
from django.db import models
from django.contrib.auth.models import User
from django.utils import timezone
from decimal import Decimal
from profiles.models import IssuerProfile


class PaymentStatus(models.Model):
    name = models.CharField(max_length=100, unique=True)
    slug = models.SlugField(max_length=100, unique=True)
    description = models.TextField(null=True, blank=True)

    class Meta:
        verbose_name = "Payment Status"
        verbose_name_plural = "Payment Statuses"
        ordering = ["name"]

    def __str__(self):
        return self.name


class PaymentMethod(models.Model):
    name = models.CharField(max_length=100, unique=True)
    slug = models.SlugField(max_length=100, unique=True)
    is_active = models.BooleanField(default=True)
    description = models.TextField(null=True, blank=True)

    class Meta:
        verbose_name = "Payment Method"
        verbose_name_plural = "Payment Methods"
        ordering = ["name"]

    def __str__(self):
        return self.name


class Coupon(models.Model):
    DISCOUNT_TYPE_CHOICES = [
        ('fixed', 'Fixed Amount (MXN)'),
        ('percentage', 'Percentage (%)'),
    ]
    COLOR_CHOICES = [
        ('success', 'Green (Success)'),
        ('info', 'Blue (Info)'),
        ('warning', 'Yellow (Warning)'),
        ('danger', 'Red (Danger)'),
        ('primary', 'Blue (Primary)'),
        ('secondary', 'Gray (Secondary)'),
        ('dark', 'Dark'),
        ('light', 'Light'),
    ]

    code = models.CharField(
        max_length=50, unique=True, db_index=True,
        help_text='Uppercase code; stored and matched case-insensitively.'
    )
    description = models.TextField(blank=True)
    discount_type = models.CharField(
        max_length=20, choices=DISCOUNT_TYPE_CHOICES, default='fixed'
    )
    discount_value = models.DecimalField(max_digits=10, decimal_places=2)
    valid_from = models.DateTimeField(default=timezone.now)
    valid_until = models.DateTimeField(
        null=True, blank=True, help_text='Leave empty for no expiry.'
    )
    max_uses = models.PositiveIntegerField(
        null=True, blank=True, help_text='Leave empty for unlimited uses.'
    )
    times_used = models.PositiveIntegerField(default=0, editable=False)
    allowed_profiles = models.ManyToManyField(
        IssuerProfile, blank=True, related_name='coupons',
        help_text='Leave empty to allow all issuers.'
    )
    show_message = models.BooleanField(
        default=False,
        help_text='Show a custom message when this coupon is applied.'
    )
    message_text = models.CharField(max_length=500, blank=True)
    message_color = models.CharField(
        max_length=20, choices=COLOR_CHOICES, default='success'
    )
    is_public = models.BooleanField(
        default=False,
        help_text='Show on the public coupons page in the blog.'
    )
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    created_by = models.ForeignKey(
        User, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='coupons_created'
    )

    class Meta:
        verbose_name = "Coupon"
        verbose_name_plural = "Coupons"
        ordering = ['-created_at']

    def __str__(self):
        return f"{self.code} ({self.get_discount_display()})"

    def save(self, *args, **kwargs):
        self.code = self.code.upper()
        super().save(*args, **kwargs)

    def is_valid(self, issuer_profile=None):
        """Returns (bool, error_string). error_string is empty on success."""
        now = timezone.now()
        if not self.is_active:
            return False, "Este cupón no está activo."
        if self.valid_from and now < self.valid_from:
            return False, "Este cupón aún no es válido."
        if self.valid_until and now > self.valid_until:
            return False, "Este cupón ha expirado."
        if self.max_uses is not None and self.times_used >= self.max_uses:
            return False, "Este cupón ha alcanzado su límite de usos."
        if issuer_profile and self.allowed_profiles.exists():
            if not self.allowed_profiles.filter(id=issuer_profile.id).exists():
                return False, "Este cupón no aplica para tu cuenta."
        return True, ""

    def calculate_discount(self, subtotal: Decimal) -> Decimal:
        if self.discount_type == 'percentage':
            return (subtotal * self.discount_value / Decimal('100')).quantize(Decimal('0.01'))
        return min(self.discount_value, subtotal)

    def uses_remaining(self):
        if self.max_uses is None:
            return None
        return max(0, self.max_uses - self.times_used)

    def get_discount_display(self):
        if self.discount_type == 'percentage':
            return f"{self.discount_value}% off"
        return f"${self.discount_value} MXN off"

    def get_validity_string(self):
        if not self.valid_until:
            return "Sin fecha de expiración"
        now = timezone.now()
        delta = self.valid_until - now
        if delta.days > 1:
            return f"Válido por {delta.days} días más (hasta {self.valid_until.strftime('%d/%m/%Y')})"
        if delta.days == 1:
            return "Válido hasta mañana"
        hours = int(delta.total_seconds() // 3600)
        if hours > 0:
            return f"Válido por {hours} horas más"
        return "Expira en menos de 1 hora"


class Payment(models.Model):
    # SET_NULL (not CASCADE): payment records must survive user/issuer deletion to satisfy
    # the 10-year SAT/CFF tax-retention rule (project_context §24). Identity for the audit
    # trail is snapshotted in `metadata` (user_email, issuer_name) at checkout, so an
    # anonymized payment is still attributable.
    user = models.ForeignKey(
        User, on_delete=models.SET_NULL, null=True, blank=True, related_name='payments'
    )
    issuer_profile = models.ForeignKey(
        IssuerProfile, on_delete=models.SET_NULL, null=True, blank=True, related_name='payments'
    )
    cart_snapshot = models.JSONField(
        help_text='Estado del carrito al momento del pago'
    )
    subtotal = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal('0.00'))
    tax = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal('0.00'))
    total = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal('0.00'))
    status = models.ForeignKey(PaymentStatus, on_delete=models.PROTECT, related_name='payments')
    payment_method = models.ForeignKey(
        PaymentMethod, on_delete=models.PROTECT, related_name='payments'
    )
    order_id = models.CharField(
        max_length=255, null=True, blank=True, unique=True,
        help_text='ID de orden de MercadoPago'
    )
    preference_id = models.CharField(
        max_length=255, null=True, blank=True,
        help_text='ID de preferencia de MercadoPago (legacy)'
    )
    payment_id = models.CharField(
        max_length=255, null=True, blank=True,
        help_text='ID de pago de MercadoPago'
    )
    merchant_order_id = models.CharField(
        max_length=255, null=True, blank=True,
        help_text='ID de orden de comerciante'
    )
    idempotency_key = models.CharField(
        max_length=255, unique=True,
        help_text='Clave única para garantizar idempotencia'
    )
    created_date = models.DateTimeField(auto_now_add=True)
    paid_date = models.DateTimeField(null=True, blank=True)
    updated_date = models.DateTimeField(auto_now=True)
    includes_activation_fee = models.BooleanField(default=False)
    certificates_count = models.PositiveIntegerField(default=0)
    notes = models.TextField(null=True, blank=True)
    metadata = models.JSONField(
        null=True, blank=True, help_text='Información adicional del pago'
    )
    # Coupon fields
    coupon = models.ForeignKey(
        Coupon, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='payments'
    )
    coupon_code = models.CharField(
        max_length=50, blank=True,
        help_text='Snapshot of coupon code in case coupon is deleted.'
    )
    discount_amount = models.DecimalField(
        max_digits=10, decimal_places=2, default=Decimal('0.00')
    )
    # Set when another payment approved the same items — this payment is superseded.
    superseded_by = models.ForeignKey(
        'self', on_delete=models.SET_NULL, null=True, blank=True,
        related_name='superseded_payments',
        help_text='The approved payment that rendered this one unnecessary.'
    )

    class Meta:
        verbose_name = "Payment"
        verbose_name_plural = "Payments"
        ordering = ["-created_date"]
        indexes = [
            models.Index(fields=['order_id']),
            models.Index(fields=['idempotency_key']),
            models.Index(fields=['status', 'created_date']),
        ]

    def __str__(self):
        return f"Payment #{self.id} - {self.user.username} - ${self.total}"

    def mark_as_paid(self):
        if self.status.slug != 'approved':
            self.paid_date = timezone.now()
            approved_status = PaymentStatus.objects.get(slug='approved')
            self.status = approved_status
            self.save()

    def generate_idempotency_key(self):
        import uuid
        return f"{self.user.id}-{uuid.uuid4()}"


class IssuerPricing(models.Model):
    """Custom certificate emission price for high-volume issuers.
    When certificate_price is null, the platform default from settings is used.
    """
    issuer_profile = models.OneToOneField(
        IssuerProfile, on_delete=models.CASCADE, related_name='custom_pricing'
    )
    certificate_price = models.DecimalField(
        max_digits=10, decimal_places=2, null=True, blank=True,
        help_text='Leave empty to use the platform default (CERTIFICATE_EMISSION_FEE).'
    )
    notes = models.TextField(
        blank=True,
        help_text='Internal notes about the pricing agreement (e.g. volume commitment, contract date).'
    )
    created_by = models.ForeignKey(
        User, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='issuer_pricings_created'
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Issuer Custom Pricing"
        verbose_name_plural = "Issuer Custom Pricings"

    def __str__(self):
        price = f"${self.certificate_price}" if self.certificate_price else "default"
        return f"{self.issuer_profile.name} — {price}/cert"

    def get_certificate_price(self):
        """Returns the effective price per certificate for this issuer."""
        from django.conf import settings
        from decimal import Decimal
        if self.certificate_price is not None:
            return self.certificate_price
        return getattr(settings, 'CERTIFICATE_EMISSION_FEE', Decimal('35.00'))


class PaymentCertificateRel(models.Model):
    """Explicit FK between a Payment and each Certificate it covers.
    Created at checkout time so we can supersede duplicate pending payments later.
    """
    payment = models.ForeignKey(
        Payment, on_delete=models.CASCADE, related_name='certificate_rels'
    )
    certificate = models.ForeignKey(
        'certificates.Certificate', on_delete=models.CASCADE, related_name='payment_rels'
    )
    amount = models.DecimalField(
        max_digits=10, decimal_places=2,
        help_text='Price snapshotted at checkout time.'
    )

    class Meta:
        verbose_name = 'Payment–Certificate Relation'
        verbose_name_plural = 'Payment–Certificate Relations'
        unique_together = ('payment', 'certificate')

    def __str__(self):
        return f"Payment #{self.payment.id} → Cert #{self.certificate.id}"


class Transaction(models.Model):
    payment = models.ForeignKey(Payment, on_delete=models.CASCADE, related_name='transactions')
    transaction_type = models.CharField(max_length=50, help_text='charge, refund, chargeback')
    amount = models.DecimalField(max_digits=10, decimal_places=2)
    status = models.CharField(max_length=50)
    external_id = models.CharField(
        max_length=255, help_text='ID de la transacción en el proveedor'
    )
    raw_response = models.JSONField()
    created_date = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "Transaction"
        verbose_name_plural = "Transactions"
        ordering = ["-created_date"]

    def __str__(self):
        return f"Transaction {self.transaction_type} - {self.external_id}"
