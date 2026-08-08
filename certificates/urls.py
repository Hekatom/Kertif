from . import views
from django.urls import path


urlpatterns = [
    # Listas de certificados
    path('issuer_list/', views.issuer_certificate_list, name='issuer_certificate_list'),
    path('recipient_list/', views.recipient_certificate_list, name='recipient_certificate_list'),
    path('certificate_base/', views.certificate_base, name='certificate_base'),
    
    # Creación de certificados - NUEVO FLUJO
    path('issuer_create/', views.issuer_certificate_create, name='issuer_certificate_create'),  # Selector de curso y modo
    path('issuer_create/single/', views.issuer_certificate_create_single, name='issuer_certificate_create_single'),  # Emisión única sin curso
    path('issuer_create/single/<int:course_id>/', views.issuer_certificate_create_single, name='issuer_certificate_create_single_from_course'),  # Emisión única con curso
    path('issuer_create/bulk/', views.issuer_certificate_create_bulk, name='issuer_certificate_create_bulk'),  # Emisión en volumen sin curso
    path('issuer_create/bulk/<int:course_id>/', views.issuer_certificate_create_bulk, name='issuer_certificate_create_bulk_from_course'),  # Emisión en volumen con curso
    path('bulk/template/', views.download_bulk_template, name='download_bulk_template'),  # Descargar plantilla Excel
    
    # Utilidades
    path('check_recipient_email/', views.check_recipient_email, name='check_recipient_email'),
    
    # Gestión de certificados
    path('unlink/<int:certificate_id>/', views.unlink_certificate, name='unlink_certificate'),
    path('related_recipients/', views.issuer_related_recipients, name='issuer_related_recipients'),
    path('relation/', views.recipient_certificate_relation, name='recipient_certificate_relation'),
    
    # Recipient certificate claiming (first-time link)
    path('accept/<int:certificate_id>/', views.recipient_accept_certificate, name='recipient_accept_certificate'),

    # Issuer email correction (only while not linked)
    path('update_email/<int:certificate_id>/', views.issuer_update_recipient_email, name='issuer_update_recipient_email'),

    # Unlinked certificate history
    path('desvinculados/emisor/', views.issuer_unlinked_list, name='issuer_unlinked_list'),
    path('desvinculados/receptor/', views.recipient_unlinked_list, name='recipient_unlinked_list'),

    # Relink flow
    path('relink/request/<int:certificate_id>/', views.issuer_request_relink, name='issuer_request_relink'),
    path('relink/accept/<int:request_id>/', views.recipient_accept_relink, name='recipient_accept_relink'),
    path('relink/ignore/<int:request_id>/', views.recipient_ignore_relink, name='recipient_ignore_relink'),

    # Detalles de certificados
    path('detail/issuer/<int:certificate_id>/', views.issuer_certificate_detail, name='issuer_certificate_detail'),
    path('detail/recipient/<int:certificate_id>/', views.recipient_certificate_detail, name='recipient_certificate_detail'),
    path('detail/public/<int:certificate_id>/', views.public_certificate_detail, name='public_certificate_detail'),
    
    # Descargas
    path('diploma/download/<int:certificate_id>/', views.download_diploma, name='download_diploma'),
]