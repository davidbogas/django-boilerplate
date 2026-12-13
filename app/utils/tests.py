import json
from datetime import date
from decimal import Decimal
from html import unescape
from unittest import mock

from django import forms
from django.contrib import messages
from django.contrib.messages.storage.fallback import FallbackStorage
from django.contrib.sessions.backends.signed_cookies import SessionStore
from django.http import HttpResponse
from django.shortcuts import render
from django.template.loader import render_to_string
from django.test import RequestFactory, SimpleTestCase, TestCase, override_settings
from django.urls import include, path
from django.utils import translation
from django_htmx.middleware import HtmxDetails

from .decorators import htmx_view
from .htmx import add_toast, add_trigger, htmx_target_id, is_page_swap, navigate, refuse, render_page
from .navigation import nav_items
from .urls import safe_referer, safe_url


def page_with_messages(request):
    messages.success(request, 'Saved')
    messages.error(request, 'It said "no" <b>twice</b>')
    return render(request, 'base.html')


# base.html links the PWA's files (home.urls)
urlpatterns = [path('messages/', page_with_messages), path('', include('home.urls'))]

# A page with the partials render_page() looks for (no app shell, no Cotton)
PAGE_TEMPLATES = [{
    'BACKEND': 'django.template.backends.django.DjangoTemplates',
    'OPTIONS': {'loaders': [('django.template.loaders.locmem.Loader', {
        'page.html': (
            '<html>{% partialdef app_content inline %}<section>'
            '{% partialdef live inline %}<p>{{ value }}</p>{% endpartialdef live %}'
            '</section>{% endpartialdef app_content %}</html>'
        ),
    })]},
}]


def make_request(path='/', htmx=False, target=None, **headers):
    if htmx:
        headers['HX-Request'] = 'true'
    if target:
        headers['HX-Target'] = target
    request = RequestFactory().get(path, headers=headers)
    request.htmx = HtmxDetails(request)
    request.session = SessionStore()
    request._messages = FallbackStorage(request)
    return request


class ToastTests(SimpleTestCase):
    def test_add_toast_sets_an_hx_trigger_event(self):
        response = add_toast(HttpResponse(), 'Saved')
        self.assertEqual(json.loads(response['HX-Trigger']), {'toast': {'level': 'success', 'message': 'Saved'}})

    def test_add_toast_keeps_other_events(self):
        response = add_trigger(HttpResponse(), 'refresh', {'id': 1})
        add_toast(response, 'Nope', level='error')
        self.assertEqual(json.loads(response['HX-Trigger']), {
            'refresh': {'id': 1},
            'toast': {'level': 'error', 'message': 'Nope'},
        })

    def test_add_toast_keeps_plain_event_names(self):
        response = HttpResponse(headers={'HX-Trigger': 'first, second'})
        add_toast(response, 'Hi')
        self.assertEqual(set(json.loads(response['HX-Trigger'])), {'first', 'second', 'toast'})

    def test_unknown_levels_are_rejected(self):
        with self.assertRaises(ValueError):
            add_toast(HttpResponse(), 'Hi', level='danger')


@override_settings(ROOT_URLCONF=__name__)
class DjangoMessagesTests(TestCase):
    def test_messages_become_toasts(self):
        html = self.client.get('/messages/').content.decode()
        start = html.index('data-toasts="') + len('data-toasts="')
        toasts = json.loads(unescape(html[start:html.index('"', start)]))
        self.assertEqual(toasts, [
            {'level': 'success', 'message': 'Saved'},
            {'level': 'error', 'message': 'It said "no" <b>twice</b>'},
        ])
        # The text is escaped in the attribute: no HTML gets in
        self.assertNotIn('<b>twice', html)

    def test_no_toasts_without_messages(self):
        with self.settings(ROOT_URLCONF='config.urls'):
            self.assertNotIn('data-toasts', self.client.get('/').content.decode())


@override_settings(TEMPLATES=PAGE_TEMPLATES)
class RenderPageTests(SimpleTestCase):
    def render(self, request):
        return render_page(request, 'page.html', {'value': 42}).content.decode()

    def test_full_page(self):
        self.assertEqual(self.render(make_request()), '<html><section><p>42</p></section></html>')

    def test_page_navigation_renders_only_the_app_content(self):
        html = self.render(make_request(htmx=True, target='div#app-content'))
        self.assertEqual(html, '<section><p>42</p></section>')

    def test_other_htmx_requests_get_the_full_page(self):
        html = self.render(make_request(htmx=True, target='div#somewhere-else'))
        self.assertTrue(html.startswith('<html>'))

    def test_live_refresh_renders_only_the_live_partial(self):
        self.assertEqual(self.render(make_request('/?live=1', htmx=True, target='div#app-content')), '<p>42</p>')

    def test_target_id(self):
        self.assertEqual(htmx_target_id(make_request(htmx=True, target='div#app-content')), 'app-content')
        self.assertIsNone(htmx_target_id(make_request(htmx=True, target='body')))  # No id
        self.assertIsNone(htmx_target_id(make_request(htmx=True)))
        self.assertIsNone(htmx_target_id(make_request(target='div#app-content')))  # Not htmx

    def test_only_swaps_into_app_content_are_page_swaps(self):
        self.assertTrue(is_page_swap(make_request(htmx=True, target='div#app-content')))
        self.assertFalse(is_page_swap(make_request(htmx=True, target='div#avatar')))
        self.assertFalse(is_page_swap(make_request()))
        self.assertFalse(is_page_swap(RequestFactory().get('/')))  # Without HtmxMiddleware

    def test_status(self):
        response = render_page(make_request(), 'page.html', status=422)
        self.assertEqual(response.status_code, 422)

    def test_htmx_view_varies_with_the_htmx_headers(self):
        view = htmx_view(lambda request: render_page(request, 'page.html'))
        vary = view(make_request())['Vary']
        self.assertIn('HX-Request', vary)
        self.assertIn('HX-Target', vary)


class NavigateTests(SimpleTestCase):
    def test_htmx_requests_slide_to_the_url(self):
        response = navigate(make_request(htmx=True), '/next/', 'Saved', direction='right')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response['HX-Retarget'], '#hx-dummy')
        self.assertEqual(response['HX-Reswap'], 'innerHTML')
        html = response.content.decode()
        self.assertIn('hx-get="/next/"', html)
        self.assertIn('hx-target="#app-content"', html)
        self.assertIn('hx-trigger="load once"', html)
        self.assertIn('transition:true', html)
        self.assertIn('data-direction="right"', html)
        self.assertEqual(json.loads(response['HX-Trigger']), {'toast': {'level': 'success', 'message': 'Saved'}})

    def test_htmx_without_message_has_no_toast(self):
        self.assertNotIn('HX-Trigger', navigate(make_request(htmx=True), '/next/'))

    def test_other_requests_are_redirected_with_a_message(self):
        request = make_request()
        response = navigate(request, '/next/', 'Careful', level='warning')
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response['Location'], '/next/')
        stored = list(messages.get_messages(request))
        self.assertEqual([(m.level_tag, m.message) for m in stored], [('warning', 'Careful')])

    def test_refuse_changes_nothing_and_shows_an_error(self):
        response = refuse('Not allowed')
        self.assertEqual(response.status_code, 204)
        self.assertEqual(json.loads(response['HX-Trigger']), {'toast': {'level': 'error', 'message': 'Not allowed'}})


class SafeRefererTests(SimpleTestCase):
    def test_same_site_referer(self):
        request = make_request()
        request.META['HTTP_REFERER'] = 'http://testserver/somewhere/'
        self.assertEqual(safe_referer(request), 'http://testserver/somewhere/')

    def test_other_sites_and_missing_referers_give_the_default(self):
        request = make_request()
        self.assertEqual(safe_referer(request, '/'), '/')
        request.META['HTTP_REFERER'] = 'https://evil.example/'
        self.assertEqual(safe_referer(request, '/'), '/')


class SafeUrlTests(SimpleTestCase):
    def test_only_urls_of_this_site(self):
        request = make_request()
        self.assertEqual(safe_url(request, '/next/'), '/next/')
        self.assertEqual(safe_url(request, 'http://testserver/next/'), 'http://testserver/next/')
        self.assertEqual(safe_url(request, 'https://evil.example/', '/'), '/')
        self.assertEqual(safe_url(request, '//evil.example/', '/'), '/')
        self.assertEqual(safe_url(request, None, '/'), '/')


class NavigationTests(SimpleTestCase):
    def test_items_know_the_current_page(self):
        items = nav_items('/')
        self.assertEqual(items[0]['url'], '/')
        self.assertTrue(items[0]['active'])
        self.assertFalse(nav_items('/elsewhere/')[0]['active'])

    def test_direction_follows_the_screen_order(self):
        nav = [
            {'url_name': 'home:home', 'icon': '', 'label': 'A'},
            {'url_name': 'home:healthz', 'icon': '', 'label': 'B'},
        ]
        with mock.patch('utils.navigation.NAV_ITEMS', nav):
            first, second = nav_items('/')
            self.assertEqual(second['direction'], 'left')
            first, second = nav_items('/healthz/')
            self.assertEqual(first['direction'], 'right')
            # From a page outside the navigation, pages slide in from the left
            self.assertEqual({item['direction'] for item in nav_items('/other/')}, {'right'})


    def test_pages_under_an_item_mark_it(self):
        account = lambda view_name: [item['active'] for item in nav_items('/somewhere/', view_name=view_name)][-1]
        for view_name in ('users:account', 'users:delete', 'account_email', 'account_change_password',
                          'notifications:settings', 'api_tokens:list', 'mcp_tokens:list'):
            with self.subTest(view_name):
                self.assertTrue(account(view_name))
        self.assertFalse(account('notifications:list'))
        self.assertFalse(account('home:home'))
        # Its own page is marked by its URL, without a view name too
        self.assertTrue(nav_items('/account/')[-1]['active'])

    def test_marked_item_on_a_section_page_is_still_a_link(self):
        request = make_request('/account/email/')
        request.user = mock.Mock(is_staff=False, is_authenticated=True)
        request.resolver_match = mock.Mock(view_name='account_email')
        html = render_to_string('app/sidebar.html', request=request)
        self.assertIn('class="menu-active"', html)
        self.assertIn('hx-get="/account/"', html)
        self.assertEqual(html.count('menu-active'), 1)


NAV_WITH_FLAGS = [
    {'url_name': 'home:home', 'icon': '', 'label': 'Home'},
    {'url_name': 'admin:index', 'icon': '', 'label': 'Admin',
     'wide_only': True, 'bottom': True, 'staff_only': True, 'external': True},
    {'url_name': 'home:healthz', 'icon': '', 'label': 'Health', 'wide_only': True, 'bottom': True},
]


@mock.patch('utils.navigation.NAV_ITEMS', NAV_WITH_FLAGS)
class NavigationFlagsTests(SimpleTestCase):
    def render(self, template, staff=False):
        request = make_request('/')
        request.user = mock.Mock(is_staff=staff, is_authenticated=True)
        return render_to_string(template, request=request)

    def test_staff_only_items_only_for_staff(self):
        labels = lambda user: [item['label'] for item in nav_items('/', user)]
        self.assertEqual(labels(None), ['Home', 'Health'])
        self.assertEqual(labels(mock.Mock(is_staff=False)), ['Home', 'Health'])
        self.assertEqual(labels(mock.Mock(is_staff=True)), ['Home', 'Admin', 'Health'])

    def test_first_bottom_item_pushes_down(self):
        self.assertEqual([item.get('push_down', False) for item in nav_items('/')], [False, True])
        items = nav_items('/', mock.Mock(is_staff=True))
        self.assertEqual([item.get('push_down', False) for item in items], [False, True, False])

    def test_sidebar_external_items_are_plain_links(self):
        html = self.render('app/sidebar.html', staff=True)
        self.assertIn('<a href="/admin/">', html)
        self.assertNotIn('hx-get="/admin/"', html)
        self.assertIn('hx-get="/healthz/"', html)
        self.assertEqual(html.count('mt-auto'), 1)

    def test_footer_hides_wide_only_items(self):
        html = self.render('app/footer.html', staff=True)
        self.assertNotIn('/admin/', html)
        self.assertNotIn('/healthz/', html)
        self.assertIn('Home', html)


class AvatarColorTests(SimpleTestCase):
    def test_stable_per_user(self):
        from templatetags.custom_tags import AVATAR_COLORS, avatar_color

        user = lambda pk, name='': mock.Mock(pk=pk, display_name=name)
        self.assertEqual(avatar_color(user(3)), avatar_color(user(3, 'other')))
        self.assertNotEqual(avatar_color(user(1)), avatar_color(user(2)))
        self.assertIn(avatar_color(user(None, 'Ana')), AVATAR_COLORS)
        self.assertEqual(avatar_color(user(None, 'Ana')), avatar_color(user(None, 'Ana')))
        names = {avatar_color(user(None, name)) for name in ('Ana', 'Bea', 'Carla', 'Dora', 'Eva')}
        self.assertGreater(len(names), 1)

    def test_avatar_without_photo_uses_the_colour(self):
        from templatetags.custom_tags import avatar_color

        user = mock.Mock(pk=5, display_name='Ana', avatar=None)
        html = render_to_string('cotton/avatar.html', {'user': user})
        self.assertIn(avatar_color(user), html)
        self.assertNotIn('bg-neutral', html)


class HeaderTests(SimpleTestCase):
    def render(self, path, **context):
        return render_to_string('app/header.html', context, request=make_request(path))

    def test_site_name_links_home_from_other_pages(self):
        html = self.render('/other/')
        self.assertIn('hx-get="/"', html)
        self.assertIn('hx-target="#app-content"', html)
        self.assertIn('hx-push-url="true"', html)
        self.assertIn('hx-swap="innerHTML transition:true scroll:top"', html)
        self.assertIn('data-direction="right"', html)
        self.assertNotIn('hx-get', self.render('/'))

    def test_back_arrow_and_title(self):
        html = self.render('/detail/', back_url='/list/', title='Detail')
        self.assertIn('href="/list/"', html)
        self.assertIn('Detail', html)
        # <c-link> passes on attributes it does not declare
        self.assertIn('aria-label="Back"', html)


class LinkComponentTests(SimpleTestCase):
    """templates/cotton/link.html"""

    def render(self, path):
        from django.template import RequestContext, Template
        from django_cotton.compiler_regex import CottonCompiler

        template = Template(CottonCompiler().process('<c-link url="/account/" class="flex" aria-label="Account">Me</c-link>'))
        return template.render(RequestContext(make_request(path)))

    def test_link_to_another_page(self):
        html = self.render('/')
        self.assertIn('href="/account/"', html)
        self.assertIn('hx-get="/account/"', html)

    def test_link_to_the_page_shown_leads_nowhere(self):
        html = self.render('/account/')
        self.assertIn('aria-current="page"', html)
        self.assertIn('aria-label="Account"', html)
        self.assertNotIn('href', html)
        self.assertNotIn('hx-get', html)


class InputComponentTests(SimpleTestCase):
    """templates/cotton/input.html"""

    class Form(forms.Form):
        amount = forms.DecimalField(max_digits=8, decimal_places=2, min_value=0)
        day = forms.DateField()
        notes = forms.CharField(widget=forms.Textarea, required=False, help_text='Anything else')
        name = forms.CharField(max_length=20, widget=forms.TextInput(attrs={'placeholder': 'e.g. Alex'}))

    def render(self, field, **attrs):
        from django_cotton.templatetags import Attrs

        context = {'field': field, 'attrs': Attrs(attrs), **{k: v for k, v in attrs.items() if k == 'type'}}
        return render_to_string('cotton/input.html', context)

    def test_number_values_keep_the_dot_in_any_language(self):
        form = self.Form(initial={'amount': Decimal('12.50')})
        with override_settings(LANGUAGES=[('en', 'English'), ('es', 'Español')]), translation.override('es'):
            html = self.render(form['amount'])
        self.assertIn('type="number"', html)
        self.assertIn('value="12.50"', html)
        self.assertIn('step="0.01"', html)

    def test_dates(self):
        form = self.Form(initial={'day': date(2026, 12, 7)})
        with override_settings(LANGUAGES=[('en', 'English'), ('es', 'Español')]), translation.override('es'):
            # Date inputs need ISO dates; text inputs get the language's input format
            self.assertIn('value="2026-12-07"', self.render(form['day'], type='date'))
            self.assertIn('value="07/12/2026"', self.render(form['day']))

    def test_field_and_given_attributes(self):
        form = self.Form()
        html = self.render(form['name'], autocomplete='nickname', placeholder='Your name')
        self.assertIn('maxlength="20"', html)
        self.assertIn('required', html)
        self.assertIn('autocomplete="nickname"', html)
        # The given placeholder replaces the widget's
        self.assertIn('placeholder="Your name"', html)
        self.assertNotIn('e.g. Alex', html)
        textarea = self.render(form['notes'], rows='3')
        self.assertIn('<textarea', textarea)
        self.assertIn('rows="3"', textarea)
        self.assertNotIn('rows="10"', textarea)
        self.assertIn('id="id_notes_helptext"', textarea)

    def test_errors(self):
        form = self.Form({'amount': '', 'day': '', 'name': ''})
        form.is_valid()
        html = self.render(form['amount'])
        self.assertIn('is-invalid', html)
        self.assertIn('aria-invalid="true"', html)
        self.assertIn('aria-describedby="id_amount_error"', html)
        self.assertIn('id="id_amount_error"', html)
