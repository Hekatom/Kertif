"""Build the free LinkedIn "Add to profile" URL for a badge.

Uses LinkedIn's public certification-add endpoint (no Partner Program required). Optional
fields with no value are simply omitted (OB-E57).
"""
from urllib.parse import urlencode

from .builder import site_url

_ADD_URL = 'https://www.linkedin.com/profile/add'


def build_add_to_profile_url(assertion) -> str:
    cred = assertion.credential_json or {}
    achievement = cred.get('credentialSubject', {}).get('achievement', {})
    issuer = cred.get('issuer', {})

    params = {
        'startTask': 'CERTIFICATION_NAME',
        'name': achievement.get('name', ''),
        'organizationName': issuer.get('name', ''),
        'certId': str(assertion.pk),
        'certUrl': f'{site_url()}/ob/assertions/{assertion.pk}',
    }
    issued = assertion.issued_on
    if issued:
        params['issueYear'] = issued.year
        params['issueMonth'] = issued.month
    valid_until = cred.get('validUntil')
    if valid_until:
        # validUntil is ISO 'YYYY-MM-DD...'; take year/month.
        params['expirationYear'] = int(valid_until[0:4])
        params['expirationMonth'] = int(valid_until[5:7])

    params = {k: v for k, v in params.items() if v not in (None, '')}
    return f'{_ADD_URL}?{urlencode(params)}'
