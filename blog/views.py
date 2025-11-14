from django.shortcuts import render, get_object_or_404, redirect
from django.contrib import messages
from django.core.paginator import Paginator
from django.db.models import Q, Count
from django.views.decorators.http import require_POST
from django.http import JsonResponse
from .models import Post, PostCategory, PostTag, PostComment, NewsletterSubscriber


def blog_home(request):
    """
    Vista principal del blog
    Muestra posts publicados con paginación
    """
    # Posts publicados ordenados por fecha
    posts_list = Post.objects.filter(status='published').select_related(
        'category'
    ).prefetch_related('tags')
    
    # Búsqueda
    search_query = request.GET.get('q', '')
    if search_query:
        posts_list = posts_list.filter(
            Q(title__icontains=search_query) |
            Q(content__icontains=search_query) |
            Q(excerpt__icontains=search_query)
        )
    
    # Paginación
    paginator = Paginator(posts_list, 9)  # 9 posts por página
    page_number = request.GET.get('page')
    posts = paginator.get_page(page_number)
    
    # Posts destacados (solo si no hay búsqueda)
    featured_posts = None
    if not search_query:
        featured_posts = Post.objects.filter(
            status='published',
            is_featured=True
        ).select_related('category')[:3]
    
    # Categorías activas con conteo de posts
    categories = PostCategory.objects.filter(is_active=True).annotate(
        post_count=Count('posts', filter=Q(posts__status='published'))
    )
    
    # Tags populares (los que tienen más posts)
    popular_tags = PostTag.objects.annotate(
        post_count=Count('posts', filter=Q(posts__status='published'))
    ).filter(post_count__gt=0).order_by('-post_count')[:10]
    
    context = {
        'page_title': 'Blog',
        'posts': posts,
        'featured_posts': featured_posts,
        'categories': categories,
        'popular_tags': popular_tags,
        'search_query': search_query,
    }
    
    return render(request, 'blog/blog_home.html', context)


def blog_post_detail(request, slug):
    """
    Vista de detalle de un post
    """
    post = get_object_or_404(
        Post.objects.select_related('category').prefetch_related('tags'),
        slug=slug,
        status='published'
    )
    
    # Incrementar contador de vistas
    post.increment_views()
    
    # Comentarios aprobados
    comments = post.get_approved_comments()
    
    # Posts relacionados
    related_posts = post.get_related_posts(limit=3)
    
    # Procesar formulario de comentario
    if request.method == 'POST' and post.allow_comments:
        name = request.POST.get('name', '').strip()
        email = request.POST.get('email', '').strip()
        website = request.POST.get('website', '').strip()
        content = request.POST.get('content', '').strip()
        parent_id = request.POST.get('parent_id')
        
        if name and email and content:
            # Obtener IP del usuario
            x_forwarded_for = request.META.get('HTTP_X_FORWARDED_FOR')
            if x_forwarded_for:
                ip_address = x_forwarded_for.split(',')[0]
            else:
                ip_address = request.META.get('REMOTE_ADDR')
            
            # Crear comentario
            comment = PostComment.objects.create(
                post=post,
                name=name,
                email=email,
                website=website if website else None,
                content=content,
                parent_id=parent_id if parent_id else None,
                ip_address=ip_address,
                is_approved=False  # Requiere aprobación
            )
            
            messages.success(
                request,
                '¡Gracias por tu comentario! Será publicado después de ser revisado.'
            )
            return redirect('blog_post_detail', slug=slug)
        else:
            messages.error(request, 'Por favor completa todos los campos requeridos.')
    
    context = {
        'page_title': post.title,
        'post': post,
        'comments': comments,
        'related_posts': related_posts,
    }
    
    return render(request, 'blog/blog_post_detail.html', context)


def blog_category(request, slug):
    """
    Vista de posts por categoría
    """
    category = get_object_or_404(PostCategory, slug=slug, is_active=True)
    
    posts_list = Post.objects.filter(
        status='published',
        category=category
    ).select_related('category').prefetch_related('tags')
    
    # Paginación
    paginator = Paginator(posts_list, 9)
    page_number = request.GET.get('page')
    posts = paginator.get_page(page_number)
    
    # Otras categorías
    other_categories = PostCategory.objects.filter(
        is_active=True
    ).exclude(id=category.id).annotate(
        post_count=Count('posts', filter=Q(posts__status='published'))
    )
    
    context = {
        'page_title': f'Categoría: {category.name}',
        'category': category,
        'posts': posts,
        'other_categories': other_categories,
    }
    
    return render(request, 'blog/blog_category.html', context)


def blog_tag(request, slug):
    """
    Vista de posts por tag
    """
    tag = get_object_or_404(PostTag, slug=slug)
    
    posts_list = Post.objects.filter(
        status='published',
        tags=tag
    ).select_related('category').prefetch_related('tags')
    
    # Paginación
    paginator = Paginator(posts_list, 9)
    page_number = request.GET.get('page')
    posts = paginator.get_page(page_number)
    
    # Otros tags populares
    other_tags = PostTag.objects.annotate(
        post_count=Count('posts', filter=Q(posts__status='published'))
    ).filter(post_count__gt=0).exclude(id=tag.id).order_by('-post_count')[:10]
    
    context = {
        'page_title': f'Etiqueta: {tag.name}',
        'tag': tag,
        'posts': posts,
        'other_tags': other_tags,
    }
    
    return render(request, 'blog/blog_tag.html', context)


@require_POST
def newsletter_subscribe(request):
    """
    Vista para suscribirse al newsletter (AJAX)
    """
    email = request.POST.get('email', '').strip()
    name = request.POST.get('name', '').strip()
    
    if not email:
        return JsonResponse({
            'success': False,
            'message': 'Por favor ingresa un email válido.'
        }, status=400)
    
    try:
        # Verificar si ya existe
        subscriber, created = NewsletterSubscriber.objects.get_or_create(
            email=email,
            defaults={'name': name}
        )
        
        if not created:
            if subscriber.is_active:
                return JsonResponse({
                    'success': False,
                    'message': 'Este email ya está suscrito.'
                })
            else:
                # Reactivar suscripción
                subscriber.is_active = True
                subscriber.unsubscribed_at = None
                subscriber.save()
                
                return JsonResponse({
                    'success': True,
                    'message': '¡Tu suscripción ha sido reactivada!'
                })
        
        return JsonResponse({
            'success': True,
            'message': '¡Te has suscrito exitosamente al newsletter!'
        })
        
    except Exception as e:
        return JsonResponse({
            'success': False,
            'message': f'Error al procesar la suscripción: {str(e)}'
        }, status=500)


def newsletter_unsubscribe(request, token):
    """
    Vista para cancelar suscripción al newsletter
    """
    try:
        subscriber = get_object_or_404(NewsletterSubscriber, unsubscribe_token=token)
        
        if request.method == 'POST':
            subscriber.unsubscribe()
            messages.success(
                request,
                'Tu suscripción ha sido cancelada exitosamente.'
            )
            return redirect('blog_home')
        
        context = {
            'page_title': 'Cancelar Suscripción',
            'subscriber': subscriber,
        }
        
        return render(request, 'blog/newsletter_unsubscribe.html', context)
        
    except Exception as e:
        messages.error(request, 'Token de cancelación inválido.')
        return redirect('blog_home')