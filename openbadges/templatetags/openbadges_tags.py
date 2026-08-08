"""Template helpers for surfacing Open Badge state in lists and dashboards.

`has_open_badge` returns True when a certificate has a non-revoked Open Badge assertion.
It uses the cached reverse OneToOne relation when the view used
`select_related('open_badge')` (no extra query); otherwise it falls back to one cheap
indexed lookup per call.
"""
from django import template

from openbadges.models import OpenBadgeAssertion

register = template.Library()


@register.filter
def has_open_badge(certificate):
    if certificate is None:
        return False
    try:
        assertion = certificate.open_badge  # cached if select_related('open_badge') was used
    except OpenBadgeAssertion.DoesNotExist:
        return False
    except Exception:
        return False
    return assertion is not None and not assertion.revoked
