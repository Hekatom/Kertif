from django.contrib import admin
from .models import (
    IssuerProfile,
    RecipientProfile,
    ProfileLanguageRel,
    ProfilePhoneNumberRel
)

class ProfileLanguageInline(admin.TabularInline):
    model = ProfileLanguageRel
    extra = 1
    autocomplete_fields = ("language",)

class ProfilePhoneInline(admin.TabularInline):
    model = ProfilePhoneNumberRel
    extra = 1
    autocomplete_fields = ("phone_number",)

@admin.register(IssuerProfile)
class IssuerProfileAdmin(admin.ModelAdmin):
    list_display = (
        "name", 
        "email", 
        "user", 
        "website", 
        "linkedin_link", 
        "creation_date", 
        "is_completed", 
        "is_active",
        "has_been_deactivated"
    )
    search_fields = ("name", "email", "user__username")
    list_filter = ("is_completed", "is_active", "has_been_deactivated", "creation_date")
    autocomplete_fields = ("user",)
    inlines = [ProfileLanguageInline, ProfilePhoneInline]
    readonly_fields = ("has_been_deactivated", "deactivation_date", "deactivation_reason")
    
    fieldsets = (
        ('Información Básica', {
            'fields': ('user', 'name', 'email', 'profile_picture')
        }),
        ('Enlaces y Contacto', {
            'fields': ('website', 'linkedin_link')
        }),
        ('Estado', {
            'fields': ('is_completed', 'is_active', 'creation_date')
        }),
        ('Historial de Desactivación', {
            'fields': ('has_been_deactivated', 'deactivation_date', 'deactivation_reason'),
            'classes': ('collapse',)
        }),
    )

@admin.register(RecipientProfile)
class RecipientProfileAdmin(admin.ModelAdmin):
    list_display = (
        "name", 
        "last_name", 
        "email", 
        "user", 
        "website", 
        "linkedin_link", 
        "creation_date", 
        "is_completed",
        "has_been_deactivated"
    )
    search_fields = ("name", "last_name", "email", "user__username")
    list_filter = ("is_completed", "has_been_deactivated", "creation_date")
    autocomplete_fields = ("user",)
    inlines = [ProfileLanguageInline, ProfilePhoneInline]
    readonly_fields = ("has_been_deactivated", "deactivation_date", "deactivation_reason")
    
    fieldsets = (
        ('Información Básica', {
            'fields': ('user', 'name', 'last_name', 'email', 'profile_picture')
        }),
        ('Enlaces y Contacto', {
            'fields': ('website', 'linkedin_link')
        }),
        ('Estado', {
            'fields': ('is_completed', 'creation_date')
        }),
        ('Historial de Desactivación', {
            'fields': ('has_been_deactivated', 'deactivation_date', 'deactivation_reason'),
            'classes': ('collapse',)
        }),
    )

@admin.register(ProfileLanguageRel)
class ProfileLanguageRelAdmin(admin.ModelAdmin):
    list_display = ("issuer_profile", "recipient_profile", "language")
    search_fields = ("issuer_profile__name", "recipient_profile__name", "language__name")
    autocomplete_fields = ("issuer_profile", "recipient_profile", "language")

@admin.register(ProfilePhoneNumberRel)
class ProfilePhoneNumberRelAdmin(admin.ModelAdmin):
    list_display = ("issuer_profile", "recipient_profile", "phone_number")
    search_fields = ("issuer_profile__name", "recipient_profile__name", "phone_number__phone_number")
    autocomplete_fields = ("issuer_profile", "recipient_profile", "phone_number")