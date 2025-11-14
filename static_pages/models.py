from django.db import models
from ckeditor.fields import RichTextField

class StaticPage(models.Model):
    slug = models.SlugField(unique=True)
    title = models.CharField(max_length=200)
    content = RichTextField()

    class Meta:
        verbose_name = "Página estática"
        verbose_name_plural = "Páginas estáticas"

    def __str__(self):
        return self.title
