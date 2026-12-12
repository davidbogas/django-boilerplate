from django.urls import path

from . import views

app_name = 'mcp_tokens'

# Under /account/mcp-tokens/ (config/urls.py); the MCP server itself is at /mcp
urlpatterns = [
    path('', views.token_list, name='list'),
    path('new/', views.token_create, name='create'),
    path('<int:pk>/revoke/', views.token_revoke, name='revoke'),
    path('apps/disconnect/', views.app_disconnect, name='disconnect'),  # POST client_id (CIMD ids are URLs)
]
