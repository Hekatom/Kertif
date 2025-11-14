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


# payments/models.py - Actualizar el modelo Payment

class Payment(models.Model):
    user = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name='payments'
    )
    
    issuer_profile = models.ForeignKey(
        IssuerProfile,
        on_delete=models.CASCADE,
        related_name='payments'
    )
    
    # Snapshot del carrito (JSON)
    cart_snapshot = models.JSONField(
        help_text='Estado del carrito al momento del pago'
    )
    
    # Montos
    subtotal = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=Decimal('0.00')
    )
    
    tax = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=Decimal('0.00')
    )
    
    total = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=Decimal('0.00')
    )
    
    # Estado y método
    status = models.ForeignKey(
        PaymentStatus,
        on_delete=models.PROTECT,
        related_name='payments'
    )
    
    payment_method = models.ForeignKey(
        PaymentMethod,
        on_delete=models.PROTECT,
        related_name='payments'
    )
    
    # IDs externos (MercadoPago Orders)
    order_id = models.CharField(
        max_length=255,
        null=True,
        blank=True,
        unique=True,  # IMPORTANTE para idempotencia
        help_text='ID de orden de MercadoPago'
    )
    
    preference_id = models.CharField(
        max_length=255,
        null=True,
        blank=True,
        help_text='ID de preferencia de MercadoPago (legacy)'
    )
    
    payment_id = models.CharField(
        max_length=255,
        null=True,
        blank=True,
        help_text='ID de pago de MercadoPago'
    )
    
    merchant_order_id = models.CharField(
        max_length=255,
        null=True,
        blank=True,
        help_text='ID de orden de comerciante'
    )
    
    # Idempotency key para evitar pagos duplicados
    idempotency_key = models.CharField(
        max_length=255,
        unique=True,
        help_text='Clave única para garantizar idempotencia'
    )
    
    # Timestamps
    created_date = models.DateTimeField(auto_now_add=True)
    paid_date = models.DateTimeField(null=True, blank=True)
    updated_date = models.DateTimeField(auto_now=True)
    
    # Flags y contadores
    includes_activation_fee = models.BooleanField(default=False)
    certificates_count = models.PositiveIntegerField(default=0)
    
    # Notas adicionales
    notes = models.TextField(null=True, blank=True)
    
    # Metadata adicional
    metadata = models.JSONField(
        null=True,
        blank=True,
        help_text='Información adicional del pago'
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
        """Marca el pago como completado"""
        if self.status.slug != 'approved':
            self.paid_date = timezone.now()
            approved_status = PaymentStatus.objects.get(slug='approved')
            self.status = approved_status
            self.save()
    
    def generate_idempotency_key(self):
        """Genera una clave de idempotencia única"""
        import uuid
        return f"{self.user.id}-{uuid.uuid4()}"


class Transaction(models.Model):
    payment = models.ForeignKey(
        Payment,
        on_delete=models.CASCADE,
        related_name='transactions'
    )
    
    transaction_type = models.CharField(
        max_length=50,
        help_text='charge, refund, chargeback'
    )
    amount = models.DecimalField(max_digits=10, decimal_places=2)
    status = models.CharField(max_length=50)
    
    # ID externo
    external_id = models.CharField(
        max_length=255,
        help_text='ID de la transacción en el proveedor'
    )
    
    # Respuesta completa del proveedor
    raw_response = models.JSONField()
    
    # Timestamps
    created_date = models.DateTimeField(auto_now_add=True)
    
    class Meta:
        verbose_name = "Transaction"
        verbose_name_plural = "Transactions"
        ordering = ["-created_date"]
    
    def __str__(self):
        return f"Transaction {self.transaction_type} - {self.external_id}"