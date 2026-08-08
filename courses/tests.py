# courses/tests.py
import uuid
from django.test import TestCase, Client
from django.urls import reverse
from django.contrib.auth.models import User
from django.utils import timezone

from .models import DurationUnit, Course, CourseLanguageRel, CourseType
from base.models import Language


def _uid():
    return uuid.uuid4().hex[:8]


def _make_user():
    uid = _uid()
    return User.objects.create_user(username=f'co_{uid}', email=f'co_{uid}@tests.com', password='pass')


def _activate_issuer(user):
    issuer = user.issuer_profile
    issuer.is_completed = True
    issuer.is_active = True
    issuer.save()
    return issuer


def _complete_recipient(user):
    r = user.recipient_profile
    r.is_completed = True
    r.save()
    return r


def _get_unit():
    obj, _ = DurationUnit.objects.get_or_create(
        unit='hours',
        defaults={'unit_abbreviation': 'hr', 'unit_plural_abbreviation': 'hrs', 'seconds_in_unit': 3600}
    )
    return obj


def _make_course(user, issuer, name=None):
    return Course.objects.create(
        user=user, issuer_profile=issuer,
        name=name or f'Course {_uid()}',
        duration=10, duration_units=_get_unit()
    )


class DurationUnitModelTest(TestCase):
    def test_str_includes_unit_name(self):
        u = _get_unit()
        self.assertIn('hours', str(u))


class CourseModelTest(TestCase):
    def setUp(self):
        self.user = _make_user()
        self.issuer = _activate_issuer(self.user)

    def test_str_returns_name(self):
        c = _make_course(self.user, self.issuer, 'Python Fundamentals')
        self.assertEqual(str(c), 'Python Fundamentals')

    def test_ordering_newest_first(self):
        c1 = _make_course(self.user, self.issuer, 'Course A')
        c2 = _make_course(self.user, self.issuer, 'Course B')
        self.assertEqual(Course.objects.first().pk, c2.pk)

    def test_soft_delete_sets_flags(self):
        c = _make_course(self.user, self.issuer)
        c.deleted = True
        c.deletion_date = timezone.now()
        c.save()
        c.refresh_from_db()
        self.assertTrue(c.deleted)
        self.assertIsNotNone(c.deletion_date)

    def test_soft_deleted_excluded_from_active_filter(self):
        c = _make_course(self.user, self.issuer)
        c.deleted = True
        c.deletion_date = timezone.now()
        c.save()
        self.assertNotIn(c, Course.objects.filter(deleted=False))

    def test_official_validity_false_by_default(self):
        c = _make_course(self.user, self.issuer)
        self.assertFalse(c.official_validity)


class CourseLanguageRelTest(TestCase):
    def setUp(self):
        self.user = _make_user()
        self.issuer = _activate_issuer(self.user)
        self.course = _make_course(self.user, self.issuer)
        uid = _uid()
        self.lang = Language.objects.create(name=f'Lang {uid}', name_iso_639_1=uid[:2])

    def test_create_relation(self):
        rel = CourseLanguageRel.objects.create(course=self.course, language=self.lang)
        self.assertEqual(rel.course, self.course)

    def test_unique_together_prevents_duplicate(self):
        CourseLanguageRel.objects.create(course=self.course, language=self.lang)
        with self.assertRaises(Exception):
            CourseLanguageRel.objects.create(course=self.course, language=self.lang)


class CourseListViewTest(TestCase):
    def setUp(self):
        self.client = Client()
        self.user = _make_user()
        self.issuer = _activate_issuer(self.user)
        _complete_recipient(self.user)
        self.client.force_login(self.user)

    def test_list_loads_for_active_issuer(self):
        response = self.client.get(reverse('issuer_course_list'))
        self.assertEqual(response.status_code, 200)

    def test_list_requires_login(self):
        self.client.logout()
        response = self.client.get(reverse('issuer_course_list'))
        self.assertEqual(response.status_code, 302)

    def test_soft_deleted_courses_excluded(self):
        c = _make_course(self.user, self.issuer, 'Deleted Course')
        c.deleted = True
        c.deletion_date = timezone.now()
        c.save()
        response = self.client.get(reverse('issuer_course_list'))
        page = response.context.get('page_obj') or response.context.get('courses')
        if hasattr(page, 'object_list'):
            ids = [obj.pk for obj in page.object_list]
        elif page:
            ids = [obj.pk for obj in page]
        else:
            ids = []
        self.assertNotIn(c.pk, ids)


class CourseDeleteViewTest(TestCase):
    def setUp(self):
        self.client = Client()
        self.user = _make_user()
        self.issuer = _activate_issuer(self.user)
        _complete_recipient(self.user)
        self.client.force_login(self.user)

    def test_soft_delete_via_post(self):
        course = _make_course(self.user, self.issuer)
        self.client.post(reverse('issuer_course_delete', kwargs={'course_id': course.id}))
        course.refresh_from_db()
        self.assertTrue(course.deleted)
        self.assertIsNotNone(course.deletion_date)


class CourseCreateViewTest(TestCase):
    """Functional tests for issuer_course_create POST — bad input must not 500 or leave
    a partially-created course (CRS-E05..E09 + atomicity)."""

    def setUp(self):
        self.client = Client()
        self.user = _make_user()
        self.issuer = _activate_issuer(self.user)
        _complete_recipient(self.user)
        self.client.force_login(self.user)
        uid = _uid()
        self.unit = _get_unit()
        self.lang = Language.objects.create(name=f'L{uid}', name_iso_639_1=uid[:2])
        self.ctype = CourseType.objects.create(name=f'Type {uid}')

    def _payload(self, **overrides):
        data = {
            'name': 'Django Bootcamp',
            'duration': '40',
            'duration_units': str(self.unit.id),
            'course_type': str(self.ctype.id),
            'languages': [str(self.lang.id)],
        }
        data.update(overrides)
        return data

    def test_valid_create(self):
        self.client.post(reverse('issuer_course_create'), self._payload())
        self.assertTrue(Course.objects.filter(name='Django Bootcamp', deleted=False).exists())

    def test_nonnumeric_duration_does_not_500_or_create(self):
        # CRS-E05 regression.
        before = Course.objects.count()
        resp = self.client.post(reverse('issuer_course_create'), self._payload(duration='abc'))
        self.assertEqual(resp.status_code, 302)
        self.assertEqual(Course.objects.count(), before)

    def test_invalid_course_type_does_not_500_or_create(self):
        # CRS-E07 regression: bad FK id → friendly error, no partial course (atomic rollback).
        before = Course.objects.count()
        resp = self.client.post(reverse('issuer_course_create'),
                                self._payload(course_type='999999'))
        self.assertEqual(resp.status_code, 302)
        self.assertEqual(Course.objects.count(), before)

    def test_invalid_language_rolls_back_course(self):
        # CRS-E08 regression: the course is created before its language rels; a bad language id
        # must roll the whole thing back, not leave a course with no languages.
        before = Course.objects.count()
        resp = self.client.post(reverse('issuer_course_create'),
                                self._payload(name='RollbackMe', languages=['999999']))
        self.assertEqual(resp.status_code, 302)
        self.assertEqual(Course.objects.count(), before)
        self.assertFalse(Course.objects.filter(name='RollbackMe').exists())

    def test_missing_required_field_does_not_create(self):
        before = Course.objects.count()
        resp = self.client.post(reverse('issuer_course_create'), self._payload(name=''))
        self.assertEqual(resp.status_code, 302)
        self.assertEqual(Course.objects.count(), before)
