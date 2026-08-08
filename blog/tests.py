# blog/tests.py
import json
import uuid
from django.test import TestCase, Client
from django.urls import reverse
from django.utils import timezone

from .models import PostCategory, PostTag, Post, PostComment


def _uid():
    return uuid.uuid4().hex[:8]


def _make_category(name=None):
    name = name or f'Cat {_uid()}'
    cat, _ = PostCategory.objects.get_or_create(name=name, defaults={'order': 0})
    return cat


def _make_tag(name=None):
    name = name or f'Tag {_uid()}'
    tag, _ = PostTag.objects.get_or_create(name=name)
    return tag


def _make_post(title=None, status='published', is_featured=False, category=None):
    return Post.objects.create(
        title=title or f'Post {_uid()}',
        excerpt='Excerpt.',
        content='<p>Content.</p>',
        status=status,
        is_featured=is_featured,
        category=category,
    )


class PostCategoryModelTest(TestCase):
    def test_str_returns_name(self):
        cat = _make_category('Technology')
        self.assertEqual(str(cat), 'Technology')

    def test_get_post_count_zero(self):
        cat = _make_category()
        self.assertEqual(cat.get_post_count(), 0)

    def test_get_post_count_published(self):
        cat = _make_category()
        _make_post(category=cat, status='published')
        self.assertEqual(cat.get_post_count(), 1)

    def test_slug_auto_generated(self):
        cat = _make_category()
        self.assertTrue(len(cat.slug) > 0)


class PostTagModelTest(TestCase):
    def test_str_returns_name(self):
        tag = _make_tag('Django')
        self.assertEqual(str(tag), 'Django')

    def test_default_color(self):
        tag = _make_tag()
        self.assertEqual(tag.color, '#3498db')


class PostModelTest(TestCase):
    def test_slug_auto_generated(self):
        post = _make_post(title=f'Unique Post {_uid()}')
        self.assertTrue(len(post.slug) > 0)

    def test_reading_time_auto_calculated(self):
        long_content = ' '.join(['word'] * 600)
        post = Post.objects.create(
            title=f'Long Post {_uid()}', excerpt='E', content=long_content, status='published'
        )
        self.assertGreaterEqual(post.reading_time, 3)

    def test_published_date_set_on_publish(self):
        post = _make_post(status='published')
        self.assertIsNotNone(post.published_date)

    def test_published_date_none_for_draft(self):
        post = _make_post(status='draft')
        self.assertIsNone(post.published_date)

    def test_increment_views(self):
        post = _make_post()
        self.assertEqual(post.views_count, 0)
        post.increment_views()
        post.refresh_from_db()
        self.assertEqual(post.views_count, 1)

    def test_get_approved_comments_filters_unapproved(self):
        post = _make_post()
        PostComment.objects.create(
            post=post, name='A', email='a@test.com', content='ok', is_approved=True
        )
        PostComment.objects.create(
            post=post, name='B', email='b@test.com', content='spam', is_approved=False
        )
        self.assertEqual(len(post.get_approved_comments()), 1)


class PostCommentModelTest(TestCase):
    def setUp(self):
        self.post = _make_post()

    def test_default_not_approved(self):
        c = PostComment.objects.create(
            post=self.post, name='U', email='u@test.com', content='Hi'
        )
        self.assertFalse(c.is_approved)

    def test_nested_comment_has_parent(self):
        parent = PostComment.objects.create(
            post=self.post, name='P', email='p@test.com', content='Parent'
        )
        child = PostComment.objects.create(
            post=self.post, name='C', email='c@test.com', content='Child', parent=parent
        )
        self.assertEqual(child.parent, parent)

    def test_get_replies(self):
        parent = PostComment.objects.create(
            post=self.post, name='P', email='p@test.com', content='Parent', is_approved=True
        )
        child = PostComment.objects.create(
            post=self.post, name='C', email='c@test.com', content='Child', parent=parent, is_approved=True
        )
        self.assertIn(child, parent.get_replies())


class BlogHomeViewTest(TestCase):
    def test_loads_200_with_no_posts(self):
        # Empty blog should not crash
        response = self.client.get(reverse('blog_home'))
        self.assertEqual(response.status_code, 200)

    def test_uses_correct_template(self):
        response = self.client.get(reverse('blog_home'))
        self.assertTemplateUsed(response, 'blog/blog_home.html')

    def test_search_with_no_matches_returns_200(self):
        # BLOG-E02: a search that matches nothing must not crash.
        _make_post(title='Something')
        response = self.client.get(reverse('blog_home'), {'q': 'zzz-no-match-xyz'})
        self.assertEqual(response.status_code, 200)

    def test_pagination_out_of_range_returns_200(self):
        # BLOG-E03: an out-of-range page must clamp, not error.
        _make_post()
        response = self.client.get(reverse('blog_home'), {'page': '999'})
        self.assertEqual(response.status_code, 200)


class BlogPostDetailViewTest(TestCase):
    def setUp(self):
        self.post = _make_post(status='published')
        self.url = reverse('blog_post_detail', kwargs={'slug': self.post.slug})

    def test_draft_post_returns_404(self):
        # BLOG-E04: unpublished posts are not publicly reachable.
        draft = _make_post(status='draft')
        url = reverse('blog_post_detail', kwargs={'slug': draft.slug})
        self.assertEqual(self.client.get(url).status_code, 404)

    def test_view_increments_count(self):
        before = self.post.views_count
        self.client.get(self.url)
        self.post.refresh_from_db()
        self.assertEqual(self.post.views_count, before + 1)

    def test_valid_comment_created_unapproved(self):
        self.client.post(self.url, {
            'name': 'Ana', 'email': 'ana@test.com', 'content': 'Great post',
        })
        comment = PostComment.objects.filter(post=self.post, name='Ana').first()
        self.assertIsNotNone(comment)
        self.assertFalse(comment.is_approved)  # moderation: never auto-approve

    def test_comment_missing_fields_shows_error_no_create(self):
        self.client.post(self.url, {'name': 'Ana', 'email': '', 'content': ''})
        self.assertEqual(PostComment.objects.filter(post=self.post).count(), 0)

    def test_comment_malformed_parent_id_does_not_500(self):
        # BLOG-E10 regression: a non-numeric parent_id must become a top-level comment, not crash.
        response = self.client.post(self.url, {
            'name': 'Ana', 'email': 'ana@test.com', 'content': 'Reply',
            'parent_id': 'abc',
        })
        self.assertEqual(response.status_code, 302)
        comment = PostComment.objects.filter(post=self.post, name='Ana').first()
        self.assertIsNotNone(comment)
        self.assertIsNone(comment.parent)

    def test_comment_nonexistent_parent_id_does_not_500(self):
        # BLOG-E09 regression: a parent_id that does not exist is ignored (top-level comment).
        response = self.client.post(self.url, {
            'name': 'Ana', 'email': 'ana@test.com', 'content': 'Reply',
            'parent_id': '999999',
        })
        self.assertEqual(response.status_code, 302)
        comment = PostComment.objects.filter(post=self.post, name='Ana').first()
        self.assertIsNotNone(comment)
        self.assertIsNone(comment.parent)

    def test_comment_valid_parent_id_is_linked(self):
        parent = PostComment.objects.create(
            post=self.post, name='P', email='p@test.com', content='Parent', is_approved=True
        )
        self.client.post(self.url, {
            'name': 'Child', 'email': 'c@test.com', 'content': 'Reply',
            'parent_id': str(parent.id),
        })
        child = PostComment.objects.filter(post=self.post, name='Child').first()
        self.assertEqual(child.parent_id, parent.id)


class BlogCategoryTagViewTest(TestCase):
    def test_category_not_found_returns_404(self):
        self.assertEqual(
            self.client.get(reverse('blog_category', kwargs={'slug': 'nope-xyz'})).status_code, 404
        )

    def test_tag_not_found_returns_404(self):
        self.assertEqual(
            self.client.get(reverse('blog_tag', kwargs={'slug': 'nope-xyz'})).status_code, 404
        )
