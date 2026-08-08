# digitization/urls.py
from django.urls import path
from . import views

urlpatterns = [
    # Upload
    path('upload/', views.digitization_upload, name='digitization_upload'),
    path('upload/<slug:order_type_slug>/', views.digitization_upload, name='digitization_upload_type'),

    # Checkout flow
    path('checkout/', views.digitization_checkout, name='digitization_checkout'),
    path('process/', views.digitization_process_order, name='digitization_process_order'),
    path('webhook/', views.digitization_webhook, name='digitization_webhook'),

    # Status pages
    path('success/<int:payment_id>/', views.digitization_success, name='digitization_success'),
    path('failure/<int:payment_id>/', views.digitization_failure, name='digitization_failure'),
    path('pending/<int:payment_id>/', views.digitization_pending, name='digitization_pending'),

    # Recipient views
    path('mis-certificados/', views.digitization_list, name='digitization_list'),
    path('certificado/<int:cert_id>/', views.digitization_detail, name='digitization_detail'),
    path('publico/<int:cert_id>/', views.digitization_public_detail, name='digitization_public_detail'),
]
