# static_pages/tests.py
from django.test import TestCase
from django.urls import reverse
from django.core.management import call_command

from .models import StaticPage


def _make_page(slug, title=None):
    return StaticPage.objects.create(
        slug=slug, title=title or slug.title(), content='<p>Content</p>'
    )


class StaticPageModelTest(TestCase):
    def test_str_returns_title(self):
        page = _make_page('faq', 'Frequently Asked Questions')
        self.assertEqual(str(page), 'Frequently Asked Questions')

    def test_slug_unique(self):
        _make_page('faq')
        with self.assertRaises(Exception):
            _make_page('faq')


class StaticPageViewTest(TestCase):
    PAGES = ['faq', 'privacy', 'terms', 'policy']

    def test_each_page_404_when_absent(self):
        # SP-E01: no seeded page → 404, never a 500.
        for slug in self.PAGES:
            self.assertEqual(self.client.get(reverse(slug)).status_code, 404,
                             msg=f'{slug} should 404 when not seeded')

    def test_each_page_200_when_seeded(self):
        for slug in self.PAGES:
            _make_page(slug)
        for slug in self.PAGES:
            self.assertEqual(self.client.get(reverse(slug)).status_code, 200,
                             msg=f'{slug} should render 200 when seeded')

    def test_empty_content_renders(self):
        # SP-E02: an empty-content page must still render.
        StaticPage.objects.create(slug='faq', title='FAQ', content='')
        self.assertEqual(self.client.get(reverse('faq')).status_code, 200)


class CreateStaticPagesCommandTest(TestCase):
    def test_command_seeds_privacy_and_terms(self):
        call_command('create_static_pages')
        self.assertTrue(StaticPage.objects.filter(slug='privacy').exists())
        self.assertTrue(StaticPage.objects.filter(slug='terms').exists())

    def test_command_is_idempotent(self):
        call_command('create_static_pages')
        call_command('create_static_pages')  # second run must not raise or duplicate
        self.assertEqual(StaticPage.objects.filter(slug='privacy').count(), 1)
