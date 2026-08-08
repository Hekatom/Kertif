# notifications/tests.py
import uuid
from django.test import TestCase, Client
from django.urls import reverse
from django.contrib.auth.models import User

from .models import Notification


def _uid():
    return uuid.uuid4().hex[:8]


def _make_user():
    uid = _uid()
    return User.objects.create_user(username=f'nt_{uid}', email=f'nt_{uid}@tests.com', password='pass123')


def _activate_issuer(user, active=True):
    issuer = user.issuer_profile
    issuer.is_completed = True
    issuer.is_active = active
    issuer.save()
    return issuer


def _complete_recipient(user):
    r = user.recipient_profile
    r.is_completed = True
    r.save()
    return r


def _make_notification(user, **kwargs):
    defaults = dict(
        notification_type='cert_accepted',
        title='Test',
        message='Body',
    )
    defaults.update(kwargs)
    return Notification.objects.create(user=user, **defaults)


class NotificationModelTest(TestCase):
    def setUp(self):
        self.user = _make_user()

    def test_defaults_unread(self):
        n = _make_notification(self.user)
        self.assertFalse(n.is_read)
        self.assertIsNone(n.read_at)

    def test_mark_as_read_sets_timestamp(self):
        n = _make_notification(self.user)
        n.mark_as_read()
        n.refresh_from_db()
        self.assertTrue(n.is_read)
        self.assertIsNotNone(n.read_at)

    def test_mark_as_read_idempotent(self):
        n = _make_notification(self.user)
        n.mark_as_read()
        first_ts = n.read_at
        n.mark_as_read()  # second call must not change the timestamp
        n.refresh_from_db()
        self.assertEqual(n.read_at, first_ts)

    def test_ordering_newest_first(self):
        n1 = _make_notification(self.user, title='Old')
        n2 = _make_notification(self.user, title='New')
        self.assertEqual(Notification.objects.first().pk, n2.pk)


class NotificationListViewTest(TestCase):
    def setUp(self):
        self.client = Client()
        self.user = _make_user()
        _activate_issuer(self.user, active=True)
        _complete_recipient(self.user)
        self.client.force_login(self.user)

    def test_issuer_list_loads(self):
        _make_notification(self.user)
        response = self.client.get(reverse('issuer_notifications'))
        self.assertEqual(response.status_code, 200)

    def test_recipient_list_loads(self):
        response = self.client.get(reverse('recipient_notifications'))
        self.assertEqual(response.status_code, 200)

    def test_empty_list_does_not_crash(self):
        # NOTIF-E01: a user with no notifications still renders fine.
        response = self.client.get(reverse('recipient_notifications'))
        self.assertEqual(response.status_code, 200)

    def test_opening_list_marks_all_read(self):
        # Auto-mark-as-read side effect when the list page is opened.
        _make_notification(self.user)
        _make_notification(self.user)
        self.client.get(reverse('recipient_notifications'))
        self.assertEqual(Notification.objects.filter(user=self.user, is_read=False).count(), 0)

    def test_inactive_issuer_blocked_from_issuer_list(self):
        # NOTIF-E06: @issuer_active_required must redirect an inactive issuer.
        inactive = _make_user()
        _activate_issuer(inactive, active=False)
        _complete_recipient(inactive)
        self.client.force_login(inactive)
        response = self.client.get(reverse('issuer_notifications'))
        self.assertEqual(response.status_code, 302)


class NotificationMarkReadViewTest(TestCase):
    def setUp(self):
        self.client = Client()
        self.user = _make_user()
        _activate_issuer(self.user, active=True)
        _complete_recipient(self.user)
        self.client.force_login(self.user)

    def test_mark_single_read(self):
        n = _make_notification(self.user)
        resp = self.client.post(reverse('notification_mark_read', kwargs={'notification_id': n.id}))
        self.assertEqual(resp.status_code, 200)
        n.refresh_from_db()
        self.assertTrue(n.is_read)

    def test_mark_read_requires_post(self):
        n = _make_notification(self.user)
        resp = self.client.get(reverse('notification_mark_read', kwargs={'notification_id': n.id}))
        self.assertEqual(resp.status_code, 405)

    def test_cannot_mark_other_users_notification(self):
        # NOTIF-E03: another user's notification is scoped out → 404, not readable.
        other = _make_user()
        n = _make_notification(other)
        resp = self.client.post(reverse('notification_mark_read', kwargs={'notification_id': n.id}))
        self.assertEqual(resp.status_code, 404)
        n.refresh_from_db()
        self.assertFalse(n.is_read)  # untouched

    def test_mark_nonexistent_returns_404(self):
        resp = self.client.post(reverse('notification_mark_read', kwargs={'notification_id': 999999}))
        self.assertEqual(resp.status_code, 404)

    def test_mark_all_read(self):
        _make_notification(self.user)
        _make_notification(self.user)
        resp = self.client.post(reverse('notification_mark_all_read'))
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(Notification.objects.filter(user=self.user, is_read=False).count(), 0)

    def test_mark_all_read_only_affects_own(self):
        other = _make_user()
        other_n = _make_notification(other)
        _make_notification(self.user)
        self.client.post(reverse('notification_mark_all_read'))
        other_n.refresh_from_db()
        self.assertFalse(other_n.is_read)  # other user's notifications untouched
