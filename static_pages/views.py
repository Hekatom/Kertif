from django.shortcuts import render, get_object_or_404
from .models import StaticPage

def faq_view(request):
    page = get_object_or_404(StaticPage, slug="faq")
    return render(request, "static_pages/faq.html", {"page": page})

def privacy_view(request):
    page = get_object_or_404(StaticPage, slug="privacy")
    return render(request, "static_pages/privacy.html", {"page": page})

def terms_view(request):
    page = get_object_or_404(StaticPage, slug="terms")
    return render(request, "static_pages/terms.html", {"page": page})

def policy_view(request):
    page = get_object_or_404(StaticPage, slug="policy")
    return render(request, "static_pages/policy.html", {"page": page})
