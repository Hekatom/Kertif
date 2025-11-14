from django.db import models
from django.contrib.auth.models import User
from django.utils import timezone
from base.models import Language, PhoneNumber


class IssuerProfile(models.Model):
    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name="issuer_profile")
    name = models.CharField(max_length=255)
    profile_picture = models.ImageField(upload_to="profiles/issuers/", null=True, blank=True)
    website = models.URLField(max_length=500, null=True, blank=True)
    email = models.EmailField(max_length=255, unique=True)
    linkedin_link = models.URLField(max_length=500, null=True, blank=True)
    creation_date = models.DateTimeField(default=timezone.now)
    is_completed = models.BooleanField(default=False)
    is_active = models.BooleanField(default=False)
    
    # Campos de historial de desactivación
    has_been_deactivated = models.BooleanField(default=False)
    deactivation_date = models.DateTimeField(null=True, blank=True)
    deactivation_reason = models.TextField(null=True, blank=True)

    class Meta:
        verbose_name = "Issuer Profile"
        verbose_name_plural = "Issuer Profiles"
        ordering = ["-creation_date"]

    def __str__(self):
        return f"{self.name} (Issuer)"


class RecipientProfile(models.Model):
    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name="recipient_profile")
    name = models.CharField(max_length=255)
    last_name = models.CharField(max_length=255, null=True, blank=True)
    profile_picture = models.ImageField(upload_to="profiles/recipients/", null=True, blank=True)
    website = models.URLField(max_length=500, null=True, blank=True)
    email = models.EmailField(max_length=255, unique=True)
    linkedin_link = models.URLField(max_length=500, null=True, blank=True)
    creation_date = models.DateTimeField(default=timezone.now)
    is_completed = models.BooleanField(default=False)
    
    # Campos de historial de desactivación
    has_been_deactivated = models.BooleanField(default=False)
    deactivation_date = models.DateTimeField(null=True, blank=True)
    deactivation_reason = models.TextField(null=True, blank=True)

    class Meta:
        verbose_name = "Recipient Profile"
        verbose_name_plural = "Recipient Profiles"
        ordering = ["-creation_date"]

    def __str__(self):
        return f"{self.name} (Recipient)"


class ProfileLanguageRel(models.Model):
    issuer_profile = models.ForeignKey(
        IssuerProfile, 
        on_delete=models.CASCADE, 
        null=True, 
        blank=True, 
        related_name="language_relations"
    )
    recipient_profile = models.ForeignKey(
        RecipientProfile, 
        on_delete=models.CASCADE, 
        null=True, 
        blank=True, 
        related_name="language_relations"
    )
    language = models.ForeignKey(Language, on_delete=models.CASCADE, related_name="profile_relations")

    class Meta:
        verbose_name = "Profile–Language Relation"
        verbose_name_plural = "Profile–Language Relations"
        constraints = [
            models.CheckConstraint(
                check=(
                    models.Q(issuer_profile__isnull=False, recipient_profile__isnull=True) |
                    models.Q(issuer_profile__isnull=True, recipient_profile__isnull=False)
                ),
                name="profile_language_rel_one_profile_only"
            )
        ]

    def __str__(self):
        profile = self.issuer_profile or self.recipient_profile
        profile_type = "Issuer" if self.issuer_profile else "Recipient"
        return f"{profile.name} ({profile_type}) - {self.language.name}"

    def clean(self):
        from django.core.exceptions import ValidationError
        if self.issuer_profile and self.recipient_profile:
            raise ValidationError("A relation can only be linked to either an issuer or recipient profile, not both.")
        if not self.issuer_profile and not self.recipient_profile:
            raise ValidationError("A relation must be linked to either an issuer or recipient profile.")


class ProfilePhoneNumberRel(models.Model):
    issuer_profile = models.ForeignKey(
        IssuerProfile, 
        on_delete=models.CASCADE, 
        null=True, 
        blank=True, 
        related_name="phone_number_relations"
    )
    recipient_profile = models.ForeignKey(
        RecipientProfile, 
        on_delete=models.CASCADE, 
        null=True, 
        blank=True, 
        related_name="phone_number_relations"
    )
    phone_number = models.ForeignKey(PhoneNumber, on_delete=models.CASCADE, related_name="profile_relations")

    class Meta:
        verbose_name = "Profile–Phone Number Relation"
        verbose_name_plural = "Profile–Phone Number Relations"
        constraints = [
            models.CheckConstraint(
                check=(
                    models.Q(issuer_profile__isnull=False, recipient_profile__isnull=True) |
                    models.Q(issuer_profile__isnull=True, recipient_profile__isnull=False)
                ),
                name="profile_phone_number_rel_one_profile_only"
            )
        ]

    def __str__(self):
        profile = self.issuer_profile or self.recipient_profile
        profile_type = "Issuer" if self.issuer_profile else "Recipient"
        return f"{profile.name} ({profile_type}) - {self.phone_number}"

    def clean(self):
        from django.core.exceptions import ValidationError
        if self.issuer_profile and self.recipient_profile:
            raise ValidationError("A relation can only be linked to either an issuer or recipient profile, not both.")
        if not self.issuer_profile and not self.recipient_profile:
            raise ValidationError("A relation must be linked to either an issuer or recipient profile.")