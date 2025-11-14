from django.urls import path
from . import views

urlpatterns = [
    path('issuer/', views.issuer_verification, name='issuer_verification'),
]