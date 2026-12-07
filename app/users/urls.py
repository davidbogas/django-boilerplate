from django.urls import path

from . import views

app_name = 'users'

urlpatterns = [
    path('account/', views.account, name='account'),
    path('account/name/', views.name, name='name'),
    path('account/preferences/', views.preferences, name='preferences'),
    path('account/avatar/', views.avatar, name='avatar'),
    path('welcome/', views.welcome, name='welcome'),
]
