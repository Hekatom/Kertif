from profiles.models import IssuerProfile, RecipientProfile

def issuer_context(request):
    issuer = None
    is_active = False
    if request.user.is_authenticated:
        issuer = getattr(request.user, "issuer_profile", None)
        if issuer:
            is_active = issuer.is_active
    return {
        "issuer": issuer,
        "issuer_is_active": is_active
    }

def recipient_context(request):
    recipient = None
    if request.user.is_authenticated:
        recipient = getattr(request.user, "recipient_profile", None)
    return {"recipient": recipient}