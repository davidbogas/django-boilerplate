from django.urls import path

from . import views

app_name = 'api_tokens'

# Under /account/api-tokens/ (config/urls.py); the API itself is at /api/v1/
urlpatterns = [
    path('', views.token_list, name='list'),
    path('new/', views.token_create, name='create'),
    path('<int:pk>/revoke/', views.token_revoke, name='revoke'),
]
