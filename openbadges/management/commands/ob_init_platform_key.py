from django.core.management.base import BaseCommand

from openbadges.builder import platform_did
from openbadges.crypto import generate_keypair
from openbadges.models import OpenBadgeKeypair


class Command(BaseCommand):
    help = 'Create the Kertif platform master Open Badges signing key (one-time).'

    def add_arguments(self, parser):
        parser.add_argument('--force', action='store_true',
                            help='Create a new platform key even if an active one exists.')

    def handle(self, *args, **options):
        existing = OpenBadgeKeypair.objects.filter(
            owner__isnull=True, is_active=True, revoked_at__isnull=True,
            retired_at__isnull=True).first()
        if existing and not options['force']:
            self.stdout.write(self.style.WARNING(
                f'An active platform key already exists ({existing.kid}). Use --force to add another.'))
            return
        stored, public_jwk, kid = generate_keypair()
        keypair = OpenBadgeKeypair.objects.create(
            owner=None, kid=kid, public_jwk=public_jwk,
            private_key_stored=stored, did=platform_did(),
        )
        self.stdout.write(self.style.SUCCESS(
            f'Created platform key {keypair.kid} for {keypair.did}.'))
