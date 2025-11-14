from django.contrib import admin
from .models import (
    CertificateStatus,
    Certificate,
    CertificateIssuerRel,
    CertificateRenewal,
    CertificateType,
)


# Inline: Issuers related to a Certificate
class CertificateIssuerRelInline(admin.TabularInline):
    model = CertificateIssuerRel
    extra = 1
    autocomplete_fields = ['issuer']


# Inline: Renewals related to a Certificate
class CertificateRenewalInline(admin.TabularInline):
    model = CertificateRenewal
    extra = 0
    fields = ('renewal_count', 'renewal_date', 'renewal_expiration_date')


@admin.register(CertificateType)
class CertificateTypeAdmin(admin.ModelAdmin):
    list_display = ('name', 'slug', 'is_active', 'description')
    search_fields = ('name', 'slug', 'description')
    list_filter = ('is_active',)
    prepopulated_fields = {'slug': ('name',)}
    ordering = ('name',)
    list_editable = ('is_active',)
    
    fieldsets = (
        (None, {
            'fields': ('name', 'slug')
        }),
        ('Detalles', {
            'fields': ('description', 'is_active')
        }),
    )


@admin.register(CertificateStatus)
class CertificateStatusAdmin(admin.ModelAdmin):
    list_display = ('name',)
    search_fields = ('name',)
    ordering = ('name',)


@admin.register(Certificate)
class CertificateAdmin(admin.ModelAdmin):
    list_display = (
        'id',
        'course_name',
        'certificate_type',
        'recipient',
        'recipient_email',
        'status',
        'issue_date',
        'expiration_date',
        'unlinked_certificate',
        'creation_date',
    )
    
    list_display_links = ('id', 'course_name')
    
    search_fields = (
        'id',
        'course_name',
        'recipient__username',
        'recipient__email',
        'recipient_email',
        'recipient_name',
        'recipient_last_name',
        'recipient_government_id',
    )
    
    list_filter = (
        'certificate_type',
        'status',
        'renewal_required',
        'unlinked_certificate',
        'issue_date',
        'expiration_date',
        'creation_date',
    )
    
    readonly_fields = (
        'creation_date',
        'unlinked_certificate_date',
    )
    
    date_hierarchy = 'issue_date'
    ordering = ('-creation_date',)
    
    # Inlines CORRECTOS
    inlines = [CertificateIssuerRelInline, CertificateRenewalInline]
    
    # Autocomplete para mejorar performance (sin certificate_type para que sea dropdown normal)
    autocomplete_fields = ['recipient', 'course', 'status']
    
    # Organización en fieldsets
    fieldsets = (
        ('Tipo de Certificado', {
            'fields': ('certificate_type',),
            'description': 'Selecciona el tipo de certificado que deseas crear.'
        }),
        ('SOLO para certificados de EMISOR', {
            'fields': ('issuer_certificate_image',),
            'description': 'Selecciona la imagen para el certificado de emisor.'
        }),
        ('Información General', {
            'fields': (
                'course',
                'course_name',
                'status',
            )
        }),
        ('Receptor', {
            'fields': (
                'recipient',
                'recipient_email',
                'recipient_name',
                'recipient_last_name',
                'recipient_phone_country',
                'recipient_phone_number',
                'recipient_government_id',
                'override_recipient_picture',
            )
        }),
        ('Fechas', {
            'fields': (
                'creation_date',
                'issue_date',
                'expiration_date',
                'renewal_required',
                'renewal_date',
            )
        }),
        ('Descripción y Notas', {
            'fields': (
                'description',
                'individual_certificate_notes',
            ),
            'classes': ('collapse',)
        }),
        ('Desvinculación', {
            'fields': (
                'unlinked_certificate',
                'unlinked_certificate_reason',
                'unlinked_certificate_date',
                'unlink_user',
                'unlink_issuer',
                'unlink_recipient',
            ),
            'classes': ('collapse',)
        }),
    )
    
    def get_queryset(self, request):
        """Optimizar queries"""
        qs = super().get_queryset(request)
        return qs.select_related(
            'recipient',
            'course',
            'status',
            'certificate_type',
            'recipient_phone_country',
            'unlink_user',
            'unlink_issuer',
            'unlink_recipient',
        )


@admin.register(CertificateIssuerRel)
class CertificateIssuerRelAdmin(admin.ModelAdmin):
    list_display = ('certificate', 'issuer', 'get_certificate_course')
    search_fields = (
        'certificate__id',
        'certificate__course_name',
        'issuer__username',
        'issuer__email'
    )
    list_filter = ('issuer',)
    autocomplete_fields = ['certificate', 'issuer']
    
    def get_certificate_course(self, obj):
        return obj.certificate.course_name
    get_certificate_course.short_description = 'Curso'
    
    def get_queryset(self, request):
        """Optimizar queries"""
        qs = super().get_queryset(request)
        return qs.select_related('certificate', 'issuer')


@admin.register(CertificateRenewal)
class CertificateRenewalAdmin(admin.ModelAdmin):
    list_display = (
        'certificate',
        'renewal_count',
        'renewal_date',
        'renewal_expiration_date',
        'get_certificate_course'
    )
    search_fields = (
        'certificate__id',
        'certificate__course_name',
    )
    list_filter = ('renewal_date',)
    ordering = ('certificate', 'renewal_count')
    autocomplete_fields = ['certificate']
    
    def get_certificate_course(self, obj):
        return obj.certificate.course_name
    get_certificate_course.short_description = 'Curso'
    
    def get_queryset(self, request):
        """Optimizar queries"""
        qs = super().get_queryset(request)
        return qs.select_related('certificate')