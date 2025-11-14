from django.contrib import admin
from django.urls import path, include
from django.conf import settings
from django.conf.urls.static import static

urlpatterns = [
    path('admin/', admin.site.urls),
    #allauth urls
    path('accounts/', include('allauth.urls')),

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

    #ckeditor
    path('ckeditor/', include('ckeditor_uploader.urls')),
]

# Serve media files in development
if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
    urlpatterns += static(settings.STATIC_URL, document_root=settings.STATIC_ROOT)