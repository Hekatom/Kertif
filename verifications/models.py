from django.db import models
from django.utils import timezone
from django.contrib.auth.models import User
from profiles.models import IssuerProfile
from certificates.models import Certificate


class VerificationStatus(models.Model):
    name = models.CharField(max_length=100, unique=True)
    slug = models.SlugField(max_length=100, unique=True)
    description = models.TextField(null=True, blank=True)
    
    class Meta:
        verbose_name = "Verification Status"
        verbose_name_plural = "Verification Statuses"
        ordering = ["name"]
    
    def __str__(self):
        return self.name


class Verification(models.Model):
    user = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name='verifications'
    )
    issuer_profile = models.ForeignKey(
        IssuerProfile,
        on_delete=models.CASCADE,
        related_name='verifications'
    )
    
    # Datos de verificación
    full_name = models.CharField(max_length=255)
    identification_document = models.FileField(
        upload_to='verifications/identification/',
        help_text='Imagen de identificación'
    )
    address_proof = models.FileField(
        upload_to='verifications/address_proof/',
        help_text='Comprobante de domicilio (pdf, doc, docx, png, jpg, webp, jpeg)'
    )
    
    # Consentimiento
    privacy_policy_accepted = models.BooleanField(default=False)
    privacy_policy_accepted_date = models.DateTimeField(null=True, blank=True)
    
    # Estado y fechas
    status = models.ForeignKey(
        VerificationStatus,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='verifications'
    )
    is_verified = models.BooleanField(default=False)
    wants_verification = models.BooleanField(
        default=True,
        help_text='Si el usuario quiere ser emisor verificado o no'
    )
    
    creation_date = models.DateTimeField(default=timezone.now)
    verification_date = models.DateTimeField(null=True, blank=True)
    
    class Meta:
        verbose_name = "Verification"
        verbose_name_plural = "Verifications"
        ordering = ["-creation_date"]
    
    def __str__(self):
        return f"Verification for {self.issuer_profile.name} - {self.full_name}"


class VerificationCertificateRel(models.Model):
    """Tabla puente entre Verification y Certificate (certificados de emisor)"""
    verification = models.ForeignKey(
        Verification,
        on_delete=models.CASCADE,
        related_name='certificate_relations'
    )
    certificate = models.ForeignKey(
        Certificate,
        on_delete=models.CASCADE,
        related_name='verification_relations'
    )
    
    class Meta:
        verbose_name = "Verification–Certificate Relation"
        verbose_name_plural = "Verification–Certificate Relations"
        unique_together = ('verification', 'certificate')
    
    def __str__(self):
        return f"Verification #{self.verification.id} → Certificate #{self.certificate.id}"