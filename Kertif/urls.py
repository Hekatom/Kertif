from django.contrib import admin
from django.urls import path, include
from django.conf import settings
from django.conf.urls.static import static

from openbadges import views as ob_views

urlpatterns = [
    path('i18n/', include('django.conf.urls.i18n')),
    path('admin/', admin.site.urls),
    #allauth urls
    path('accounts/', include('allauth.urls')),

    # Open Badges did:web resolution (must live at the domain root).
    path('.well-known/did.json', ob_views.platform_did_view, name='ob_platform_did'),
    path('issuers/<int:issuer_id>/did.json', ob_views.issuer_did_view, name='ob_issuer_did'),
    path('ob/', include('openbadges.urls')),

    #my apps
    path('', include('base.urls')),
    path('certificates/', include('certificates.urls')),
    path('courses/', include('courses.urls')),
    path('profiles/', include('profiles.urls')),
    path('verifications/', include('verifications.urls')),
    path('cart/', include('cart.urls')),
    path('payments/', include('payments.urls')),
    path('pages/', include('static_pages.urls')),
    path('blog/', include('blog.urls')),
    path('management/', include('management.urls')),
    path('digitization/', include('digitization.urls')),
    path('notifications/', include('notifications.urls')),

    #ckeditor
    path('ckeditor/', include('ckeditor_uploader.urls')),
]

# Serve media files in development
if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
    urlpatterns += static(settings.STATIC_URL, document_root=settings.STATIC_ROOT)