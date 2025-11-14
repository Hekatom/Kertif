from django.urls import path
from . import views

urlpatterns = [
    path('complete/', views.profile_completion, name='profile_completion'),

    # Public profiles
    path('issuer/<int:profile_id>/', views.public_issuer_profile, name='public_issuer_profile'),
    path('recipient/<int:profile_id>/', views.public_recipient_profile, name='public_recipient_profile'),
    
    # Edit profiles
    path('issuer/edit/', views.issuer_profile, name='issuer_profile'),
    path('recipient/edit/', views.recipient_profile, name='recipient_profile'),

    # Account settings
    path('settings/', views.account_settings, name='account_settings'),
    path('deactivate/', views.deactivate_account, name='deactivate_account'),

    # Logout instantáneo (opcional)
    path('logout/', views.instant_logout, name='instant_logout'),
]