"""
Backfills PaymentCertificateRel records from existing Payment.cart_snapshot data,
then supersedes duplicate pending payments for already-approved certificates/activations.

Run once after deploying the migration:
    python manage.py backfill_payment_rels
"""
from decimal import Decimal
from django.core.management.base import BaseCommand
from django.db import transaction


class Command(BaseCommand):
    help = 'Backfill PaymentCertificateRel from cart_snapshot, then supersede duplicates.'

    def handle(self, *args, **options):
        from payments.models import Payment, PaymentCertificateRel, PaymentStatus

        # ── Step 1: build PaymentCertificateRel from cart_snapshot ───────────
        self.stdout.write('Step 1: creating PaymentCertificateRel from cart_snapshot ...')
        created = 0
        skipped = 0
        for payment in Payment.objects.all():
            try:
                items = payment.cart_snapshot.get('items', [])
                for item in items:
                    cert_id = item.get('certificate_id')
                    if cert_id:
                        amount = Decimal(str(item.get('subtotal') or item.get('unit_price') or 0))
                        _, was_created = PaymentCertificateRel.objects.get_or_create(
                            payment=payment,
                            certificate_id=cert_id,
                            defaults={'amount': amount},
                        )
                        if was_created:
                            created += 1
                        else:
                            skipped += 1
            except Exception as e:
                self.stdout.write(
                    self.style.WARNING(f'  Skipped payment #{payment.id}: {e}')
                )
        self.stdout.write(self.style.SUCCESS(
            f'  Created {created} rels, {skipped} already existed.'
        ))

        # ── Step 2: supersede pending payments for already-active certs ──────
        self.stdout.write('Step 2: superseding duplicate pending payments ...')
        superseded_status, _ = PaymentStatus.objects.get_or_create(
            slug='superseded', defaults={'name': 'Reemplazado'}
        )
        pending_status = PaymentStatus.objects.filter(slug='pending').first()
        approved_status = PaymentStatus.objects.filter(slug='approved').first()
        if not pending_status or not approved_status:
            self.stdout.write(self.style.WARNING('  Missing pending/approved statuses, skipping step 2.'))
            return

        from certificates.models import Certificate, CertificateStatus
        active_cert_status = CertificateStatus.objects.filter(name='Active').first()

        superseded_count = 0
        # For each pending payment, check if all its certs are already active
        pending_payments = Payment.objects.filter(
            status=pending_status
        ).prefetch_related('certificate_rels__certificate')

        for payment in pending_payments:
            rels = list(payment.certificate_rels.select_related('certificate').all())
            if not rels and not payment.includes_activation_fee:
                continue

            all_covered = True

            # Check certificates
            for rel in rels:
                if rel.certificate.status != active_cert_status:
                    all_covered = False
                    break

            # Check activation
            if payment.includes_activation_fee and not payment.issuer_profile.is_active:
                all_covered = False

            if not all_covered or (not rels and not payment.includes_activation_fee):
                continue

            # Find the SPECIFIC approved payment that covered these items
            approved_for_payment = None

            if payment.includes_activation_fee:
                # Look for an approved activation payment for the same issuer
                approved_for_payment = Payment.objects.filter(
                    issuer_profile=payment.issuer_profile,
                    includes_activation_fee=True,
                    status=approved_status,
                ).order_by('paid_date').first()

            if not approved_for_payment and rels:
                # Look for an approved payment covering any of the same certs
                cert_ids = [r.certificate_id for r in rels]
                approved_for_payment = Payment.objects.filter(
                    certificate_rels__certificate_id__in=cert_ids,
                    status=approved_status,
                ).order_by('paid_date').first()

            with transaction.atomic():
                payment.status = superseded_status
                payment.superseded_by = approved_for_payment
                payment.save(update_fields=['status', 'superseded_by'])
            superseded_count += 1
            self.stdout.write(
                f'  Superseded Payment #{payment.id}'
                + (f' -> by #{approved_for_payment.id}' if approved_for_payment else ' (no approved found)')
            )

        self.stdout.write(self.style.SUCCESS(
            f'  Superseded {superseded_count} pending payments.'
        ))
        self.stdout.write(self.style.SUCCESS('Done.'))
