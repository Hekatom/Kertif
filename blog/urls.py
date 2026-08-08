# blog/urls.py
from django.urls import path
from . import views

urlpatterns = [
    path('', views.blog_home, name='blog_home'),
    path('post/<slug:slug>/', views.blog_post_detail, name='blog_post_detail'),
    path('category/<slug:slug>/', views.blog_category, name='blog_category'),
    path('tag/<slug:slug>/', views.blog_tag, name='blog_tag'),
    path('coupons/', views.active_coupons, name='blog_active_coupons'),
]
