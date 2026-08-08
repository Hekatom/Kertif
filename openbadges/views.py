"""HTTP surface for Open Badges.

Public, unauthenticated, CORS-enabled endpoints (verifiers are anonymous and cross-origin):
  - did:web documents (platform + per-issuer)
  - assertion credential (JSON or ?format=jwt), assertion status
  - issuer Profile and Achievement JSON-LD
Authenticated endpoints:
  - recipient badge download (json / jwt / baked png)
  - issuer "enable Open Badges" (retroactive generation)
"""
from functools import wraps

from django.contrib.auth.decorators import login_required
from django.http import HttpResponse, JsonResponse
from django.utils.translation import gettext
from django.views.decorators.http import require_POST

from certificates.models import Certificate
from profiles.models import IssuerProfile
from .builder import VC_CONTEXT, OB_CONTEXT, site_url, issuer_did, absolute_website, _file_url
from .did import platform_did_document, issuer_did_document
from .baking import bake_png
from .linkedin import build_add_to_profile_url
from .models import OpenBadgeAssertion
from . import services


def public_endpoint(view):
    """Attach permissive CORS and handle the OPTIONS preflight (OB-E53)."""
    @wraps(view)
    def wrapper(request, *args, **kwargs):
        if request.method == 'OPTIONS':
            response = HttpResponse(status=204)
        else:
            response = view(request, *args, **kwargs)
        response['Access-Control-Allow-Origin'] = '*'
        response['Access-Control-Allow-Methods'] = 'GET, OPTIONS'
        response['Access-Control-Allow-Headers'] = '*'
        return response
    return wrapper


def _json(data, status=200, content_type='application/json'):
    response = JsonResponse(data, status=status, json_dumps_params={'ensure_ascii': False})
    response['Content-Type'] = f'{content_type}; charset=utf-8'
    return response


def _not_found():
    return _json({'error': 'not_found'}, status=404)  # OB-E51 (JSON, never an HTML page)


# --------------------------------------------------------------------------- DID documents
@public_endpoint
def platform_did_view(request):
    return _json(platform_did_document(), content_type='application/did+json')


@public_endpoint
def issuer_did_view(request, issuer_id):
    issuer = IssuerProfile.objects.filter(pk=issuer_id).first()
    if issuer is None:
        return _not_found()
    return _json(issuer_did_document(issuer), content_type='application/did+json')


# --------------------------------------------------------------------------- assertions
@public_endpoint
def assertion_detail_view(request, assertion_id):
    assertion = OpenBadgeAssertion.objects.filter(pk=assertion_id).first()
    if assertion is None:
        return _not_found()
    if request.GET.get('format') == 'jwt':
        if not assertion.signed_jwt:
            return _not_found()
        return HttpResponse(assertion.signed_jwt, content_type='application/jwt')  # OB-E59
    # Revoked/scrubbed assertions still return 200 so verifiers can read them (OB-E52).
    return _json(assertion.credential_json or {}, content_type='application/ld+json')


@public_endpoint
def assertion_status_view(request, assertion_id):
    assertion = OpenBadgeAssertion.objects.filter(pk=assertion_id).first()
    if assertion is None:
        return _not_found()
    base = site_url()
    return _json({
        'id': f'{base}/ob/assertions/{assertion.pk}/status',
        'type': '1EdTechRevocationList',
        'revoked': assertion.revoked,
        'revocationReason': assertion.revocation_reason if assertion.revoked else None,
    })


# --------------------------------------------------------------------------- issuer / achievement
@public_endpoint
def issuer_profile_view(request, issuer_id):
    issuer = IssuerProfile.objects.filter(pk=issuer_id).first()
    if issuer is None:
        return _not_found()
    obj = {
        '@context': [VC_CONTEXT, OB_CONTEXT],
        'id': issuer_did(issuer.pk),
        'type': ['Profile'],
        'name': issuer.name,
    }
    website = absolute_website(issuer.website)
    if website:
        obj['url'] = website
    image = _file_url(issuer.profile_picture)
    if image:
        obj['image'] = {'id': image, 'type': 'Image'}
    return _json(obj, content_type='application/ld+json')


@public_endpoint
def achievement_view(request, key):
    """Resolve 'course-<id>' or 'cert-<id>' to a minimal Achievement definition."""
    from courses.models import Course
    name = description = None
    if key.startswith('course-'):
        course = Course.objects.filter(pk=key[len('course-'):]).first()
        if course:
            name, description = course.name, (course.description or course.name)
    elif key.startswith('cert-'):
        cert = Certificate.objects.filter(pk=key[len('cert-'):]).first()
        if cert:
            name = cert.course_name
            description = cert.description or cert.course_name
    if not name:
        return _not_found()
    return _json({
        '@context': [VC_CONTEXT, OB_CONTEXT],
        'id': f'{site_url()}/ob/achievements/{key}',
        'type': ['Achievement'],
        'name': name,
        'description': description,
        'criteria': {'narrative': f'Awarded upon completion of {name}.'},
    }, content_type='application/ld+json')


# --------------------------------------------------------------------------- recipient download
@login_required
def recipient_badge_download(request, certificate_id):
    certificate = Certificate.objects.filter(
        pk=certificate_id, recipient=request.user).first()
    if certificate is None:
        return _json({'error': 'not_found'}, status=404)
    assertion = OpenBadgeAssertion.objects.filter(certificate=certificate).first()
    if assertion is None:
        return _json({'error': 'no_badge'}, status=404)

    fmt = request.GET.get('format', 'json')
    if fmt == 'jwt':
        if not assertion.signed_jwt:
            return _json({'error': 'no_jwt'}, status=404)
        response = HttpResponse(assertion.signed_jwt, content_type='application/jwt')
        response['Content-Disposition'] = f'attachment; filename="badge-{assertion.pk}.jwt"'
        return response
    if fmt == 'png':
        source = certificate.diploma_file or certificate.issuer_certificate_image
        if not (source and assertion.signed_jwt):
            return _json({'error': 'baking_unavailable'}, status=409)  # OB-E56
        with source.open('rb') as fh:
            baked = bake_png(fh.read(), assertion.signed_jwt)
        response = HttpResponse(baked, content_type='image/png')
        response['Content-Disposition'] = f'attachment; filename="badge-{assertion.pk}.png"'
        return response
    response = _json(assertion.credential_json or {}, content_type='application/ld+json')
    response['Content-Disposition'] = f'attachment; filename="badge-{assertion.pk}.json"'
    return response


@login_required
@require_POST
def issuer_enable_open_badges(request):
    """Turn on Open Badges for the authenticated issuer and generate retroactively."""
    issuer_profile = getattr(request.user, 'issuer_profile', None)
    if issuer_profile is None or not (issuer_profile.is_active and issuer_profile.is_completed):
        return JsonResponse(
            {'error': gettext('Your issuer profile must be active to enable Open Badges.')},
            status=403)
    summary = services.enable_for_issuer(issuer_profile)
    return JsonResponse({'status': 'ok', 'summary': summary})


@login_required
@require_POST
def issuer_generate_selected(request):
    """Generate Open Badges for the certificate ids selected in the issuer's list.
    Scoped to the authenticated issuer (never touches another issuer's certificates)."""
    issuer_profile = getattr(request.user, 'issuer_profile', None)
    if issuer_profile is None or not (issuer_profile.is_active and issuer_profile.is_completed):
        return JsonResponse(
            {'error': gettext('Your issuer profile must be active to enable Open Badges.')},
            status=403)
    cert_ids = request.POST.getlist('certificate_ids')
    if not cert_ids:
        return JsonResponse({'error': gettext('Select at least one certificate.')}, status=400)
    summary = services.generate_for_certificate_ids(issuer_profile, cert_ids)
    return JsonResponse({'status': 'ok', 'summary': summary})


def linkedin_add_url(request, assertion_id):
    """Convenience: return the LinkedIn add-to-profile URL for a badge (JSON)."""
    assertion = OpenBadgeAssertion.objects.filter(pk=assertion_id).first()
    if assertion is None:
        return _json({'error': 'not_found'}, status=404)
    return JsonResponse({'url': build_add_to_profile_url(assertion)})
