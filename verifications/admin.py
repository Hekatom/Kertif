from django.contrib import admin
from .models import VerificationStatus, Verification, VerificationCertificateRel


@admin.register(VerificationStatus)
class VerificationStatusAdmin(admin.ModelAdmin):
    list_display = ['name', 'slug', 'description']
    search_fields = ['name', 'slug']
    prepopulated_fields = {'slug': ('name',)}


class VerificationCertificateRelInline(admin.TabularInline):
    model = VerificationCertificateRel
    extra = 0
    readonly_fields = ['certificate']
    can_delete = False


@admin.register(Verification)
class VerificationAdmin(admin.ModelAdmin):
    list_display = [
        'id', 
        'issuer_profile', 
        'full_name', 
        'wants_verification',
        'is_verified', 
        'status', 
        'creation_date'
    ]
    list_filter = ['is_verified', 'wants_verification', 'status', 'creation_date']
    search_fields = ['full_name', 'issuer_profile__name', 'user__username']
    readonly_fields = ['creation_date', 'privacy_policy_accepted_date']
    
    fieldsets = (
        ('Información General', {
            'fields': ('user', 'issuer_profile', 'full_name', 'wants_verification')
        }),
        ('Documentos', {
            'fields': ('identification_document', 'address_proof')
        }),
        ('Consentimiento', {
            'fields': ('privacy_policy_accepted', 'privacy_policy_accepted_date')
        }),
        ('Estado', {
            'fields': ('status', 'is_verified', 'verification_date')
        }),
        ('Fechas', {
            'fields': ('creation_date',)
        }),
    )
    
    inlines = [VerificationCertificateRelInline]


@admin.register(VerificationCertificateRel)
class VerificationCertificateRelAdmin(admin.ModelAdmin):
    list_display = ['id', 'verification', 'certificate']
    list_filter = ['verification__is_verified']
    search_fields = ['verification__full_name', 'certificate__course_name']