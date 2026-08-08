# digitization/admin.py
from django.contrib import admin
from .models import DigitizationOrderType, DigitizationPayment, DigitizedCertificate


@admin.register(DigitizationOrderType)
class DigitizationOrderTypeAdmin(admin.ModelAdmin):
    list_display = ('name', 'slug', 'price', 'max_items', 'is_active')
    prepopulated_fields = {'slug': ('name',)}


class DigitizedCertificateInline(admin.TabularInline):
    model = DigitizedCertificate
    extra = 0
    readonly_fields = ('title', 'issuer_name', 'issue_date', 'file', 'review_status', 'is_published')
    fields = ('title', 'issuer_name', 'review_status', 'is_published', 'staff_notes')


@admin.register(DigitizationPayment)
class DigitizationPaymentAdmin(admin.ModelAdmin):
    list_display = ('id', 'user', 'order_type', 'total', 'status', 'created_at', 'paid_at')
    list_filter = ('status', 'order_type')
    search_fields = ('user__email', 'order_id', 'payment_id')
    readonly_fields = ('idempotency_key', 'created_at', 'paid_at', 'cart_snapshot')
    inlines = [DigitizedCertificateInline]


@admin.register(DigitizedCertificate)
class DigitizedCertificateAdmin(admin.ModelAdmin):
    list_display = ('id', 'title', 'issuer_name', 'recipient_profile', 'review_status', 'is_published', 'created_at')
    list_filter = ('review_status', 'is_published')
    search_fields = ('title', 'issuer_name', 'user__email', 'contact_email')
    readonly_fields = ('user', 'recipient_profile', 'payment', 'created_at', 'published_at')
    fieldsets = (
        ('Certificate Info', {
            'fields': ('title', 'issuer_name', 'issue_date', 'expiration_date', 'description', 'file')
        }),
        ('Recipient & Payment', {
            'fields': ('user', 'recipient_profile', 'payment', 'contact_email', 'contact_phone')
        }),
        ('Status', {
            'fields': ('is_published', 'published_at', 'review_status', 'staff_notes')
        }),
        ('Timestamps', {
            'fields': ('created_at',)
        }),
    )
