# payments/urls.py
from django.urls import path
from . import views

urlpatterns = [
    path('checkout/', views.checkout, name='checkout'),
    path('process_order/', views.process_order, name='process_order'),  # NUEVO
    path('success/<int:payment_id>/', views.payment_success, name='payment_success'),
    path('failure/<int:payment_id>/', views.payment_failure, name='payment_failure'),
    path('pending/<int:payment_id>/', views.payment_pending, name='payment_pending'),
    path('webhook/', views.payment_webhook, name='payment_webhook'),
    path('history/', views.payment_history, name='payment_history'),
    path('detail/<int:payment_id>/', views.payment_detail, name='payment_detail'),
]