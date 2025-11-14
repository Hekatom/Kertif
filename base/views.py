from django.shortcuts import render
from django.contrib.auth.decorators import login_required
from django.db.models import Count
from certificates.models import Certificate
from courses.models import Course
from profiles.decorators import issuer_active_required  # NUEVO

def index(request):
    return render(request, 'base/index.html')

def issuer_base(request):
    return render(request, 'base/issuer_base.html')

def recipient_base(request):
    return render(request, 'base/recipient_base.html')

@login_required
@issuer_active_required  # NUEVO - Requiere cuenta activa
def issuer_dashboard(request):
    # Verificar que el usuario tenga un issuer_profile
    if not hasattr(request.user, 'issuer_profile'):
        context = {'page_title': 'Tablero de Emisor'}
        return render(request, 'base/issuer_dashboard.html', context)
    
    issuer_profile = request.user.issuer_profile
    
    # Contar certificados emitidos (no desvinculados)
    total_certificates = Certificate.objects.filter(
        issuer_relationships__issuer=request.user,
        unlinked_certificate=False
    ).count()

    # Contar certificados emitidos (desvinculados)
    total_unlinked_certificates = Certificate.objects.filter(
        issuer_relationships__issuer=request.user,
        unlinked_certificate=True
    ).count()
    
    # Contar cursos del emisor
    total_courses = Course.objects.filter(
        issuer_profile=issuer_profile
    ).count()
    
    # Contar usuarios únicos que han recibido certificados (recipients únicos)
    total_recipients = Certificate.objects.filter(
        issuer_relationships__issuer=request.user,
        unlinked_certificate=False
    ).values('recipient_email').distinct().count()
    
    context = {
        'page_title': 'Tablero de Emisor',
        'total_certificates': total_certificates,
        'total_unlinked_certificates': total_unlinked_certificates,
        'total_courses': total_courses,
        'total_recipients': total_recipients,
    }
    
    return render(request, 'base/issuer_dashboard.html', context)