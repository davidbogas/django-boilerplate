from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.contrib.staticfiles.urls import staticfiles_urlpatterns
from django.urls import include, path

urlpatterns = [
    path('admin/', admin.site.urls),
    path('accounts/', include('allauth.urls')),
    path('', include('users.urls')),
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

if settings.ON_PRODUCTION:
    urlpatterns += staticfiles_urlpatterns()
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
