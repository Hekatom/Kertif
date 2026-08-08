from django.shortcuts import render, redirect, get_object_or_404
from django.contrib import messages
from django.core.paginator import Paginator, EmptyPage, PageNotAnInteger
from django.db.models import Q, Count
from django.contrib.auth.decorators import login_required
from base.models import Language
from profiles.models import IssuerProfile
from certificates.models import Certificate
from .models import (
    Course, 
    DurationUnit, 
    CourseType, 
    OfficialValidityInstitution,
    CourseLanguageRel,
    CourseOfficialValidityInstitutionRel
)
from django.utils import timezone
from django.db import transaction
from django.utils.translation import gettext
from profiles.decorators import issuer_active_required

@login_required
@issuer_active_required
def issuer_course_list(request):
    """Lista de cursos del emisor con búsqueda, filtros y ordenamiento"""
    try:
        issuer_profile = request.user.issuer_profile
    except IssuerProfile.DoesNotExist:
        messages.error(request, gettext('You need to create an issuer profile.'))
        return redirect('profile_completion')

    # Anotar con conteo de certificados
    courses = Course.objects.filter(
        issuer_profile=issuer_profile,
        deleted=False
    ).annotate(
        certificates_count=Count('certificates', filter=Q(certificates__unlinked_certificate=False))
    )
    
    # Búsqueda
    q = request.GET.get("q", "")
    if q:
        courses = courses.filter(
            Q(id__icontains=q) |
            Q(name__icontains=q) |
            Q(course_type__name__icontains=q)
        )
    
    # Filtro por tipo de curso
    selected_types = request.GET.getlist("course_types[]")
    if selected_types:
        courses = courses.filter(course_type__id__in=selected_types)
    
    # Ordenamiento
    sort = request.GET.get("sort", "")
    if sort == "name_asc":
        courses = courses.order_by("name")
    elif sort == "name_desc":
        courses = courses.order_by("-name")
    elif sort == "certificates_desc":
        courses = courses.order_by("-certificates_count")
    elif sort == "certificates_asc":
        courses = courses.order_by("certificates_count")
    else:
        courses = courses.order_by("-creation_date")
    
    # Paginación
    paginator = Paginator(courses, 50)
    page_number = request.GET.get("page")
    page_obj = paginator.get_page(page_number)
    
    # Conteo para mostrar "X-Y de Z"
    start_index = (page_obj.number - 1) * paginator.per_page + 1 if paginator.count else 0
    end_index = min(start_index + paginator.per_page - 1, paginator.count)
    
    # Contexto
    course_types = CourseType.objects.all()
    context = {
        "page_title": gettext("Registered courses"),
        "page_obj": page_obj,
        "course_types": course_types,
        "total_courses": paginator.count,
        "start_index": start_index,
        "end_index": end_index,
        "q": q,
        "selected_types": selected_types,
        "sort": sort,
    }
    
    return render(request, "courses/issuer_course_list.html", context)


@login_required
@issuer_active_required
def issuer_course_create(request):
    """Crear nuevo curso"""
    try:
        issuer_profile = request.user.issuer_profile
    except IssuerProfile.DoesNotExist:
        messages.error(request, gettext('You need to create an issuer profile before creating courses.'))
        return redirect('profile_completion')
    
    if request.method == 'POST':
        try:
            # Obtener datos básicos del curso
            name = request.POST.get('name')
            duration = request.POST.get('duration')
            duration_units_id = request.POST.get('duration_units')
            course_type_id = request.POST.get('course_type')
            official_validity = request.POST.get('official_validity') == 'on'
            official_validity_number = request.POST.get('official_validity_number', '').strip()
            
            # Campos override
            use_override = request.POST.get('use_override_institution') == 'on'
            override_name = request.POST.get('official_validity_institution_override_name', '').strip()
            
            # Archivos
            course_image = request.FILES.get('image')
            override_image = request.FILES.get('official_validity_institution_override_image')
            
            # Multi-selects
            language_ids = request.POST.getlist('languages')
            institution_ids = request.POST.getlist('official_validity_institutions')
            
            # Validar campos requeridos
            if not name or not duration or not duration_units_id or not course_type_id:
                messages.error(request, gettext('Please complete all required fields.'))
                return redirect('issuer_course_create')

            if not language_ids:
                messages.error(request, gettext('Please select at least one language.'))
                return redirect('issuer_course_create')

            # Validate numeric duration before touching the DB (avoid a raw ValueError path).
            if not str(duration).isdigit():
                messages.error(request, gettext('The duration must be a valid integer.'))
                return redirect('issuer_course_create')

            # Validate referenced records exist up-front — don't rely on DB FK enforcement
            # (SQLite does not enforce it) and avoid creating a half-valid course.
            if not (str(duration_units_id).isdigit()
                    and DurationUnit.objects.filter(id=duration_units_id).exists()):
                messages.error(request, gettext('The selected duration unit is not valid.'))
                return redirect('issuer_course_create')
            if not (str(course_type_id).isdigit()
                    and CourseType.objects.filter(id=course_type_id).exists()):
                messages.error(request, gettext('The selected course type is not valid.'))
                return redirect('issuer_course_create')
            if (not all(str(l).isdigit() for l in language_ids)
                    or Language.objects.filter(id__in=language_ids).count() != len(set(language_ids))):
                messages.error(request, gettext('One or more selected languages are not valid.'))
                return redirect('issuer_course_create')
            if official_validity and institution_ids and (
                    not all(str(i).isdigit() for i in institution_ids)
                    or OfficialValidityInstitution.objects.filter(id__in=institution_ids).count()
                    != len(set(institution_ids))):
                messages.error(request, gettext('One or more selected institutions are not valid.'))
                return redirect('issuer_course_create')

            # All-or-nothing: course + its relations must commit together (no partial course).
            with transaction.atomic():
                course = Course.objects.create(
                    user=request.user,
                    issuer_profile=issuer_profile,
                    name=name,
                    duration=int(duration),
                    duration_units_id=duration_units_id,
                    course_type_id=course_type_id,
                    official_validity=official_validity,
                    official_validity_number=official_validity_number if official_validity else None,
                    official_validity_institution_override_name=override_name if use_override else None,
                )

                # Manejar imágenes
                if course_image:
                    course.image = course_image

                if override_image and use_override:
                    course.official_validity_institution_override_image = override_image

                course.save()

                # Crear relaciones de idiomas
                for language_id in language_ids:
                    CourseLanguageRel.objects.create(
                        course=course,
                        language_id=language_id
                    )

                # Crear relaciones de instituciones de validez oficial
                if official_validity and institution_ids:
                    for institution_id in institution_ids:
                        CourseOfficialValidityInstitutionRel.objects.create(
                            course=course,
                            official_validity_institution_id=institution_id
                        )

            messages.success(request, gettext('Course "%(name)s" created successfully.') % {'name': name})
            return redirect('issuer_course_list')

        except Exception as e:
            messages.error(request, gettext('Error creating the course: %(error)s') % {'error': str(e)})
            return redirect('issuer_course_create')
    
    # GET - mostrar formulario
    context = {
        'page_title': gettext('Register new course'),
        'languages': Language.objects.all(),
        'duration_units': DurationUnit.objects.all(),
        'course_types': CourseType.objects.all(),
        'official_validity_institutions': OfficialValidityInstitution.objects.all(),
        'issuer_profile': issuer_profile,
    }
    return render(request, 'courses/issuer_course_create.html', context)


@login_required
@issuer_active_required
def issuer_course_detail(request, course_id):
    """Mostrar detalles del curso con certificados emitidos"""
    # Obtener curso y verificar ownership
    try:
        course = Course.objects.select_related(
            'duration_units',
            'course_type',
            'issuer_profile',
            'user'
        ).prefetch_related(
            'languages',
            'validity_institutions'
        ).filter(
            deleted=False
        ).get(id=course_id)
    except Course.DoesNotExist:
        messages.error(request, gettext('The course does not exist.'))
        return redirect('issuer_course_list')

    # Verificar que el usuario es el dueño
    if course.user != request.user:
        messages.error(request, gettext('You do not have permission to view this course.'))
        return redirect('issuer_course_list')
    
    # Obtener idiomas del curso
    course_languages = course.languages.all()
    
    # Obtener instituciones de validez oficial
    validity_institutions = course.validity_institutions.all()
    
    # Obtener certificados del curso
    certificates = Certificate.objects.filter(
        course=course,
        unlinked_certificate=False
    ).select_related('status', 'recipient', 'recipient__recipient_profile').order_by('-creation_date')
    
    # Búsqueda de certificados
    search_query = request.GET.get('search', '').strip()
    if search_query:
        certificates = certificates.filter(
            Q(id__icontains=search_query) |
            Q(recipient_email__icontains=search_query) |
            Q(recipient__recipient_profile__name__icontains=search_query) |
            Q(recipient__recipient_profile__last_name__icontains=search_query)
        )
    
    # Paginación de certificados
    paginator = Paginator(certificates, 50)
    page = request.GET.get('page', 1)
    
    try:
        certificates_page = paginator.page(page)
    except PageNotAnInteger:
        certificates_page = paginator.page(1)
    except EmptyPage:
        certificates_page = paginator.page(paginator.num_pages)
    
    # Calcular rangos para display
    start_index = (certificates_page.number - 1) * paginator.per_page + 1 if paginator.count else 0
    end_index = min(certificates_page.number * paginator.per_page, paginator.count)
    
    context = {
        'page_title': gettext('Course details: %(name)s') % {'name': course.name},
        'course': course,
        'course_languages': course_languages,
        'validity_institutions': validity_institutions,
        'certificates': certificates_page,
        'search_query': search_query,
        'start_index': start_index,
        'end_index': end_index,
        'total_certificates': paginator.count,
    }
    
    return render(request, 'courses/issuer_course_detail.html', context)


@login_required
@issuer_active_required
def issuer_course_edit(request, course_id):
    """Editar curso existente"""
    # Obtener curso y verificar ownership
    course = get_object_or_404(Course, id=course_id, user=request.user, deleted=False)
    issuer_profile = course.issuer_profile
    
    if request.method == 'POST':
        try:
            # Campos obligatorios
            name = request.POST.get('name', '').strip()
            duration = request.POST.get('duration')
            duration_units_id = request.POST.get('duration_units')
            course_type_id = request.POST.get('course_type')
            
            # Campos opcionales
            official_validity = request.POST.get('official_validity') == 'on'
            official_validity_number = request.POST.get('official_validity_number', '').strip()
            use_override = request.POST.get('use_override_institution') == 'on'
            override_name = request.POST.get('official_validity_institution_override_name', '').strip()
            
            # Archivos
            new_image = request.FILES.get('image')
            new_override_image = request.FILES.get('official_validity_institution_override_image')
            remove_image = request.POST.get('remove_image') == 'on'
            
            # Multi-selects
            language_ids = request.POST.getlist('languages')
            institution_ids = request.POST.getlist('official_validity_institutions')
            
            # Validar requeridos
            if not name or not duration or not duration_units_id or not course_type_id:
                messages.error(request, gettext('Please complete all required fields.'))
                return redirect('issuer_course_edit', course_id=course.id)

            if not language_ids:
                messages.error(request, gettext('Please select at least one language.'))
                return redirect('issuer_course_edit', course_id=course.id)

            # Validate numeric duration before touching the DB.
            if not str(duration).isdigit():
                messages.error(request, gettext('The duration must be a valid integer.'))
                return redirect('issuer_course_edit', course_id=course.id)

            # Validate referenced records exist up-front (don't rely on DB FK enforcement).
            if not (str(duration_units_id).isdigit()
                    and DurationUnit.objects.filter(id=duration_units_id).exists()):
                messages.error(request, gettext('The selected duration unit is not valid.'))
                return redirect('issuer_course_edit', course_id=course.id)
            if not (str(course_type_id).isdigit()
                    and CourseType.objects.filter(id=course_type_id).exists()):
                messages.error(request, gettext('The selected course type is not valid.'))
                return redirect('issuer_course_edit', course_id=course.id)
            if (not all(str(l).isdigit() for l in language_ids)
                    or Language.objects.filter(id__in=language_ids).count() != len(set(language_ids))):
                messages.error(request, gettext('One or more selected languages are not valid.'))
                return redirect('issuer_course_edit', course_id=course.id)
            if official_validity and institution_ids and (
                    not all(str(i).isdigit() for i in institution_ids)
                    or OfficialValidityInstitution.objects.filter(id__in=institution_ids).count()
                    != len(set(institution_ids))):
                messages.error(request, gettext('One or more selected institutions are not valid.'))
                return redirect('issuer_course_edit', course_id=course.id)

            # All-or-nothing: relations are deleted+recreated, so a bad id must not strand the course
            # without languages — roll the whole edit back on any failure.
            with transaction.atomic():
                # Actualizar datos básicos
                course.name = name
                course.duration = int(duration)
                course.duration_units_id = duration_units_id
                course.course_type_id = course_type_id
                course.official_validity = official_validity
                course.official_validity_number = official_validity_number if official_validity else None
                course.official_validity_institution_override_name = override_name if use_override else None

                # Manejo de imagen del curso
                if remove_image and course.image:
                    course.image.delete(save=False)
                    course.image = None
                elif new_image:
                    if course.image:
                        course.image.delete(save=False)
                    course.image = new_image

                # Manejo de imagen de institución override
                if new_override_image and use_override:
                    if course.official_validity_institution_override_image:
                        course.official_validity_institution_override_image.delete(save=False)
                    course.official_validity_institution_override_image = new_override_image

                course.save()

                # Actualizar relaciones de idiomas
                CourseLanguageRel.objects.filter(course=course).delete()
                for lang_id in language_ids:
                    CourseLanguageRel.objects.create(course=course, language_id=lang_id)

                # Actualizar relaciones de instituciones
                CourseOfficialValidityInstitutionRel.objects.filter(course=course).delete()
                if official_validity and institution_ids:
                    for inst_id in institution_ids:
                        CourseOfficialValidityInstitutionRel.objects.create(
                            course=course,
                            official_validity_institution_id=inst_id
                        )

            messages.success(request, gettext('Course "%(name)s" updated successfully.') % {'name': course.name})
            return redirect('issuer_course_list')

        except Exception as e:
            messages.error(request, gettext('Error updating the course: %(error)s') % {'error': str(e)})
            return redirect('issuer_course_edit', course_id=course.id)
    
    # GET - Obtener datos para el formulario
    selected_languages = CourseLanguageRel.objects.filter(course=course).values_list('language_id', flat=True)
    selected_institutions = CourseOfficialValidityInstitutionRel.objects.filter(
        course=course
    ).values_list('official_validity_institution_id', flat=True)
    
    context = {
        'page_title': gettext('Edit course: %(name)s') % {'name': course.name},
        'course': course,
        'languages': Language.objects.all(),
        'duration_units': DurationUnit.objects.all(),
        'course_types': CourseType.objects.all(),
        'official_validity_institutions': OfficialValidityInstitution.objects.all(),
        'selected_languages': selected_languages,
        'selected_institutions': selected_institutions,
        'issuer_profile': issuer_profile,
    }
    
    return render(request, 'courses/issuer_course_edit.html', context)

@login_required
@issuer_active_required
def issuer_course_delete(request, course_id):
    """Marcar curso como eliminado (deleted=True) sin borrar certificados."""
    course = get_object_or_404(Course, id=course_id, user=request.user)

    if request.method == "POST":
        course.deleted = True
        course.deletion_date = timezone.now()
        course.save()

        messages.success(request, gettext('The course "%(name)s" was deleted successfully.') % {'name': course.name})
        return redirect('issuer_course_list')

    messages.error(request, gettext("Invalid request."))
    return redirect('issuer_course_list')