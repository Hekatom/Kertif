# payments/management/commands/check_pending_payments.py

from django.core.management.base import BaseCommand
from django.utils import timezone
from datetime import timedelta
from payments.models import Payment, PaymentStatus
from payments.services import MercadoPagoService
from payments.views import process_approved_payment
import logging

logger = logging.getLogger(__name__)

class Command(BaseCommand):
    help = 'Verifica pagos pendientes y actualiza su estado'

    def add_arguments(self, parser):
        parser.add_argument(
            '--hours',
            type=int,
            default=24,
            help='Revisar pagos pendientes de las últimas N horas'
        )

    def handle(self, *args, **options):
        hours = options['hours']
        cutoff_date = timezone.now() - timedelta(hours=hours)
        
        pending_status = PaymentStatus.objects.get(slug='pending')
        pending_payments = Payment.objects.filter(
            status=pending_status,
            created_date__gte=cutoff_date,
            payment_id__isnull=False
        )
        
        self.stdout.write(f"Revisando {pending_payments.count()} pagos pendientes...")
        
        mp_service = MercadoPagoService()
        updated = 0
        
        for payment in pending_payments:
            try:
                payment_info = mp_service.get_payment(payment.payment_id)
                
                if payment_info:
                    if payment_info['status'] == 'approved':
                        process_approved_payment(payment)
                        updated += 1
                        self.stdout.write(
                            self.style.SUCCESS(f'✓ Payment #{payment.id} actualizado a aprobado')
                        )
                    elif payment_info['status'] == 'rejected':
                        rejected_status = PaymentStatus.objects.get(slug='rejected')
                        payment.status = rejected_status
                        payment.save()
                        updated += 1
                        self.stdout.write(
                            self.style.WARNING(f'⚠ Payment #{payment.id} actualizado a rechazado')
                        )
            except Exception as e:
                self.stdout.write(
                    self.style.ERROR(f'✗ Error al procesar payment #{payment.id}: {str(e)}')
                )
        
        self.stdout.write(
            self.style.SUCCESS(f'\n✓ Proceso completado. {updated} pagos actualizados.')
        )