from django.contrib import admin
from solo.admin import SingletonModelAdmin
from unfold.admin import ModelAdmin

from .models import SiteConfiguration


@admin.register(SiteConfiguration)
class SiteConfigurationAdmin(SingletonModelAdmin, ModelAdmin):
    fieldsets = (
        (None, {'fields': ('maintenance_mode', 'maintenance_message')}),
        (None, {'fields': ('signups_open', 'send_emails')}),
        (None, {'fields': ('api_enabled', 'mcp_enabled')}),
    )
