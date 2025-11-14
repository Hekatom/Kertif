# payments/admin.py
from django.contrib import admin
from django.utils.html import format_html
from django.urls import path, reverse
from django.shortcuts import render, redirect
from django.contrib import messages
from django.utils import timezone
from decimal import Decimal
from .models import PaymentStatus, PaymentMethod, Payment, Transaction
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
            return format_html('<span style="color: green;">●</span> Activo')
        return format_html('<span style="color: red;">●</span> Inactivo')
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
        'id',
        'colored_status',
        'user',
        'total_formatted',
        'payment_method',
        'includes_activation_fee',
        'certificates_count',
        'created_date',
        'paid_date',
        'refund_actions'
    ]
    
    list_filter = [
        'status',
        'payment_method',
        'includes_activation_fee',
        'created_date',
        'paid_date'
    ]
    
    search_fields = [
        'user__username',
        'user__email',
        'issuer_profile__name',
        'payment_id',
        'order_id',
        'preference_id',
        'idempotency_key'
    ]
    
    readonly_fields = [
        'created_date',
        'updated_date',
        'cart_snapshot',
        'idempotency_key',
        'metadata',
        'refund_status'
    ]
    
    fieldsets = (
        ('Información General', {
            'fields': ('user', 'issuer_profile', 'status', 'payment_method')
        }),
        ('Montos', {
            'fields': ('subtotal', 'tax', 'total')
        }),
        ('IDs de MercadoPago', {
            'fields': ('order_id', 'preference_id', 'payment_id', 'merchant_order_id'),
            'classes': ('collapse',)
        }),
        ('Idempotencia', {
            'fields': ('idempotency_key',),
            'classes': ('collapse',)
        }),
        ('Detalles del Carrito', {
            'fields': ('cart_snapshot', 'includes_activation_fee', 'certificates_count'),
            'classes': ('collapse',)
        }),
        ('Metadata', {
            'fields': ('metadata',),
            'classes': ('collapse',)
        }),
        ('Fechas', {
            'fields': ('created_date', 'paid_date', 'updated_date')
        }),
        ('Estado de Reembolsos', {
            'fields': ('refund_status',),
        }),
        ('Notas', {
            'fields': ('notes',),
            'classes': ('collapse',)
        }),
    )
    
    inlines = [TransactionInline]
    
    def colored_status(self, obj):
        colors = {
            'approved': 'green',
            'pending': 'orange',
            'rejected': 'red',
            'cancelled': 'gray',
            'refunded': 'blue'
        }
        color = colors.get(obj.status.slug, 'black')
        return format_html(
            '<span style="color: {};">●</span> {}',
            color,
            obj.status.name
        )
    colored_status.short_description = 'Estado'
    
    def total_formatted(self, obj):
        return f"${obj.total} MXN"
    total_formatted.short_description = 'Total'
    
    def refund_status(self, obj):
        """Muestra el estado de reembolsos"""
        refund_transactions = obj.transactions.filter(transaction_type='refund')
        
        if not refund_transactions.exists():
            return format_html('<span style="color: gray;">Sin reembolsos</span>')
        
        total_refunded = sum(t.amount for t in refund_transactions)
        
        if total_refunded >= obj.total:
            return format_html(
                '<span style="color: blue;"><strong>Reembolsado totalmente</strong></span><br>'
                '<small>Monto: ${}</small>',
                total_refunded
            )
        else:
            return format_html(
                '<span style="color: orange;"><strong>Reembolsado parcialmente</strong></span><br>'
                '<small>Monto: ${} de ${}</small>',
                total_refunded,
                obj.total
            )
    refund_status.short_description = 'Estado de Reembolsos'
    
    def refund_actions(self, obj):
        """Botones de acción para reembolsos"""
        if obj.status.slug != 'approved':
            return format_html('<span style="color: gray;">Solo pagos aprobados</span>')
        
        refund_transactions = obj.transactions.filter(transaction_type='refund')
        total_refunded = sum(t.amount for t in refund_transactions)
        
        if total_refunded >= obj.total:
            return format_html('<span style="color: blue;">✓ Reembolsado</span>')
        
        refund_url = reverse('admin:payment_refund', args=[obj.pk])
        
        return format_html(
            '<a class="button" href="{}">Reembolsar</a>',
            refund_url
        )
    refund_actions.short_description = 'Acciones'
    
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
        """Vista personalizada para procesar reembolsos"""
        payment = Payment.objects.get(pk=payment_id)
        
        if request.method == 'POST':
            refund_type = request.POST.get('refund_type')
            partial_amount = request.POST.get('partial_amount')
            refund_reason = request.POST.get('refund_reason', '')
            
            try:
                mp_service = MercadoPagoService()
                
                if refund_type == 'total':
                    # Reembolso total
                    response = mp_service.refund_order(
                        order_id=payment.order_id,
                        transaction_id=payment.payment_id
                    )
                    refund_amount = payment.total
                    
                elif refund_type == 'partial':
                    # Reembolso parcial
                    if not partial_amount:
                        messages.error(request, 'Debes especificar el monto a reembolsar')
                        return redirect('admin:payments_payment_change', payment_id)
                    
                    refund_amount = Decimal(partial_amount)
                    
                    # Validar que no exceda el total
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
                        amount=refund_amount
                    )
                else:
                    messages.error(request, 'Tipo de reembolso inválido')
                    return redirect('admin:payments_payment_change', payment_id)
                
                if response['status'] in [200, 201]:
                    # Crear transacción de reembolso
                    refund_info = response.get('response', {})
                    
                    Transaction.objects.create(
                        payment=payment,
                        transaction_type='refund',
                        amount=refund_amount,
                        status='approved',
                        external_id=str(refund_info.get('id', '')),
                        raw_response=refund_info
                    )
                    
                    # Actualizar notas del pago
                    refund_note = f"\n[{timezone.now()}] Reembolso {refund_type}: ${refund_amount}"
                    if refund_reason:
                        refund_note += f" - Razón: {refund_reason}"
                    
                    payment.notes = (payment.notes or '') + refund_note
                    
                    # Si es reembolso total, actualizar status
                    if refund_type == 'total':
                        refunded_status, _ = PaymentStatus.objects.get_or_create(
                            slug='refunded',
                            defaults={'name': 'Reembolsado'}
                        )
                        payment.status = refunded_status
                    
                    payment.save()
                    
                    messages.success(
                        request,
                        f'Reembolso procesado exitosamente: ${refund_amount}'
                    )
                else:
                    error_msg = response.get('response', {}).get('message', 'Error desconocido')
                    messages.error(request, f'Error al procesar reembolso: {error_msg}')
                
            except Exception as e:
                messages.error(request, f'Error al procesar reembolso: {str(e)}')
            
            return redirect('admin:payments_payment_change', payment_id)
        
        # GET request - mostrar formulario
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
        'id',
        'payment',
        'transaction_type_colored',
        'amount',
        'status',
        'external_id',
        'created_date'
    ]
    
    list_filter = ['transaction_type', 'status', 'created_date']
    search_fields = ['external_id', 'payment__payment_id']
    readonly_fields = ['created_date', 'raw_response']
    
    fieldsets = (
        ('Información General', {
            'fields': ('payment', 'transaction_type', 'amount', 'status')
        }),
        ('IDs Externos', {
            'fields': ('external_id',)
        }),
        ('Respuesta Completa', {
            'fields': ('raw_response',),
            'classes': ('collapse',)
        }),
        ('Fechas', {
            'fields': ('created_date',)
        }),
    )
    
    def transaction_type_colored(self, obj):
        colors = {
            'charge': 'green',
            'refund': 'blue',
            'chargeback': 'red'
        }
        color = colors.get(obj.transaction_type, 'black')
        return format_html(
            '<span style="color: {};">●</span> {}',
            color,
            obj.transaction_type.title()
        )
    transaction_type_colored.short_description = 'Tipo'