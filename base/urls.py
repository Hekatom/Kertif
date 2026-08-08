from . import views
from django.urls import path

urlpatterns = [
    path('', views.index, name='home'),
    path('issuer_base/', views.issuer_base, name='issuer_base'),
    path('recipient_base/', views.recipient_base, name='recipient_base'),
    path('issuer_dashboard/', views.issuer_dashboard, name='issuer_dashboard'),
    path('contacto/', views.contact_request_create, name='contact_request_create'),
]