from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.urls import include, path

from api.api import api

urlpatterns = [
    path('admin/', admin.site.urls),
    path('accounts/', include('allauth.urls')),
    path('api/v1/', api.urls),
    path('account/api-tokens/', include('api.urls')),
    path('', include('users.urls')),
    path('notifications/', include('notifications.urls')),
    path('impersonate/', include('impersonate.urls')),
    path('', include('home.urls')),
]

if settings.DEBUG:
    from users import email_preview

    urlpatterns += [
        path('__reload__/', include('django_browser_reload.urls')),
        # The account emails as they are sent, with sample data (staff only)
        path('__emails__/', email_preview.index, name='email_preview_index'),
        path('__emails__/<str:name>/', email_preview.preview, name='email_preview'),
    ]
    if settings.SILK:
        urlpatterns += [path('__silk__/', include('silk.urls', namespace='silk'))]
    # Uploaded files (nginx serves them in production)
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)

