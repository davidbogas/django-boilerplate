from django.urls import path

from . import views

app_name = 'home'

urlpatterns = [
    path('', views.home, name='home'),
    path('healthz/', views.healthz, name='healthz'),
    # Installable app (PWA): at the root, so the service worker controls every page
    path('manifest.json', views.manifest, name='manifest'),
    path('serviceworker.js', views.service_worker, name='service_worker'),
    path('offline/', views.offline, name='offline'),
]
