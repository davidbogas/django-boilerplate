from django.contrib import admin
from django.contrib.auth.admin import UserAdmin
from django.contrib.auth.admin import GroupAdmin as BaseGroupAdmin
from django.contrib.auth.models import Group
from django.urls import reverse
from django.utils.html import format_html
from impersonate.admin import ImpersonationLogAdmin as BaseImpersonationLogAdmin
from impersonate.models import ImpersonationLog
from unfold.forms import AdminPasswordChangeForm, UserCreationForm, UserChangeForm
from unfold.admin import ModelAdmin
from django.utils.translation import gettext_lazy as _
from .models import User


admin.site.unregister(Group)

@admin.register(User)
class CustomUserAdmin(UserAdmin, ModelAdmin):
    add_form = UserCreationForm
    form = UserChangeForm
    change_password_form = AdminPasswordChangeForm

    list_display = ('email', 'name', 'is_staff', 'view_as')
    list_filter = ('is_staff', 'is_superuser', 'is_active', 'groups')
    search_fields = ('email', 'name')
    ordering = ('date_joined',)

    fieldsets = (
        (None, {'fields': ('email', 'username', 'password')}),
        (_('Personal info'), {'fields': ('name', 'avatar', 'first_name', 'last_name')}),
        (_('Permissions'), {'fields': ('is_staff', 'is_active', 'groups', 'user_permissions')}),
        (_('Important dates'), {'fields': ('date_joined', 'last_login')}),
    )
    def get_list_display(self, request):
        # Only superusers may view the site as someone else (IMPERSONATE['REQUIRE_SUPERUSER'])
        list_display = super().get_list_display(request)
        if not request.user.is_superuser:
            list_display = tuple(name for name in list_display if name != 'view_as')
        return list_display

    @admin.display(description=_('View as'))
    def view_as(self, obj):
        if obj.is_superuser or not obj.is_active:
            return ''
        return format_html('<a href="{}" class="underline">{}</a>', reverse('impersonate-start', args=[obj.pk]), _('View the site'))

    add_fieldsets = (
        (None, {
            'classes': ('wide',),
            'fields': ('email', 'password1', 'password2'),
        }),
    )


class Group(Group):
    class Meta:
        verbose_name = _('Group')
        verbose_name_plural = _('Groups')
        proxy = True


@admin.register(Group)
class GroupAdmin(BaseGroupAdmin, ModelAdmin):
    pass

admin.site.unregister(ImpersonationLog)


@admin.register(ImpersonationLog)
class ImpersonationLogAdmin(BaseImpersonationLogAdmin, ModelAdmin):
    pass
