from verifications.models import Verification
from base.models import ContactRequest


def management_context(request):
    """
    Injects sidebar badge counts into every management template.
    Only runs for authenticated staff/superusers to avoid unnecessary queries.
    """
    if not request.user.is_authenticated:
        return {}
    if not (request.user.is_staff or request.user.is_superuser):
        return {}

    pending_verifications_count = Verification.objects.filter(
        status__slug='pending'
    ).count()

    unread_contact_requests_count = ContactRequest.objects.filter(is_read=False).count()

    return {
        'pending_verifications_count': pending_verifications_count,
        'unread_contact_requests_count': unread_contact_requests_count,
    }
