from django.contrib import admin
from unfold.admin import ModelAdmin

from .models import Notification, PushSubscription


@admin.register(Notification)
class NotificationAdmin(ModelAdmin):
    list_display = ('title', 'recipient', 'kind', 'created_at', 'read_at')
    list_filter = ('kind',)
    search_fields = ('title', 'recipient__email')
    raw_id_fields = ('recipient', 'actor')


@admin.register(PushSubscription)
class PushSubscriptionAdmin(ModelAdmin):
    list_display = ('user', 'user_agent', 'created_at')
    search_fields = ('user__email',)
    raw_id_fields = ('user',)
