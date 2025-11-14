from django.db import models
from django.contrib.auth.models import User
from django.utils import timezone
from django.utils.text import slugify
from ckeditor.fields import RichTextField
import readtime


class PostCategory(models.Model):
    """Categorías para los posts del blog"""
    name = models.CharField(max_length=100, unique=True, verbose_name="Nombre")
    slug = models.SlugField(max_length=100, unique=True, blank=True)
    description = models.TextField(blank=True, verbose_name="Descripción")
    icon = models.CharField(
        max_length=50, 
        blank=True, 
        verbose_name="Icono",
        help_text="Clase de icono de Bootstrap (ej: bi-book, bi-code-slash)"
    )
    order = models.IntegerField(default=0, verbose_name="Orden")
    is_active = models.BooleanField(default=True, verbose_name="Activa")
    created_at = models.DateTimeField(auto_now_add=True, verbose_name="Fecha de creación")

    class Meta:
        verbose_name = "Categoría"
        verbose_name_plural = "Categorías"
        ordering = ['order', 'name']

    def __str__(self):
        return self.name

    def save(self, *args, **kwargs):
        if not self.slug:
            self.slug = slugify(self.name)
        super().save(*args, **kwargs)

    def get_post_count(self):
        """Retorna el número de posts publicados en esta categoría"""
        return self.posts.filter(status='published').count()


class PostTag(models.Model):
    """Etiquetas para los posts del blog"""
    name = models.CharField(max_length=50, unique=True, verbose_name="Nombre")
    slug = models.SlugField(max_length=50, unique=True, blank=True)
    color = models.CharField(
        max_length=7, 
        default='#3498db',
        verbose_name="Color",
        help_text="Color hexadecimal (ej: #3498db)"
    )
    created_at = models.DateTimeField(auto_now_add=True, verbose_name="Fecha de creación")

    class Meta:
        verbose_name = "Etiqueta"
        verbose_name_plural = "Etiquetas"
        ordering = ['name']

    def __str__(self):
        return self.name

    def save(self, *args, **kwargs):
        if not self.slug:
            self.slug = slugify(self.name)
        super().save(*args, **kwargs)

    def get_post_count(self):
        """Retorna el número de posts publicados con esta etiqueta"""
        return self.posts.filter(status='published').count()


class Post(models.Model):
    """Posts del blog"""
    
    STATUS_CHOICES = [
        ('draft', 'Borrador'),
        ('published', 'Publicado'),
        ('archived', 'Archivado'),
    ]
    
    # Contenido principal
    title = models.CharField(max_length=200, verbose_name="Título")
    slug = models.SlugField(max_length=200, unique=True, blank=True)
    excerpt = models.TextField(
        verbose_name="Extracto",
        help_text="Resumen corto del post (máx. 200 caracteres)"
    )
    content = RichTextField(verbose_name="Contenido")
    
    # Imagen destacada
    featured_image = models.ImageField(
        upload_to='blog/posts/',
        verbose_name="Imagen destacada"
    )
    featured_image_alt = models.CharField(
        max_length=200,
        verbose_name="Texto alternativo de imagen",
        help_text="Descripción de la imagen para SEO y accesibilidad",
        null=True,
        blank=True,
    )
    
    # Relaciones
    author = models.CharField(
        max_length=20,
        verbose_name="Nombre de autor",
        help_text="Nombre o alias del autor del post",
        null=True,
        blank=True,
    )
    category = models.ForeignKey(
        PostCategory,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='posts',
        verbose_name="Categoría"
    )
    tags = models.ManyToManyField(
        PostTag,
        blank=True,
        related_name='posts',
        verbose_name="Etiquetas"
    )
    
    # Estado y configuración
    status = models.CharField(
        max_length=20,
        choices=STATUS_CHOICES,
        default='draft',
        verbose_name="Estado"
    )
    is_featured = models.BooleanField(
        default=False,
        verbose_name="Destacado",
        help_text="Mostrar este post en la página principal"
    )
    allow_comments = models.BooleanField(
        default=True,
        verbose_name="Permitir comentarios"
    )
    
    # SEO
    meta_title = models.CharField(
        max_length=60,
        blank=True,
        verbose_name="Meta título",
        help_text="Título para motores de búsqueda (60 caracteres max)"
    )
    meta_description = models.CharField(
        max_length=160,
        blank=True,
        verbose_name="Meta descripción",
        help_text="Descripción para motores de búsqueda (160 caracteres max)"
    )
    meta_keywords = models.CharField(
        max_length=255,
        blank=True,
        verbose_name="Palabras clave",
        help_text="Palabras clave separadas por comas"
    )
    
    # Estadísticas
    views_count = models.IntegerField(default=0, verbose_name="Vistas")
    reading_time = models.IntegerField(
        default=5,
        verbose_name="Tiempo de lectura (minutos)",
        help_text="Se calcula automáticamente al guardar"
    )
    
    # Fechas
    published_date = models.DateTimeField(
        null=True,
        blank=True,
        verbose_name="Fecha de publicación"
    )
    created_at = models.DateTimeField(auto_now_add=True, verbose_name="Fecha de creación")
    updated_at = models.DateTimeField(auto_now=True, verbose_name="Última actualización")

    class Meta:
        verbose_name = "Post"
        verbose_name_plural = "Posts"
        ordering = ['-published_date', '-created_at']

    def __str__(self):
        return self.title

    def save(self, *args, **kwargs):
        # Generar slug si no existe
        if not self.slug:
            self.slug = slugify(self.title)
            # Asegurar unicidad del slug
            original_slug = self.slug
            counter = 1
            while Post.objects.filter(slug=self.slug).exclude(pk=self.pk).exists():
                self.slug = f"{original_slug}-{counter}"
                counter += 1
        
        # Auto-completar meta tags si están vacíos
        if not self.meta_title:
            self.meta_title = self.title[:60]
        
        if not self.meta_description:
            self.meta_description = self.excerpt[:160]
        
        # Calcular tiempo de lectura
        from django.utils.html import strip_tags
        text = strip_tags(self.content)
        result = readtime.of_text(text)
        self.reading_time = result.minutes or 1
        
        # Establecer fecha de publicación automáticamente
        if self.status == 'published' and not self.published_date:
            self.published_date = timezone.now()
        
        super().save(*args, **kwargs)

    def get_absolute_url(self):
        """URL del post"""
        from django.urls import reverse
        return reverse('blog_post_detail', kwargs={'slug': self.slug})

    def increment_views(self):
        """Incrementar contador de vistas"""
        self.views_count += 1
        self.save(update_fields=['views_count'])

    def get_approved_comments(self):
        """Retorna comentarios aprobados"""
        return self.comments.filter(is_approved=True, parent__isnull=True)

    def get_related_posts(self, limit=3):
        """Retorna posts relacionados por categoría y tags"""
        related = Post.objects.filter(
            status='published'
        ).exclude(
            id=self.id
        )
        
        # Priorizar posts de la misma categoría
        if self.category:
            related = related.filter(category=self.category)
        
        # Si hay pocos, buscar por tags
        if related.count() < limit and self.tags.exists():
            related = Post.objects.filter(
                tags__in=self.tags.all(),
                status='published'
            ).exclude(id=self.id).distinct()
        
        return related[:limit]


class PostComment(models.Model):
    """Comentarios de los posts"""
    post = models.ForeignKey(
        Post,
        on_delete=models.CASCADE,
        related_name='comments',
        verbose_name="Post"
    )
    name = models.CharField(max_length=100, verbose_name="Nombre")
    email = models.EmailField(verbose_name="Email")
    website = models.URLField(
        blank=True,
        null=True,
        verbose_name="Sitio web"
    )
    content = models.TextField(verbose_name="Comentario")
    parent = models.ForeignKey(
        'self',
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name='replies',
        verbose_name="Responder a"
    )
    is_approved = models.BooleanField(
        default=False,
        verbose_name="Aprobado",
        help_text="Los comentarios deben ser aprobados para mostrarse"
    )
    created_at = models.DateTimeField(auto_now_add=True, verbose_name="Fecha")
    ip_address = models.GenericIPAddressField(
        null=True,
        blank=True,
        verbose_name="Dirección IP"
    )

    class Meta:
        verbose_name = "Comentario"
        verbose_name_plural = "Comentarios"
        ordering = ['created_at']

    def __str__(self):
        return f"Comentario de {self.name} en {self.post.title}"

    def get_replies(self):
        """Retorna respuestas aprobadas a este comentario"""
        return self.replies.filter(is_approved=True)


class NewsletterSubscriber(models.Model):
    """Suscriptores del newsletter"""
    email = models.EmailField(unique=True, verbose_name="Email")
    name = models.CharField(
        max_length=100,
        blank=True,
        verbose_name="Nombre"
    )
    is_active = models.BooleanField(
        default=True,
        verbose_name="Activo"
    )
    subscribed_at = models.DateTimeField(
        auto_now_add=True,
        verbose_name="Fecha de suscripción"
    )
    unsubscribed_at = models.DateTimeField(
        null=True,
        blank=True,
        verbose_name="Fecha de cancelación"
    )
    
    # Token para cancelar suscripción
    unsubscribe_token = models.CharField(
        max_length=100,
        unique=True,
        blank=True,
        verbose_name="Token de cancelación"
    )

    class Meta:
        verbose_name = "Suscriptor del Newsletter"
        verbose_name_plural = "Suscriptores del Newsletter"
        ordering = ['-subscribed_at']

    def __str__(self):
        return self.email

    def save(self, *args, **kwargs):
        # Generar token único para cancelar suscripción
        if not self.unsubscribe_token:
            import uuid
            self.unsubscribe_token = str(uuid.uuid4())
        super().save(*args, **kwargs)

    def unsubscribe(self):
        """Cancelar suscripción"""
        self.is_active = False
        self.unsubscribed_at = timezone.now()
        self.save()