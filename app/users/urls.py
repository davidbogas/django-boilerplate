from django.urls import path

from . import views

app_name = 'users'

urlpatterns = [
    path('account/', views.account, name='account'),
    path('account/avatar/', views.avatar, name='avatar'),
]
