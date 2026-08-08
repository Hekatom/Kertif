# blog/views.py
from django.shortcuts import render, get_object_or_404, redirect
from django.contrib import messages
from django.core.paginator import Paginator
from django.db.models import Q, Count, F
from django.views.decorators.http import require_POST
from django.http import JsonResponse
from django.utils import timezone
from django.utils.translation import gettext
from .models import Post, PostCategory, PostTag, PostComment


def _get_active_public_coupons(limit=3):
    """Return up to `limit` currently-valid public coupons.
    Imported lazily to avoid circular imports at module load.
    """
    from payments.models import Coupon
    now = timezone.now()
    return Coupon.objects.filter(
        is_active=True,
        is_public=True,
        valid_from__lte=now,
    ).filter(
        Q(valid_until__isnull=True) | Q(valid_until__gte=now)
    ).exclude(
        max_uses__isnull=False,
        times_used__gte=F('max_uses'),
    ).order_by('valid_until', '-created_at')[:limit]


def blog_home(request):
    posts_list = Post.objects.filter(status='published').select_related(
        'category'
    ).prefetch_related('tags')
    search_query = request.GET.get('q', '')
    if search_query:
        posts_list = posts_list.filter(
            Q(title__icontains=search_query) |
            Q(content__icontains=search_query) |
            Q(excerpt__icontains=search_query)
        )
    paginator = Paginator(posts_list, 9)
    page_number = request.GET.get('page')
    posts = paginator.get_page(page_number)
    featured_posts = None
    if not search_query:
        featured_posts = Post.objects.filter(
            status='published', is_featured=True
        ).select_related('category')[:3]
    categories = PostCategory.objects.filter(is_active=True).annotate(
        post_count=Count('posts', filter=Q(posts__status='published'))
    )
    popular_tags = PostTag.objects.annotate(
        post_count=Count('posts', filter=Q(posts__status='published'))
    ).filter(post_count__gt=0).order_by('-post_count')[:10]

    # Active public coupons for the sidebar widget (up to 3)
    active_coupons = _get_active_public_coupons(limit=3)

    context = {
        'page_title': 'Blog',
        'posts': posts,
        'featured_posts': featured_posts,
        'categories': categories,
        'popular_tags': popular_tags,
        'search_query': search_query,
        'active_coupons': active_coupons,
    }
    return render(request, 'blog/blog_home.html', context)


def blog_post_detail(request, slug):
    post = get_object_or_404(
        Post.objects.select_related('category').prefetch_related('tags'),
        slug=slug, status='published'
    )
    post.increment_views()
    comments = post.get_approved_comments()
    related_posts = post.get_related_posts(limit=3)
    if request.method == 'POST' and post.allow_comments:
        name = request.POST.get('name', '').strip()
        email = request.POST.get('email', '').strip()
        website = request.POST.get('website', '').strip()
        content = request.POST.get('content', '').strip()
        parent_id = request.POST.get('parent_id')
        # Resolve the parent safely: a malformed or foreign/non-existent id becomes a top-level comment.
        parent_comment = None
        if parent_id and str(parent_id).isdigit():
            parent_comment = PostComment.objects.filter(id=parent_id, post=post).first()
        if name and email and content:
            x_forwarded_for = request.META.get('HTTP_X_FORWARDED_FOR')
            if x_forwarded_for:
                ip_address = x_forwarded_for.split(',')[0]
            else:
                ip_address = request.META.get('REMOTE_ADDR')
            PostComment.objects.create(
                post=post, name=name, email=email,
                website=website if website else None,
                content=content,
                parent=parent_comment,
                ip_address=ip_address, is_approved=False,
            )
            messages.success(
                request,
                gettext('Thank you for your comment! It will be published after review.')
            )
            return redirect('blog_post_detail', slug=slug)
        else:
            messages.error(request, gettext('Please fill in all required fields.'))
    context = {
        'page_title': post.title,
        'post': post,
        'comments': comments,
        'related_posts': related_posts,
    }
    return render(request, 'blog/blog_post_detail.html', context)


def blog_category(request, slug):
    category = get_object_or_404(PostCategory, slug=slug, is_active=True)
    posts_list = Post.objects.filter(
        status='published', category=category
    ).select_related('category').prefetch_related('tags')
    paginator = Paginator(posts_list, 9)
    posts = paginator.get_page(request.GET.get('page'))
    other_categories = PostCategory.objects.filter(is_active=True).exclude(
        id=category.id
    ).annotate(post_count=Count('posts', filter=Q(posts__status='published')))
    context = {
        'page_title': gettext('Category: %(name)s') % {'name': category.name},
        'category': category,
        'posts': posts,
        'other_categories': other_categories,
    }
    return render(request, 'blog/blog_category.html', context)


def blog_tag(request, slug):
    tag = get_object_or_404(PostTag, slug=slug)
    posts_list = Post.objects.filter(
        status='published', tags=tag
    ).select_related('category').prefetch_related('tags')
    paginator = Paginator(posts_list, 9)
    posts = paginator.get_page(request.GET.get('page'))
    other_tags = PostTag.objects.annotate(
        post_count=Count('posts', filter=Q(posts__status='published'))
    ).filter(post_count__gt=0).exclude(id=tag.id).order_by('-post_count')[:10]
    context = {
        'page_title': gettext('Tag: %(name)s') % {'name': tag.name},
        'tag': tag,
        'posts': posts,
        'other_tags': other_tags,
    }
    return render(request, 'blog/blog_tag.html', context)


def active_coupons(request):
    """Public page listing all valid, public coupons."""
    from payments.models import Coupon
    now = timezone.now()
    coupons = Coupon.objects.filter(
        is_active=True,
        is_public=True,
        valid_from__lte=now,
    ).filter(
        Q(valid_until__isnull=True) | Q(valid_until__gte=now)
    ).exclude(
        max_uses__isnull=False,
        times_used__gte=F('max_uses'),
    ).order_by('valid_until', '-created_at')

    context = {
        'page_title': gettext('Active Coupons'),
        'coupons': coupons,
    }
    return render(request, 'blog/active_coupons.html', context)


