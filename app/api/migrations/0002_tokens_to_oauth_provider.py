"""
API tokens become the site's one kind of token (utils.tokens): Token rows of the OAuth
provider, owned by the API's internal client and for /api/ only. The hashes are the
same (sha256 of the key), so every key made before keeps working.
"""
from urllib.parse import urljoin

from django.conf import settings
from django.db import migrations


def copy_tokens(apps, schema_editor):
    ApiToken = apps.get_model('api', 'ApiToken')
    Client = apps.get_model('allauth_idp_oidc', 'Client')
    Token = apps.get_model('allauth_idp_oidc', 'Token')
    if not ApiToken.objects.exists():
        return
    # The same client utils.tokens.personal_client() makes
    client, _created = Client.objects.get_or_create(
        id='personal-api',
        defaults={
            'name': f'{settings.SITE_NAME} · api (personal tokens)', 'type': 'public',
            'grant_types': '', 'response_types': '', 'redirect_uris': '', 'scopes': '',
            'data': {'personal': 'api'},
        },
    )
    resource = urljoin(settings.SITE_URL, '/api/')
    for old in ApiToken.objects.all():
        data = {'name': old.name, 'prefix': old.key_prefix, 'resources': [resource]}
        if old.last_used_at:
            data['last_used_at'] = old.last_used_at.isoformat()
        Token.objects.create(
            type='at', hash=old.key_hash, client=client, user_id=old.user_id, data=data,
            created_at=old.created_at, expires_at=old.expires_at, scopes='\n'.join(sorted(old.scopes)),
        )


class Migration(migrations.Migration):

    dependencies = [
        ('api', '0001_initial'),
        ('allauth_idp_oidc', '0003_client_allow_uri_wildcards'),
    ]

    operations = [
        migrations.RunPython(copy_tokens, migrations.RunPython.noop),
        migrations.DeleteModel(name='ApiToken'),
    ]
