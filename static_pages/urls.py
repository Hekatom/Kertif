from django.urls import path
from . import views

urlpatterns = [
    path("faq/", views.faq_view, name="faq"),
    path("privacy/", views.privacy_view, name="privacy"),
    path("terms/", views.terms_view, name="terms"),
    path("policy/", views.policy_view, name="policy"),
]
