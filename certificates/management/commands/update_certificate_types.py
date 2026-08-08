from django.core.management.base import BaseCommand
from certificates.models import CertificateType


TYPES = [
    {
        'slug': 'issuer-certificate',
        'name': 'Verified Issuer Certificate',
        'description': (
            'This certificate is a special kind, in which Issuers, in their verification process, '
            'upload their certifications and Kertif has to verify their validity.'
        ),
    },
    {
        'slug': 'kertif-issued-certificate',
        'name': 'Kertif Issued Certificate',
        'description': (
            'This certificate is issued by Kertif after a user requests us to validate '
            'their existing diplomas and certificates.'
        ),
    },
    {
        'slug': 'regular-certificate',
        'name': 'Regular Issuer Certificate',
        'description': (
            'This is a certificate Issuers within the platform issue to Recipients.'
        ),
    },
]


class Command(BaseCommand):
    help = 'Creates or updates CertificateType reference data with canonical slugs and names.'

    def handle(self, *args, **options):
        for t in TYPES:
            obj, created = CertificateType.objects.update_or_create(
                slug=t['slug'],
                defaults={
                    'name': t['name'],
                    'description': t['description'],
                    'is_active': True,
                },
            )
            action = 'Created' if created else 'Updated'
            self.stdout.write(self.style.SUCCESS(f'{action}: [{obj.slug}] {obj.name}'))

        # Report any types that exist but are not in the canonical list
        canonical_slugs = {t['slug'] for t in TYPES}
        unknown = CertificateType.objects.exclude(slug__in=canonical_slugs)
        if unknown.exists():
            self.stdout.write(self.style.WARNING('Non-canonical types found (not modified):'))
            for t in unknown:
                self.stdout.write(f'  id={t.id}  slug={t.slug!r}  name={t.name!r}')

        self.stdout.write(self.style.SUCCESS('Done.'))
