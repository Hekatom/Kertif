from django.contrib import admin

from .models import OpenBadgeKeypair, OpenBadgeAssertion


@admin.register(OpenBadgeKeypair)
class OpenBadgeKeypairAdmin(admin.ModelAdmin):
    list_display = ('kid', 'owner', 'did', 'is_active', 'is_revoked', 'is_retired', 'created_at')
    list_filter = ('is_active',)
    search_fields = ('kid', 'did')
    # Never expose the private key in the admin.
    exclude = ('private_key_stored',)
    readonly_fields = ('kid', 'public_jwk', 'did', 'created_at', 'revoked_at', 'retired_at')


@admin.register(OpenBadgeAssertion)
class OpenBadgeAssertionAdmin(admin.ModelAdmin):
    list_display = ('id', 'certificate', 'revoked', 'pii_scrubbed', 'issued_on', 'generated_at')
    list_filter = ('revoked', 'pii_scrubbed', 'badge_version')
    search_fields = ('certificate__id',)
    readonly_fields = ('certificate', 'keypair', 'credential_json', 'signed_jwt',
                       'identity_salt', 'source_fingerprint', 'issued_on', 'generated_at')
