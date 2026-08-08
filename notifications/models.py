# notifications/models.py
from django.db import models
from django.contrib.auth.models import User
from django.utils import timezone


class Notification(models.Model):
    TYPE_CHOICES = [
        ('cert_unlinked_by_issuer', 'Tu certificado fue desvinculado por el emisor'),
        ('cert_unlinked_by_recipient', 'El receptor desvinculó un certificado'),
        ('cert_relink_requested', 'Solicitud de revinculación recibida'),
        ('cert_relink_accepted', 'Revinculación aceptada por el receptor'),
        ('cert_relink_ignored', 'Revinculación ignorada por el receptor'),
        ('cert_accepted', 'Certificado aceptado por el receptor'),
    ]

    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='notifications')
    notification_type = models.CharField(max_length=50, choices=TYPE_CHOICES)
    title = models.CharField(max_length=255)
    message = models.TextField()
    related_certificate = models.ForeignKey(
        'certificates.Certificate', on_delete=models.SET_NULL, null=True, blank=True,
        related_name='notifications'
    )
    related_relink_request = models.ForeignKey(
        'certificates.CertificateRelinkRequest', on_delete=models.SET_NULL, null=True, blank=True,
        related_name='notifications'
    )
    is_read = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    read_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['-created_at']
        verbose_name = 'Notification'
        verbose_name_plural = 'Notifications'
        indexes = [
            models.Index(fields=['user', 'is_read', 'created_at']),
        ]

    def __str__(self):
        return f"Notification #{self.id} → {self.user.email} [{self.notification_type}]"

    def mark_as_read(self):
        if not self.is_read:
            self.is_read = True
            self.read_at = timezone.now()
            self.save(update_fields=['is_read', 'read_at'])
