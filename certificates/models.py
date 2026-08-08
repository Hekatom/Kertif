from django.db import models
from django.utils import timezone
from django.contrib.auth.models import User
from courses.models import Course
from profiles.models import IssuerProfile, RecipientProfile
from base.models import Country

class CertificateType(models.Model):
    name = models.CharField(max_length=100, unique=True)
    slug = models.SlugField(max_length=100, unique=True)
    description = models.TextField(null=True, blank=True)
    is_active = models.BooleanField(default=True)
    
    class Meta:
        verbose_name = "Certificate Type"
        verbose_name_plural = "Certificate Types"
        ordering = ["name"]
    
    def __str__(self):
        return self.name

class CertificateStatus(models.Model):
    name = models.CharField(max_length=100, unique=True)
    
    class Meta:
        verbose_name = "Certificate Status"
        verbose_name_plural = "Certificate Statuses"
        ordering = ["name"]
    
    def __str__(self):
        return self.name

class Certificate(models.Model):
    # Nuevo campo - IMPORTANTE: null=True, blank=True para migración sin problemas
    certificate_type = models.ForeignKey(
        CertificateType, 
        on_delete=models.PROTECT,
        related_name='certificates',
        null=True,  # Permite null temporalmente
        blank=True
    )
    status = models.ForeignKey(
        CertificateStatus, 
        on_delete=models.SET_NULL, 
        null=True, 
        blank=True, 
        related_name='certificates'
    )
    issuer_certificate_image = models.ImageField(
        upload_to='certificates/issuer_images/',
        null=True,
        blank=True
    )
    
    creation_date = models.DateTimeField(default=timezone.now)
    issue_date = models.DateField(null=True, blank=True)
    expiration_date = models.DateField(null=True, blank=True)
    renewal_date = models.DateField(null=True, blank=True)
    renewal_required = models.BooleanField(default=False)
    description = models.TextField(null=True, blank=True)
    individual_certificate_notes = models.TextField(null=True, blank=True)

    unlinked_certificate = models.BooleanField(default=False)
    unlinked_certificate_reason = models.TextField(null=True, blank=True)
    unlinked_certificate_date = models.DateField(null=True, blank=True)
    unlink_user = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='certificates_unlinked'
    )

    # Nuevo: si lo desvinculó un issuer
    unlink_issuer = models.ForeignKey(
        IssuerProfile,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='issuer_unlinked_certificates'
    )

    # Nuevo: si lo desvinculó un recipient
    unlink_recipient = models.ForeignKey(
        RecipientProfile,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='recipient_unlinked_certificates'
    )
    
    recipient = models.ForeignKey(
        User, 
        on_delete=models.SET_NULL, 
        null=True, 
        blank=True, 
        related_name='certificates'
    )
    
    recipient_name = models.CharField(max_length=255, null=True, blank=True)
    recipient_last_name = models.CharField(max_length=255, null=True, blank=True)
    recipient_phone_country = models.ForeignKey(
        Country,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='certificate_recipients'
    )
    recipient_phone_number = models.CharField(max_length=20, null=True, blank=True)
    recipient_email = models.EmailField(null=False, blank=False)
    recipient_government_id = models.CharField(max_length=40, null=True, blank=True)
    override_recipient_picture = models.ImageField(
        upload_to='certificates/overrides/', 
        null=True, 
        blank=True
    )
    
    course = models.ForeignKey(
        Course, 
        on_delete=models.SET_NULL, 
        null=True,
        blank=True,
        related_name='certificates'
    )
    
    course_name = models.CharField(max_length=255, null=False, blank=False)

    diploma_file = models.FileField(
        upload_to='certificates/diplomas/',
        null=True,
        blank=True
    )
    
    def is_issuer_certificate(self):
        return self.certificate_type and self.certificate_type.slug == 'issuer-certificate'

    def is_kertif_issued_certificate(self):
        return self.certificate_type and self.certificate_type.slug == 'kertif-issued-certificate'

    def is_regular_certificate(self):
        return self.certificate_type and self.certificate_type.slug == 'regular-certificate'
    
    def save(self, *args, **kwargs):
        if self.course and not self.course_name:
            self.course_name = self.course.name 
        super().save(*args, **kwargs)
    
    def __str__(self):
        type_name = self.certificate_type.name if self.certificate_type else 'Sin tipo'
        return f"Certificate #{self.id} - {self.course_name} ({type_name})"
    
    class Meta:
        ordering = ['-creation_date']
        verbose_name = 'Certificate'
        verbose_name_plural = 'Certificates'

class CertificateIssuerRel(models.Model):
    certificate = models.ForeignKey(
        Certificate, 
        on_delete=models.CASCADE, 
        related_name='issuer_relationships'
    )
    issuer = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name='issued_certificates'
    )
    
    class Meta:
        db_table = 'certificate_issuer_rel'
        unique_together = ('certificate', 'issuer')
        verbose_name = 'Certificate Issuer Relation'
        verbose_name_plural = 'Certificate Issuer Relations'
    
    def __str__(self):
        return f"Issuer {self.issuer.username} → Certificate #{self.certificate.id}"

class CertificateRelinkRequest(models.Model):
    """Issued by the original issuer to ask a recipient to re-link an unlinked certificate.
    The recipient can accept (re-links the cert) or ignore (archives the request).
    Ignored requests are kept for audit; they are never hard-deleted.
    """
    STATUS_CHOICES = [
        ('pending', 'Pending'),
        ('accepted', 'Accepted'),
        ('ignored', 'Ignored'),
    ]

    certificate = models.ForeignKey(
        Certificate, on_delete=models.CASCADE, related_name='relink_requests'
    )
    initiated_by = models.ForeignKey(
        User, on_delete=models.CASCADE, related_name='relink_requests_sent'
    )
    initiated_at = models.DateTimeField(auto_now_add=True)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='pending')
    message = models.TextField(
        blank=True,
        help_text='Optional message from issuer explaining why they want to re-link.'
    )
    resolved_at = models.DateTimeField(null=True, blank=True)
    resolved_by = models.ForeignKey(
        User, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='relink_requests_resolved'
    )

    class Meta:
        ordering = ['-initiated_at']
        verbose_name = 'Certificate Relink Request'
        verbose_name_plural = 'Certificate Relink Requests'

    def __str__(self):
        return f"RelinkRequest #{self.id} cert={self.certificate.id} status={self.status}"


class CertificateRenewal(models.Model):
    certificate = models.ForeignKey(
        Certificate,
        on_delete=models.CASCADE,
        related_name='renewals'
    )
    renewal_count = models.PositiveIntegerField()
    renewal_date = models.DateField()
    renewal_expiration_date = models.DateField()
    
    class Meta:
        verbose_name = "Certificate Renewal"
        verbose_name_plural = "Certificate Renewals"
        ordering = ['certificate', 'renewal_count']
        unique_together = ('certificate', 'renewal_count')
    
    def __str__(self):
        return f"Renewal #{self.renewal_count} for Certificate #{self.certificate.id}"