from django.contrib import admin
from unfold.admin import ModelAdmin

from .models import ApiToken


@admin.register(ApiToken)
class ApiTokenAdmin(ModelAdmin):
    """Made by each user on their account page; here they can be seen and revoked (deleted)."""

    list_display = ('name', 'user', 'key_prefix', 'created_at', 'expires_at', 'last_used_at')
    list_filter = ('created_at', 'last_used_at')
    search_fields = ('name', 'user__email', 'key_prefix')
    readonly_fields = ('user', 'name', 'key_prefix', 'scopes', 'created_at', 'expires_at', 'last_used_at')
    exclude = ('key_hash',)

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False
