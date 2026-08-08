from django.core.management.base import BaseCommand, CommandError

from openbadges.models import OpenBadgeKeypair
from openbadges.services import enable_for_issuer
from profiles.models import IssuerProfile


class Command(BaseCommand):
    help = ('Retroactively generate Open Badges for all regular certificates of an issuer. '
            'The badge issuance date is each certificate\'s ORIGINAL date.')

    def add_arguments(self, parser):
        parser.add_argument('--issuer', type=int, required=True,
                            help='IssuerProfile id to generate badges for.')
        parser.add_argument('--force', action='store_true',
                            help='Re-sign even unchanged badges (e.g. after key rotation).')

    def handle(self, *args, **options):
        if not OpenBadgeKeypair.objects.filter(
                is_active=True, revoked_at__isnull=True, retired_at__isnull=True).exists():
            raise CommandError(
                'No active signing key. Run "manage.py ob_init_platform_key" first.')
        issuer = IssuerProfile.objects.filter(pk=options['issuer']).first()
        if issuer is None:
            raise CommandError(f'IssuerProfile {options["issuer"]} not found.')
        summary = enable_for_issuer(issuer, force=options['force'])
        self.stdout.write(self.style.SUCCESS(
            'Done. ok={ok} skipped={skipped} failed={failed} total={total}'.format(**summary)))
