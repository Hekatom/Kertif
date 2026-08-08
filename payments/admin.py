# payments/admin.py
from django.contrib import admin
from django.utils.html import format_html
from django.urls import path, reverse
from django.shortcuts import render, redirect
from django.contrib import messages
from django.utils import timezone
from django.db.models import Count
from decimal import Decimal
from .models import PaymentStatus, PaymentMethod, Payment, Transaction, Coupon
from .services import MercadoPagoService


@admin.register(PaymentStatus)
class PaymentStatusAdmin(admin.ModelAdmin):
    list_display = ['name', 'slug', 'description']
    search_fields = ['name', 'slug']
    prepopulated_fields = {'slug': ('name',)}


@admin.register(PaymentMethod)
class PaymentMethodAdmin(admin.ModelAdmin):
    list_display = ['name', 'slug', 'is_active', 'colored_status']
    search_fields = ['name', 'slug']
    prepopulated_fields = {'slug': ('name',)}
    list_filter = ['is_active']

    def colored_status(self, obj):
        if obj.is_active:
            return format_html('<span style="color:green;">● Activo</span>')
        return format_html('<span style="color:red;">● Inactivo</span>')
    colored_status.short_description = 'Estado'


class TransactionInline(admin.TabularInline):
    model = Transaction
    extra = 0
    readonly_fields = ['transaction_type', 'amount', 'status', 'external_id', 'created_date']
    can_delete = False

    def has_add_permission(self, request, obj=None):
        return False


@admin.register(Payment)
class PaymentAdmin(admin.ModelAdmin):
    list_display = [
        'id', 'colored_status', 'user', 'total_formatted',
        'coupon_badge', 'discount_formatted',
        'payment_method', 'includes_activation_fee',
        'certificates_count', 'created_date', 'paid_date', 'refund_actions',
    ]
    list_filter = [
        'status', 'payment_method', 'includes_activation_fee', 'created_date', 'paid_date',
    ]
    search_fields = [
        'user__username', 'user__email', 'issuer_profile__name',
        'payment_id', 'order_id', 'coupon_code',
    ]
    readonly_fields = [
        'created_date', 'updated_date', 'cart_snapshot',
        'idempotency_key', 'metadata', 'refund_status',
    ]
    fieldsets = (
        ('General', {
            'fields': ('user', 'issuer_profile', 'status', 'payment_method'),
        }),
        ('Amounts', {
            'fields': ('subtotal', 'discount_amount', 'tax', 'total'),
        }),
        ('Coupon', {
            'fields': ('coupon', 'coupon_code'),
        }),
        ('MercadoPago IDs', {
            'fields': ('order_id', 'preference_id', 'payment_id', 'merchant_order_id'),
            'classes': ('collapse',),
        }),
        ('Idempotency', {
            'fields': ('idempotency_key',),
            'classes': ('collapse',),
        }),
        ('Cart Snapshot', {
            'fields': ('cart_snapshot', 'includes_activation_fee', 'certificates_count'),
            'classes': ('collapse',),
        }),
        ('Metadata', {
            'fields': ('metadata',),
            'classes': ('collapse',),
        }),
        ('Dates', {
            'fields': ('created_date', 'paid_date', 'updated_date'),
        }),
        ('Refunds', {
            'fields': ('refund_status',),
        }),
        ('Notes', {
            'fields': ('notes',),
            'classes': ('collapse',),
        }),
    )
    inlines = [TransactionInline]

    def colored_status(self, obj):
        colors = {
            'approved': 'green', 'pending': 'orange',
            'rejected': 'red', 'cancelled': 'gray', 'refunded': 'blue',
        }
        color = colors.get(obj.status.slug, 'black')
        return format_html(
            '<span style="color:{};">●</span> {}', color, obj.status.name
        )
    colored_status.short_description = 'Status'

    def total_formatted(self, obj):
        return f"${obj.total} MXN"
    total_formatted.short_description = 'Total'

    def coupon_badge(self, obj):
        if obj.coupon_code:
            return format_html(
                '<span style="background:#0d6efd;color:#fff;padding:2px 6px;'
                'border-radius:4px;font-size:11px;">{}</span>',
                obj.coupon_code,
            )
        return '—'
    coupon_badge.short_description = 'Coupon'

    def discount_formatted(self, obj):
        if obj.discount_amount:
            return format_html(
                '<span style="color:green;">-${}</span>', obj.discount_amount
            )
        return '—'
    discount_formatted.short_description = 'Discount'

    def refund_status(self, obj):
        refund_transactions = obj.transactions.filter(transaction_type='refund')
        if not refund_transactions.exists():
            return format_html('<span style="color:gray;">Sin reembolsos</span>')
        total_refunded = sum(t.amount for t in refund_transactions)
        if total_refunded >= obj.total:
            return format_html(
                '<span style="color:blue;"><strong>Reembolsado totalmente</strong></span><br>'
                '<small>Monto: ${}</small>', total_refunded
            )
        return format_html(
            '<span style="color:orange;"><strong>Reembolsado parcialmente</strong></span><br>'
            '<small>Monto: ${} de ${}</small>', total_refunded, obj.total
        )
    refund_status.short_description = 'Refunds'

    def refund_actions(self, obj):
        if obj.status.slug != 'approved':
            return format_html('<span style="color:gray;">Solo pagos aprobados</span>')
        refund_transactions = obj.transactions.filter(transaction_type='refund')
        total_refunded = sum(t.amount for t in refund_transactions)
        if total_refunded >= obj.total:
            return format_html('<span style="color:blue;">✓ Reembolsado</span>')
        refund_url = reverse('admin:payment_refund', args=[obj.pk])
        return format_html('<a class="button" href="{}">Reembolsar</a>', refund_url)
    refund_actions.short_description = 'Actions'

    def get_urls(self):
        urls = super().get_urls()
        custom_urls = [
            path(
                '<int:payment_id>/refund/',
                self.admin_site.admin_view(self.refund_payment_view),
                name='payment_refund',
            ),
        ]
        return custom_urls + urls

    def refund_payment_view(self, request, payment_id):
        payment = Payment.objects.get(pk=payment_id)
        if request.method == 'POST':
            refund_type = request.POST.get('refund_type')
            partial_amount = request.POST.get('partial_amount')
            refund_reason = request.POST.get('refund_reason', '')
            try:
                mp_service = MercadoPagoService()
                if refund_type == 'total':
                    response = mp_service.refund_order(
                        order_id=payment.order_id, transaction_id=payment.payment_id
                    )
                    refund_amount = payment.total
                elif refund_type == 'partial':
                    if not partial_amount:
                        messages.error(request, 'Debes especificar el monto a reembolsar')
                        return redirect('admin:payments_payment_change', payment_id)
                    refund_amount = Decimal(partial_amount)
                    refund_transactions = payment.transactions.filter(transaction_type='refund')
                    total_refunded = sum(t.amount for t in refund_transactions)
                    if total_refunded + refund_amount > payment.total:
                        messages.error(
                            request,
                            f'El monto excede lo disponible. Ya se han reembolsado ${total_refunded}'
                        )
                        return redirect('admin:payments_payment_change', payment_id)
                    response = mp_service.refund_order(
                        order_id=payment.order_id,
                        transaction_id=payment.payment_id,
                        amount=refund_amount,
                    )
                else:
                    messages.error(request, 'Tipo de reembolso inválido')
                    return redirect('admin:payments_payment_change', payment_id)

                if response['status'] in [200, 201]:
                    refund_info = response.get('response', {})
                    Transaction.objects.create(
                        payment=payment,
                        transaction_type='refund',
                        amount=refund_amount,
                        status='approved',
                        external_id=str(refund_info.get('id', '')),
                        raw_response=refund_info,
                    )
                    refund_note = (
                        f"\n[{timezone.now()}] Reembolso {refund_type}: ${refund_amount}"
                    )
                    if refund_reason:
                        refund_note += f" - Razón: {refund_reason}"
                    payment.notes = (payment.notes or '') + refund_note
                    if refund_type == 'total':
                        refunded_status, _ = PaymentStatus.objects.get_or_create(
                            slug='refunded', defaults={'name': 'Reembolsado'}
                        )
                        payment.status = refunded_status
                    payment.save()
                    messages.success(request, f'Reembolso procesado exitosamente: ${refund_amount}')
                else:
                    error_msg = response.get('response', {}).get('message', 'Error desconocido')
                    messages.error(request, f'Error al procesar reembolso: {error_msg}')
            except Exception as e:
                messages.error(request, f'Error al procesar reembolso: {str(e)}')
            return redirect('admin:payments_payment_change', payment_id)

        refund_transactions = payment.transactions.filter(transaction_type='refund')
        total_refunded = sum(t.amount for t in refund_transactions)
        available_to_refund = payment.total - total_refunded
        context = {
            'payment': payment,
            'total_refunded': total_refunded,
            'available_to_refund': available_to_refund,
            'opts': self.model._meta,
            'has_view_permission': self.has_view_permission(request),
        }
        return render(request, 'admin/payments/payment_refund.html', context)


@admin.register(Transaction)
class TransactionAdmin(admin.ModelAdmin):
    list_display = [
        'id', 'payment', 'transaction_type_colored',
        'amount', 'status', 'external_id', 'created_date',
    ]
    list_filter = ['transaction_type', 'status', 'created_date']
    search_fields = ['external_id', 'payment__payment_id']
    readonly_fields = ['created_date', 'raw_response']

    def transaction_type_colored(self, obj):
        colors = {'charge': 'green', 'refund': 'blue', 'chargeback': 'red'}
        color = colors.get(obj.transaction_type, 'black')
        return format_html(
            '<span style="color:{};">●</span> {}', color, obj.transaction_type.title()
        )
    transaction_type_colored.short_description = 'Type'


@admin.register(Coupon)
class CouponAdmin(admin.ModelAdmin):
    list_display = [
        'code', 'discount_badge', 'is_active', 'is_public',
        'valid_from', 'valid_until', 'uses_display', 'show_message',
        'message_preview', 'created_at',
    ]
    list_filter = ['is_active', 'is_public', 'discount_type', 'message_color']
    search_fields = ['code', 'description']
    filter_horizontal = ['allowed_profiles']
    readonly_fields = ['times_used', 'created_at', 'updated_at', 'color_preview']
    actions = ['activate_coupons', 'deactivate_coupons', 'make_public', 'make_private']

    fieldsets = (
        ('Code & Type', {
            'fields': ('code', 'discount_type', 'discount_value', 'description'),
        }),
        ('Restrictions', {
            'fields': ('valid_from', 'valid_until', 'max_uses', 'times_used', 'allowed_profiles'),
        }),
        ('Custom Message', {
            'fields': ('show_message', 'message_text', 'message_color', 'color_preview'),
        }),
        ('Visibility', {
            'fields': ('is_active', 'is_public'),
        }),
        ('Audit', {
            'fields': ('created_at', 'updated_at'),
            'classes': ('collapse',),
        }),
    )

    def save_model(self, request, obj, form, change):
        obj.code = obj.code.upper()
        if not obj.pk:
            obj.created_by = request.user
        super().save_model(request, obj, form, change)

    def discount_badge(self, obj):
        if obj.discount_type == 'percentage':
            color = '#0dcaf0'
            label = f"{obj.discount_value}% off"
        else:
            color = '#198754'
            label = f"${obj.discount_value} MXN"
        return format_html(
            '<span style="background:{};color:#fff;padding:2px 7px;'
            'border-radius:4px;font-size:11px;font-weight:600;">{}</span>',
            color, label,
        )
    discount_badge.short_description = 'Discount'

    def uses_display(self, obj):
        remaining = obj.uses_remaining()
        total = obj.max_uses if obj.max_uses else '∞'
        used = obj.times_used
        if remaining is not None and remaining <= 5:
            color = 'red'
        else:
            color = 'inherit'
        return format_html(
            '<span style="color:{};">{} / {}</span>', color, used, total
        )
    uses_display.short_description = 'Used / Max'

    def message_preview(self, obj):
        if not obj.show_message or not obj.message_text:
            return '—'
        return format_html(
            '<span class="alert alert-{}" style="padding:2px 6px;font-size:11px;">{}</span>',
            obj.message_color, obj.message_text[:40],
        )
    message_preview.short_description = 'Message'

    def color_preview(self, obj):
        color_map = {
            'success': '#198754', 'info': '#0dcaf0', 'warning': '#ffc107',
            'danger': '#dc3545', 'primary': '#0d6efd', 'secondary': '#6c757d',
            'dark': '#212529', 'light': '#f8f9fa',
        }
        bg = color_map.get(obj.message_color, '#198754')
        text = '#000' if obj.message_color in ('warning', 'light') else '#fff'
        return format_html(
            '<div style="background:{};color:{};padding:8px 12px;border-radius:6px;'
            'max-width:400px;">{}</div>',
            bg, text, obj.message_text or '(empty message)',
        )
    color_preview.short_description = 'Message Preview'

    @admin.action(description='Activate selected coupons')
    def activate_coupons(self, request, queryset):
        queryset.update(is_active=True)

    @admin.action(description='Deactivate selected coupons')
    def deactivate_coupons(self, request, queryset):
        queryset.update(is_active=False)

    @admin.action(description='Make selected coupons public')
    def make_public(self, request, queryset):
        queryset.update(is_public=True)

    @admin.action(description='Make selected coupons private')
    def make_private(self, request, queryset):
        queryset.update(is_public=False)
