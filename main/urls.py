from django.urls import path
from django.contrib.auth import views as auth_views
from .forms import EmailAuthenticationForm
from . import views

urlpatterns = [
    # Frontend Pages
    path('', views.index, name='index'),
    path('legal/', views.legal, name='legal'),
    path('help/', views.help, name='help'),
    path('mail/', views.mail, name='mail'),
    path('search/', views.search, name='search'),
    path('catalog/', views.catalog, name='catalog'),
    path('items/<int:item_id>/', views.item_detail, name='item_detail'),
    path('items/<int:item_id>/edit/', views.edit_item, name='edit_item'),
    path('items/<int:item_id>/delete/', views.delete_item, name='delete_item'),
    path('items/<int:item_id>/moderate/', views.moderate_item, name='moderate_item'),
    path('posts/create/', views.create_post, name='create_post'),
    path('wishlist/', views.wishlist, name='wishlist'),
    path('wishlist/<int:item_id>/toggle/', views.wishlist_toggle, name='wishlist_toggle'),
    path('account/', views.account, name='account'),
    path('moderation/', views.moderation_panel, name='moderation'),
    path('auth/login/', auth_views.LoginView.as_view(authentication_form=EmailAuthenticationForm, template_name='main/account.html'), name='login'),
    path('auth/logout/', views.logout_view, name='logout'),

    # HTTP REST API Endpoints
    path('api/items/', views.api_items, name='api_items'),
    path('api/items/<int:item_id>/', views.api_item_detail, name='api_item_detail'),
    
    # Authentication
    path('register/', views.register, name='register'),
]
