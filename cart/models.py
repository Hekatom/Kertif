from django.db import models
from django.contrib.auth.models import User
from django.utils import timezone
from decimal import Decimal
from profiles.models import IssuerProfile
from certificates.models import Certificate


class CartItemType(models.Model):
    name = models.CharField(max_length=100, unique=True)
    slug = models.SlugField(max_length=100, unique=True)
    description = models.TextField(null=True, blank=True)
    is_active = models.BooleanField(default=True)
    
    class Meta:
        verbose_name = "Cart Item Type"
        verbose_name_plural = "Cart Item Types"
        ordering = ["name"]
    
    def __str__(self):
        return self.name


class Cart(models.Model):
    user = models.OneToOneField(
        User,
        on_delete=models.CASCADE,
        related_name='cart'
    )
    issuer_profile = models.ForeignKey(
        IssuerProfile,
        on_delete=models.CASCADE,
        related_name='carts'
    )
    created_date = models.DateTimeField(auto_now_add=True)
    updated_date = models.DateTimeField(auto_now=True)
    
    class Meta:
        verbose_name = "Cart"
        verbose_name_plural = "Carts"
        ordering = ["-updated_date"]
    
    def __str__(self):
        return f"Cart for {self.user.username}"
    
    def get_total(self):
        """Obtiene el total del carrito"""
        return sum(item.get_subtotal() for item in self.items.all())
    
    def get_items_count(self):
        """Obtiene el número total de items"""
        return self.items.count()
    
    def has_activation_fee(self):
        """Verifica si el carrito incluye tarifa de activación"""
        return self.items.filter(
            item_type__slug='activation_fee'
        ).exists()
    
    def get_certificates_count(self):
        """Obtiene el número de certificados en el carrito"""
        return self.items.filter(
            item_type__slug='certificate_emission'
        ).count()
    
    def clear(self):
        """Vacía el carrito"""
        self.items.all().delete()


class CartItem(models.Model):
    cart = models.ForeignKey(
        Cart,
        on_delete=models.CASCADE,
        related_name='items'
    )
    item_type = models.ForeignKey(
        CartItemType,
        on_delete=models.PROTECT,
        related_name='cart_items'
    )
    
    # Para tarifa de activación
    is_activation_fee = models.BooleanField(default=False)
    is_deletable = models.BooleanField(default=True)
    activation_price = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        null=True,
        blank=True
    )
    
    # Para certificados
    certificate = models.ForeignKey(
        Certificate,
        null=True,
        blank=True,
        on_delete=models.CASCADE,
        related_name='cart_items'
    )
    certificate_price = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        null=True,
        blank=True
    )
    
    quantity = models.PositiveIntegerField(default=1)
    added_date = models.DateTimeField(auto_now_add=True)
    
    class Meta:
        verbose_name = "Cart Item"
        verbose_name_plural = "Cart Items"
        ordering = ["-added_date"]
    
    def __str__(self):
        if self.is_activation_fee:
            return f"Activation Fee - ${self.activation_price}"
        return f"Certificate #{self.certificate.id} - ${self.certificate_price}"
    
    def get_subtotal(self):
        """Calcula el subtotal del item"""
        if self.is_activation_fee:
            return self.activation_price or Decimal('0.00')
        return (self.certificate_price or Decimal('0.00')) * self.quantity
    
    def get_description(self):
        """Obtiene la descripción del item"""
        if self.is_activation_fee:
            return "Tarifa de Activación de Emisor"
        if self.certificate:
            return f"Certificado: {self.certificate.course_name}"
        return "Item desconocido"
    
    def can_delete(self):
        """Verifica si el item puede ser eliminado"""
        return self.is_deletable