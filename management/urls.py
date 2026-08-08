# management/urls.py
from django.urls import path
from . import views

urlpatterns = [
    # Main dashboard
    path('', views.dashboard, name='management_dashboard'),

    # Issuers
    path('issuers/', views.issuer_list, name='management_issuer_list'),
    path('issuers/<int:issuer_id>/', views.issuer_detail, name='management_issuer_detail'),
    path('issuers/<int:issuer_id>/toggle-active/', views.issuer_toggle_active, name='management_issuer_toggle_active'),

    # Recipients
    path('recipients/', views.recipient_list, name='management_recipient_list'),
    path('recipients/<int:recipient_id>/', views.recipient_detail, name='management_recipient_detail'),

    # Certificates
    path('certificates/', views.certificate_list, name='management_certificate_list'),
    path('certificates/<int:certificate_id>/', views.certificate_detail, name='management_certificate_detail'),
    path('certificates/<int:certificate_id>/activate/', views.certificate_activate, name='management_certificate_activate'),

    # Payments
    path('payments/', views.payment_list, name='management_payment_list'),
    path('payments/<int:payment_id>/', views.payment_detail, name='management_payment_detail'),

    # Verifications
    path('verifications/', views.verification_list, name='management_verification_list'),
    path('verifications/<int:verification_id>/', views.verification_detail, name='management_verification_detail'),
    path('verifications/<int:verification_id>/approve/', views.verification_approve, name='management_verification_approve'),
    path('verifications/<int:verification_id>/reject/', views.verification_reject, name='management_verification_reject'),

    # Blog
    path('blog/', views.blog_overview, name='management_blog_overview'),

    # Coupons
    path('coupons/', views.coupon_list, name='management_coupon_list'),
    path('coupons/create/', views.coupon_create, name='management_coupon_create'),
    path('coupons/<int:coupon_id>/', views.coupon_detail, name='management_coupon_detail'),
    path('coupons/<int:coupon_id>/edit/', views.coupon_edit, name='management_coupon_edit'),
    path('coupons/<int:coupon_id>/toggle/', views.coupon_toggle_active, name='management_coupon_toggle'),

    # User permissions (superuser only)
    path('users/', views.user_list_for_permissions, name='management_user_list'),
    path('users/<int:user_id>/permissions/', views.user_permissions, name='management_user_permissions'),

    # Superuser only — Sensitive Management
    path('settings/', views.platform_settings, name='management_settings'),
    path('settings/save/', views.save_settings, name='management_save_settings'),
    path('settings/env/', views.env_editor, name='management_env_editor'),
    path('settings/env/save/', views.save_env, name='management_save_env'),

    # Contact Requests
    path('contacts/', views.contact_request_list, name='management_contact_request_list'),
    path('contacts/<int:contact_id>/', views.contact_request_detail, name='management_contact_request_detail'),
    path('contacts/<int:contact_id>/read/', views.contact_request_mark_read, name='management_contact_request_mark_read'),

    # Custom Issuer Pricing
    path('pricing/', views.issuer_pricing_list, name='management_issuer_pricing_list'),
    path('pricing/<int:issuer_id>/edit/', views.issuer_pricing_edit, name='management_issuer_pricing_edit'),

    # Digitization
    path('digitization/', views.digitization_cert_list, name='management_digitization_list'),
    path('digitization/<int:cert_id>/', views.digitization_cert_detail, name='management_digitization_cert_detail'),
]
