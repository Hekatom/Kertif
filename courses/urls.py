from . import views
from django.urls import path

urlpatterns = [
    path('issuer_list/', views.issuer_course_list, name='issuer_course_list'),
    path('issuer_create/', views.issuer_course_create, name='issuer_course_create'),
    path('course/<int:course_id>/', views.issuer_course_detail, name='issuer_course_detail'),
    path('course/edit/<int:course_id>/', views.issuer_course_edit, name='issuer_course_edit'),
    path('issuer/courses/<int:course_id>/delete/', views.issuer_course_delete, name='issuer_course_delete'),
    #path('recipient_list/', views.recipient_certificate_list, name='recipient_certificate_list'),
]