# notifications/urls.py
from django.urls import path
from . import views

urlpatterns = [
    path('emisor/', views.issuer_notification_list, name='issuer_notifications'),
    path('receptor/', views.recipient_notification_list, name='recipient_notifications'),
    path('<int:notification_id>/read/', views.notification_mark_read, name='notification_mark_read'),
    path('mark-all-read/', views.notification_mark_all_read, name='notification_mark_all_read'),
]
