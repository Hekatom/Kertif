from django.contrib import admin
from django.utils.html import format_html
from django.db.models import Count
from .models import PostCategory, PostTag, Post, PostComment, NewsletterSubscriber


@admin.register(PostCategory)
class PostCategoryAdmin(admin.ModelAdmin):
    list_display = ('name', 'slug', 'order', 'is_active', 'post_count', 'created_at')
    list_filter = ('is_active', 'created_at')
    search_fields = ('name', 'description')
    prepopulated_fields = {'slug': ('name',)}
    ordering = ('order', 'name')
    
    fieldsets = (
        ('Información Básica', {
            'fields': ('name', 'slug', 'description')
        }),
        ('Personalización', {
            'fields': ('icon', 'order')
        }),
        ('Estado', {
            'fields': ('is_active',)
        }),
    )
    
    def post_count(self, obj):
        count = obj.get_post_count()
        return format_html(
            '<span style="color: #28a745; font-weight: bold;">{}</span>',
            count
        )
    post_count.short_description = 'Posts publicados'


@admin.register(PostTag)
class PostTagAdmin(admin.ModelAdmin):
    list_display = ('name', 'slug', 'color_preview', 'post_count', 'created_at')
    search_fields = ('name',)
    prepopulated_fields = {'slug': ('name',)}
    ordering = ('name',)
    
    def color_preview(self, obj):
        return format_html(
            '<span style="background-color: {}; padding: 5px 15px; border-radius: 3px; color: white;">{}</span>',
            obj.color,
            obj.color
        )
    color_preview.short_description = 'Color'
    
    def post_count(self, obj):
        count = obj.get_post_count()
        return format_html(
            '<span style="color: #28a745; font-weight: bold;">{}</span>',
            count
        )
    post_count.short_description = 'Posts publicados'


class PostCommentInline(admin.TabularInline):
    model = PostComment
    extra = 0
    fields = ('name', 'email', 'content', 'is_approved', 'created_at')
    readonly_fields = ('created_at',)
    can_delete = True


@admin.register(Post)
class PostAdmin(admin.ModelAdmin):
    list_display = (
        'title',
        'author',
        'category',
        'status_badge',
        'is_featured',
        'views_count',
        'comment_count',
        'published_date',
        'created_at'
    )
    list_filter = (
        'status',
        'is_featured',
        'category',
        'tags',
        'created_at',
        'published_date'
    )
    search_fields = ('title', 'content', 'excerpt', 'author__username')
    prepopulated_fields = {'slug': ('title',)}
    filter_horizontal = ('tags',)
    readonly_fields = ('views_count', 'reading_time', 'created_at', 'updated_at')
    date_hierarchy = 'published_date'
    inlines = [PostCommentInline]
    
    fieldsets = (
        ('Contenido Principal', {
            'fields': ('title', 'slug', 'excerpt', 'content', 'author')
        }),
        ('Imagen Destacada', {
            'fields': ('featured_image', 'featured_image_alt')
        }),
        ('Categorización', {
            'fields': ('category', 'tags')
        }),
        ('Configuración', {
            'fields': ('status', 'is_featured', 'allow_comments', 'published_date')
        }),
        ('SEO', {
            'fields': ('meta_title', 'meta_description', 'meta_keywords'),
            'classes': ('collapse',)
        }),
        ('Estadísticas', {
            'fields': ('views_count', 'reading_time', 'created_at', 'updated_at'),
            'classes': ('collapse',)
        }),
    )
    
    actions = ['make_published', 'make_draft', 'make_archived', 'make_featured', 'remove_featured']
    
    def status_badge(self, obj):
        colors = {
            'draft': '#ffc107',
            'published': '#28a745',
            'archived': '#6c757d'
        }
        return format_html(
            '<span style="background-color: {}; color: white; padding: 3px 10px; border-radius: 3px; font-weight: bold;">{}</span>',
            colors.get(obj.status, '#6c757d'),
            obj.get_status_display()
        )
    status_badge.short_description = 'Estado'
    
    def comment_count(self, obj):
        count = obj.comments.filter(is_approved=True).count()
        total = obj.comments.count()
        return format_html(
            '<span style="color: #007bff;">{}</span> / <span style="color: #6c757d;">{}</span>',
            count,
            total
        )
    comment_count.short_description = 'Comentarios (Aprobados/Total)'
    
    def make_published(self, request, queryset):
        queryset.update(status='published')
        self.message_user(request, f'{queryset.count()} post(s) publicado(s).')
    make_published.short_description = '✅ Publicar posts seleccionados'
    
    def make_draft(self, request, queryset):
        queryset.update(status='draft')
        self.message_user(request, f'{queryset.count()} post(s) marcado(s) como borrador.')
    make_draft.short_description = '📝 Marcar como borrador'
    
    def make_archived(self, request, queryset):
        queryset.update(status='archived')
        self.message_user(request, f'{queryset.count()} post(s) archivado(s).')
    make_archived.short_description = '📦 Archivar posts'
    
    def make_featured(self, request, queryset):
        queryset.update(is_featured=True)
        self.message_user(request, f'{queryset.count()} post(s) destacado(s).')
    make_featured.short_description = '⭐ Destacar posts'
    
    def remove_featured(self, request, queryset):
        queryset.update(is_featured=False)
        self.message_user(request, f'{queryset.count()} post(s) removido(s) de destacados.')
    remove_featured.short_description = '⚪ Quitar de destacados'
    
    def save_model(self, request, obj, form, change):
        if not change:  # Si es un post nuevo
            obj.author = request.user
        super().save_model(request, obj, form, change)


@admin.register(PostComment)
class PostCommentAdmin(admin.ModelAdmin):
    list_display = (
        'post',
        'name',
        'email',
        'is_approved_badge',
        'is_reply',
        'created_at'
    )
    list_filter = ('is_approved', 'created_at', 'post')
    search_fields = ('name', 'email', 'content', 'post__title')
    readonly_fields = ('post', 'parent', 'ip_address', 'created_at')
    
    fieldsets = (
        ('Información del Comentario', {
            'fields': ('post', 'parent', 'name', 'email', 'website')
        }),
        ('Contenido', {
            'fields': ('content',)
        }),
        ('Moderación', {
            'fields': ('is_approved',)
        }),
        ('Información Técnica', {
            'fields': ('ip_address', 'created_at'),
            'classes': ('collapse',)
        }),
    )
    
    actions = ['approve_comments', 'unapprove_comments', 'delete_spam']
    
    def is_approved_badge(self, obj):
        if obj.is_approved:
            return format_html(
                '<span style="background-color: #28a745; color: white; padding: 3px 10px; border-radius: 3px;">✓ Aprobado</span>'
            )
        return format_html(
            '<span style="background-color: #dc3545; color: white; padding: 3px 10px; border-radius: 3px;">⏳ Pendiente</span>'
        )
    is_approved_badge.short_description = 'Estado'
    
    def is_reply(self, obj):
        if obj.parent:
            return format_html('<span style="color: #007bff;">↳ Respuesta</span>')
        return format_html('<span style="color: #6c757d;">💬 Comentario</span>')
    is_reply.short_description = 'Tipo'
    
    def approve_comments(self, request, queryset):
        queryset.update(is_approved=True)
        self.message_user(request, f'{queryset.count()} comentario(s) aprobado(s).')
    approve_comments.short_description = '✅ Aprobar comentarios'
    
    def unapprove_comments(self, request, queryset):
        queryset.update(is_approved=False)
        self.message_user(request, f'{queryset.count()} comentario(s) marcado(s) como pendiente.')
    unapprove_comments.short_description = '⏸️ Marcar como pendiente'
    
    def delete_spam(self, request, queryset):
        count = queryset.count()
        queryset.delete()
        self.message_user(request, f'{count} comentario(s) eliminado(s) como spam.')
    delete_spam.short_description = '🗑️ Eliminar como spam'


@admin.register(NewsletterSubscriber)
class NewsletterSubscriberAdmin(admin.ModelAdmin):
    list_display = (
        'email',
        'name',
        'is_active_badge',
        'subscribed_at',
        'unsubscribed_at'
    )
    list_filter = ('is_active', 'subscribed_at')
    search_fields = ('email', 'name')
    readonly_fields = ('unsubscribe_token', 'subscribed_at', 'unsubscribed_at')
    
    fieldsets = (
        ('Información del Suscriptor', {
            'fields': ('email', 'name')
        }),
        ('Estado', {
            'fields': ('is_active', 'subscribed_at', 'unsubscribed_at')
        }),
        ('Información Técnica', {
            'fields': ('unsubscribe_token',),
            'classes': ('collapse',)
        }),
    )
    
    actions = ['activate_subscribers', 'deactivate_subscribers']
    
    def is_active_badge(self, obj):
        if obj.is_active:
            return format_html(
                '<span style="background-color: #28a745; color: white; padding: 3px 10px; border-radius: 3px;">✓ Activo</span>'
            )
        return format_html(
            '<span style="background-color: #6c757d; color: white; padding: 3px 10px; border-radius: 3px;">✗ Inactivo</span>'
        )
    is_active_badge.short_description = 'Estado'
    
    def activate_subscribers(self, request, queryset):
        queryset.update(is_active=True, unsubscribed_at=None)
        self.message_user(request, f'{queryset.count()} suscriptor(es) activado(s).')
    activate_subscribers.short_description = '✅ Activar suscriptores'
    
    def deactivate_subscribers(self, request, queryset):
        from django.utils import timezone
        queryset.update(is_active=False, unsubscribed_at=timezone.now())
        self.message_user(request, f'{queryset.count()} suscriptor(es) desactivado(s).')
    deactivate_subscribers.short_description = '🚫 Desactivar suscriptores'