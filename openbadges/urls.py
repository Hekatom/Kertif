from django.urls import path

from . import views

# Mounted at /ob/ . Assertion/issuer/achievement URLs are public, CORS-enabled, and match
# the credential 'id' values produced by the builder (no trailing slash).
urlpatterns = [
    path('assertions/<int:assertion_id>', views.assertion_detail_view, name='ob_assertion_detail'),
    path('assertions/<int:assertion_id>/status', views.assertion_status_view, name='ob_assertion_status'),
    path('assertions/<int:assertion_id>/linkedin', views.linkedin_add_url, name='ob_linkedin_add'),
    path('issuers/<int:issuer_id>', views.issuer_profile_view, name='ob_issuer_profile'),
    path('achievements/<str:key>', views.achievement_view, name='ob_achievement'),

    # Authenticated
    path('certificates/<int:certificate_id>/download', views.recipient_badge_download, name='ob_recipient_download'),
    path('issuer/enable', views.issuer_enable_open_badges, name='ob_issuer_enable'),
    path('issuer/generate-selected', views.issuer_generate_selected, name='ob_issuer_generate_selected'),
]
