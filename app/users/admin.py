from allauth.idp.oidc.admin import ClientAdmin as BaseOAuthClientAdmin
from allauth.idp.oidc.models import Client as OAuthClient, Token as OAuthToken
from django.contrib import admin, messages
from django.contrib.auth.admin import UserAdmin
from django.contrib.auth.admin import GroupAdmin as BaseGroupAdmin
from django.contrib.auth.models import Group
from django.core.exceptions import PermissionDenied, ValidationError
from django.shortcuts import redirect
from django.urls import reverse
from django.utils.html import format_html
from impersonate.admin import ImpersonationLogAdmin as BaseImpersonationLogAdmin
from impersonate.models import ImpersonationLog
from unfold.forms import AdminPasswordChangeForm, UserCreationForm, UserChangeForm
from unfold.admin import ModelAdmin
from django.utils.translation import gettext_lazy as _
from . import services
from .models import User


class DeleteRefused(Exception):
    """services.delete_user() said no: shown as a message, the transaction rolled back."""


admin.site.unregister(Group)

@admin.register(User)
class CustomUserAdmin(UserAdmin, ModelAdmin):
    add_form = UserCreationForm
    form = UserChangeForm
    change_password_form = AdminPasswordChangeForm

    list_display = ('email', 'name', 'is_staff', 'view_as')
    list_filter = ('is_staff', 'is_superuser', 'is_active', ('deleted_at', admin.EmptyFieldListFilter), 'groups')
    readonly_fields = ('deleted_at',)
    search_fields = ('email', 'name')
    ordering = ('date_joined',)

    fieldsets = (
        (None, {'fields': ('email', 'username', 'password')}),
        (_('Personal info'), {'fields': ('name', 'avatar', 'first_name', 'last_name')}),
        (_('Permissions'), {'fields': ('is_staff', 'is_active', 'groups', 'user_permissions')}),
        (_('Important dates'), {'fields': ('date_joined', 'last_login', 'deleted_at')}),
    )

    # Deleting anonymizes the account (services.delete_account), one at a time
    def get_actions(self, request):
        actions = super().get_actions(request)
        actions.pop('delete_selected', None)
        return actions

    def get_deleted_objects(self, objs, request):
        # Only the account is listed: what is only theirs goes, the rest stays anonymized
        return [str(obj) for obj in objs], {User._meta.verbose_name_plural: len(objs)}, set(), []

    def delete_model(self, request, obj):
        try:
            services.delete_user(request.user, obj)
        except ValidationError as error:
            raise DeleteRefused(' '.join(error.messages)) from error
        except PermissionDenied as error:
            raise DeleteRefused(str(error)) from error

    def delete_view(self, request, object_id, extra_context=None):
        try:
            return super().delete_view(request, object_id, extra_context)  # In a transaction
        except DeleteRefused as error:
            self.message_user(request, str(error), messages.ERROR)
            return redirect('admin:users_user_change', object_id)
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


# The OAuth provider's programs and tokens ("Tokens and OAuth" in CLAUDE.md), restyled:
# every surface's tokens, personal ones included, are Token rows
admin.site.unregister(OAuthClient)
admin.site.unregister(OAuthToken)


@admin.register(OAuthClient)
class OAuthClientAdmin(BaseOAuthClientAdmin, ModelAdmin):
    pass


@admin.register(OAuthToken)
class OAuthTokenAdmin(ModelAdmin):
    """Made by users (personal tokens) or programs (OAuth); here they can be seen and revoked (deleted)."""

    list_display = ('token_name', 'client', 'type', 'user', 'created_at', 'expires_at')
    list_filter = ('type', 'client')
    search_fields = ('user__email', 'client__name')
    readonly_fields = ('client', 'type', 'user', 'scopes', 'created_at', 'expires_at', 'data')
    exclude = ('hash',)

    @admin.display(description=_('Name'))
    def token_name(self, obj):
        return (obj.data or {}).get('name', '')

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False
