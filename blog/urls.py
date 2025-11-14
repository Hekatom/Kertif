from django.urls import path
from . import views

urlpatterns = [
    # Blog principal
    path('', views.blog_home, name='blog_home'),
    
    # Detalle de post
    path('post/<slug:slug>/', views.blog_post_detail, name='blog_post_detail'),
    
    # Filtros
    path('category/<slug:slug>/', views.blog_category, name='blog_category'),
    path('tag/<slug:slug>/', views.blog_tag, name='blog_tag'),
    
    # Newsletter
    path('newsletter/subscribe/', views.newsletter_subscribe, name='newsletter_subscribe'),
    path('newsletter/unsubscribe/<str:token>/', views.newsletter_unsubscribe, name='newsletter_unsubscribe'),
]