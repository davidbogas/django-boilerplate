import json
from html import unescape

from django.contrib import messages
from django.http import HttpResponse
from django.shortcuts import render
from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import path

from .htmx import add_toast, add_trigger


def page_with_messages(request):
    messages.success(request, 'Saved')
    messages.error(request, 'It said "no" <b>twice</b>')
    return render(request, 'base.html')


urlpatterns = [path('messages/', page_with_messages)]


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
