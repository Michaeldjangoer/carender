import shutil
import tempfile
from io import BytesIO

from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from PIL import Image

from accounts.models import Follow

from .models import Comment, Like, Post, PostImage


def make_image(name="design.png", color=(90, 120, 255)):
    buffer = BytesIO()
    Image.new("RGB", (120, 80), color).save(buffer, format="PNG")
    return SimpleUploadedFile(name, buffer.getvalue(), content_type="image/png")


class MediaTestCase(TestCase):
    """Runs each test with an isolated MEDIA_ROOT so uploads stay tidy."""

    @classmethod
    def setUpClass(cls):
        # Enable the override BEFORE super().setUpClass(), because
        # TestCase.setUpClass() runs setUpTestData().
        cls._media_dir = tempfile.mkdtemp(prefix="cdsm-test-media-")
        cls._override = override_settings(MEDIA_ROOT=cls._media_dir)
        cls._override.enable()
        super().setUpClass()

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        cls._override.disable()
        shutil.rmtree(cls._media_dir, ignore_errors=True)


class GalleryAndDetailTests(MediaTestCase):
    @classmethod
    def setUpTestData(cls):
        cls.author = User.objects.create_user(
            "maya", password="design-pass-123", email="maya@example.com"
        )
        cls.author.profile.display_name = "Maya Designs"
        cls.author.profile.save()
        cls.post = Post.objects.create(
            author=cls.author,
            title="Le Mans 1970 concept",
            description="Clay model first, then 3D.\nFinal render in Blender.",
        )
        cls.img1 = PostImage.objects.create(post=cls.post, image=make_image("front.png"), order=0)
        cls.img2 = PostImage.objects.create(post=cls.post, image=make_image("rear.png"), order=1)
        cls.post.project_file = SimpleUploadedFile("lemans.blend", b"BLENDER-DATA")
        cls.post.save()
        cls.post.refresh_from_db()

    def test_gallery_lists_posts_with_cover_and_like_count(self):
        response = self.client.get(reverse("gallery"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Le Mans 1970 concept")
        self.assertContains(response, "Maya Designs")
        self.assertContains(response, self.img1.image.url)
        self.assertContains(response, "Project file")

    def test_gallery_empty_state(self):
        Post.objects.all().delete()
        response = self.client.get(reverse("gallery"))
        self.assertContains(response, "The gallery is empty for now")

    def test_navigation_links_present_for_anonymous(self):
        response = self.client.get(reverse("gallery"))
        for url in [reverse("gallery"), reverse("post_create"), reverse("login"), reverse("register")]:
            self.assertContains(response, f'href="{url}"')
        self.assertContains(response, "Log in")
        self.assertContains(response, "Sign up")

    def test_navigation_for_authenticated_user_has_profile_and_logout(self):
        self.client.force_login(self.author)
        response = self.client.get(reverse("gallery"))
        self.assertContains(response, reverse("profile", args=["maya"]))
        self.assertContains(response, "Log out")
        self.assertNotContains(response, "Sign up")

    def test_detail_shows_all_required_elements(self):
        response = self.client.get(reverse("post_detail", args=[self.post.pk]))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Le Mans 1970 concept")
        self.assertContains(response, "Maya Designs")
        self.assertContains(response, reverse("profile", args=["maya"]))
        self.assertContains(response, "Clay model first, then 3D.")
        # multiple images -> carousel controls + counter
        self.assertContains(response, self.img1.image.url)
        self.assertContains(response, 'data-carousel-prev', count=1)
        self.assertContains(response, 'data-carousel-next', count=1)
        self.assertContains(response, "1 / 2")
        self.assertContains(response, "Download Project File")
        self.assertContains(response, reverse("post_download", args=[self.post.pk]))
        self.assertContains(response, "Back to Gallery")
        self.assertContains(response, reverse("login") + "?next=")

    def test_detail_without_project_file_hides_download(self):
        post = Post.objects.create(author=self.author, title="Sketch only")
        PostImage.objects.create(post=post, image=make_image("sketch.png"), order=0)
        response = self.client.get(reverse("post_detail", args=[post.pk]))
        self.assertContains(response, "Sketch only")
        self.assertNotContains(response, "Download Project File")
        self.assertNotContains(response, 'data-carousel-prev')

    def test_download_returns_attachment_with_same_filename(self):
        response = self.client.get(reverse("post_download", args=[self.post.pk]))
        self.assertEqual(response.status_code, 200)
        self.assertIn("attachment", response["Content-Disposition"])
        self.assertIn("lemans.blend", response["Content-Disposition"])
        self.assertEqual(b"".join(response.streaming_content), b"BLENDER-DATA")

    def test_download_without_file_is_404(self):
        post = Post.objects.create(author=self.author, title="No file")
        response = self.client.get(reverse("post_download", args=[post.pk]))
        self.assertEqual(response.status_code, 404)

    def test_profile_lists_only_that_users_posts(self):
        other = User.objects.create_user("reza", password="design-pass-123")
        Post.objects.create(author=other, title="Reza hot hatch")
        PostImage.objects.create(post=Post.objects.create(author=self.author, title="Maya roadster"),
                                 image=make_image("roadster.png"), order=0)

        response = self.client.get(reverse("profile", args=["maya"]))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Le Mans 1970 concept")
        self.assertContains(response, "Maya roadster")
        self.assertNotContains(response, "Reza hot hatch")

    def test_unknown_profile_is_404(self):
        response = self.client.get(reverse("profile", args=["nobody"]))
        self.assertEqual(response.status_code, 404)


class LikeTests(MediaTestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = User.objects.create_user("maya", password="design-pass-123")
        cls.post = Post.objects.create(author=cls.user, title="Likeable car")
        PostImage.objects.create(post=cls.post, image=make_image(), order=0)

    def test_anonymous_user_is_redirected_to_login(self):
        response = self.client.post(reverse("post_like", args=[self.post.pk]))
        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse("login"), response["Location"])
        self.assertEqual(Like.objects.count(), 0)

    def test_like_toggles_on_and_off(self):
        self.client.force_login(self.user)

        response = self.client.post(reverse("post_like", args=[self.post.pk]))
        self.assertRedirects(response, reverse("post_detail", args=[self.post.pk]))
        self.assertEqual(Like.objects.count(), 1)

        detail = self.client.get(reverse("post_detail", args=[self.post.pk]))
        self.assertContains(detail, "Liked")
        self.assertContains(detail, 'aria-pressed="true"')

        self.client.post(reverse("post_like", args=[self.post.pk]))
        self.assertEqual(Like.objects.count(), 0)
        detail = self.client.get(reverse("post_detail", args=[self.post.pk]))
        self.assertContains(detail, 'aria-pressed="false"')

    def test_like_endpoint_rejects_get(self):
        self.client.force_login(self.user)
        response = self.client.get(reverse("post_like", args=[self.post.pk]))
        self.assertEqual(response.status_code, 405)


class CreatePostTests(MediaTestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = User.objects.create_user("maya", password="design-pass-123")

    def test_anonymous_is_redirected_to_login(self):
        response = self.client.get(reverse("post_create"))
        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse("login"), response["Location"])

    def test_form_page_renders(self):
        self.client.force_login(self.user)
        response = self.client.get(reverse("post_create"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'enctype="multipart/form-data"')
        self.assertContains(response, 'id="id_images"')
        self.assertContains(response, 'multiple')
        self.assertContains(response, 'id="id_project_file"')

    def test_create_post_with_multiple_images_and_project_file(self):
        self.client.force_login(self.user)
        files = [make_image("front.png"), make_image("rear.png", color=(255, 80, 120))]
        response = self.client.post(
            reverse("post_create"),
            {
                "title": "Retro GT",
                "description": "Two images and a Blender file.",
                "images": files,
                "project_file": SimpleUploadedFile("retro_gt.blend", b"BLENDER-DATA"),
            },
        )
        post = Post.objects.get()
        self.assertRedirects(response, reverse("post_detail", args=[post.pk]))
        self.assertEqual(post.author, self.user)
        self.assertEqual(post.title, "Retro GT")
        self.assertEqual(post.images.count(), 2)
        self.assertEqual([image.order for image in post.images.all()], [0, 1])
        self.assertTrue(post.project_file.name.endswith(".blend"))
        self.assertTrue(post.project_file.storage.exists(post.project_file.name))
        self.assertEqual(post.project_file_name, "retro_gt.blend")

        detail = self.client.get(reverse("post_detail", args=[post.pk]))
        self.assertContains(detail, "Retro GT")
        self.assertContains(detail, "1 / 2")
        gallery = self.client.get(reverse("gallery"))
        self.assertContains(gallery, "Retro GT")

    def test_project_file_is_optional(self):
        self.client.force_login(self.user)
        response = self.client.post(
            reverse("post_create"),
            {"title": "Sketch only", "description": "", "images": [make_image()]},
        )
        post = Post.objects.get()
        self.assertRedirects(response, reverse("post_detail", args=[post.pk]))
        self.assertFalse(post.project_file)

    def test_missing_images_is_rejected(self):
        self.client.force_login(self.user)
        response = self.client.post(
            reverse("post_create"),
            {"title": "No images", "description": "nothing"},
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Please choose at least one image.")
        self.assertEqual(Post.objects.count(), 0)

    def test_unsupported_project_file_extension_is_rejected(self):
        self.client.force_login(self.user)
        response = self.client.post(
            reverse("post_create"),
            {
                "title": "Bad file",
                "description": "",
                "images": [make_image()],
                "project_file": SimpleUploadedFile("virus.exe", b"MZ"),
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Unsupported project file type")
        self.assertEqual(Post.objects.count(), 0)

    def test_fake_image_is_rejected(self):
        self.client.force_login(self.user)
        fake = SimpleUploadedFile("notes.png", b"this is not an image", content_type="image/png")
        response = self.client.post(
            reverse("post_create"),
            {"title": "Fake", "description": "", "images": [fake]},
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "does not look like a valid image file")
        self.assertEqual(Post.objects.count(), 0)

    def test_too_many_images_are_rejected(self):
        self.client.force_login(self.user)
        files = [make_image(f"img{i}.png") for i in range(11)]
        response = self.client.post(
            reverse("post_create"),
            {"title": "Too many", "description": "", "images": files},
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "at most 10 images")
        self.assertEqual(Post.objects.count(), 0)


class CommentTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.author = User.objects.create_user("maya", password="design-pass-123")
        cls.author.profile.display_name = "Maya Designs"
        cls.author.profile.save()
        cls.reader = User.objects.create_user("reza", password="design-pass-123")
        cls.reader.profile.display_name = "Reza K."
        cls.reader.profile.save()
        cls.stranger = User.objects.create_user("stranger", password="design-pass-123")
        cls.post = Post.objects.create(author=cls.author, title="Commentable car")

    def test_detail_shows_comment_form_for_logged_in_user(self):
        self.client.force_login(self.reader)
        response = self.client.get(reverse("post_detail", args=[self.post.pk]))
        self.assertContains(response, "Add a comment")
        self.assertContains(response, reverse("comment_create", args=[self.post.pk]))
        self.assertContains(response, "Post comment")
        self.assertNotContains(response, "Log in to comment")

    def test_detail_shows_login_button_for_anonymous(self):
        response = self.client.get(reverse("post_detail", args=[self.post.pk]))
        self.assertContains(response, "Log in to comment")
        self.assertNotContains(response, "Post comment</button>")
        self.assertContains(response, "No comments yet")

    def test_logged_in_user_can_post_comment(self):
        self.client.force_login(self.reader)
        response = self.client.post(
            reverse("comment_create", args=[self.post.pk]),
            {"body": "  Love the stance and the wheels.  "},
        )
        expected = reverse("post_detail", args=[self.post.pk]) + "#comments"
        self.assertRedirects(response, expected)
        comment = Comment.objects.get()
        self.assertEqual(comment.author, self.reader)
        self.assertEqual(comment.post, self.post)
        self.assertEqual(comment.body, "Love the stance and the wheels.")

        detail = self.client.get(reverse("post_detail", args=[self.post.pk]))
        self.assertContains(detail, "Love the stance and the wheels.")
        self.assertContains(detail, "Reza K.")
        self.assertContains(detail, "1 comment")
        self.assertNotContains(detail, "No comments yet")

    def test_empty_comment_is_rejected(self):
        self.client.force_login(self.reader)
        response = self.client.post(
            reverse("comment_create", args=[self.post.pk]),
            {"body": "   "},
            follow=True,
        )
        self.assertRedirects(response, reverse("post_detail", args=[self.post.pk]) + "#comments")
        self.assertContains(response, "could not be posted")
        self.assertEqual(Comment.objects.count(), 0)

    def test_too_long_comment_is_rejected(self):
        self.client.force_login(self.reader)
        self.client.post(
            reverse("comment_create", args=[self.post.pk]),
            {"body": "x" * 1001},
        )
        self.assertEqual(Comment.objects.count(), 0)

    def test_anonymous_post_comment_redirects_to_login(self):
        response = self.client.post(
            reverse("comment_create", args=[self.post.pk]),
            {"body": "Anonymous comment"},
        )
        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse("login"), response["Location"])
        self.assertEqual(Comment.objects.count(), 0)

    def test_comment_endpoints_reject_get(self):
        comment = Comment.objects.create(post=self.post, author=self.reader, body="Hi")
        self.client.force_login(self.reader)
        self.assertEqual(
            self.client.get(reverse("comment_create", args=[self.post.pk])).status_code, 405
        )
        self.assertEqual(
            self.client.get(reverse("comment_delete", args=[comment.pk])).status_code, 405
        )

    def test_comment_author_can_delete_own_comment(self):
        comment = Comment.objects.create(post=self.post, author=self.reader, body="Oops")
        self.client.force_login(self.reader)
        response = self.client.post(reverse("comment_delete", args=[comment.pk]))
        self.assertRedirects(
            response, reverse("post_detail", args=[self.post.pk]) + "#comments"
        )
        self.assertEqual(Comment.objects.count(), 0)

    def test_post_author_can_delete_comments_on_their_post(self):
        comment = Comment.objects.create(post=self.post, author=self.reader, body="Spam")
        self.client.force_login(self.author)
        response = self.client.post(reverse("comment_delete", args=[comment.pk]))
        self.assertEqual(response.status_code, 302)
        self.assertEqual(Comment.objects.count(), 0)

    def test_unrelated_user_cannot_delete_comment(self):
        comment = Comment.objects.create(post=self.post, author=self.reader, body="Mine")
        self.client.force_login(self.stranger)
        response = self.client.post(reverse("comment_delete", args=[comment.pk]))
        self.assertEqual(response.status_code, 403)
        self.assertEqual(Comment.objects.count(), 1)

    def test_anonymous_cannot_delete_comment(self):
        comment = Comment.objects.create(post=self.post, author=self.reader, body="Mine")
        response = self.client.post(reverse("comment_delete", args=[comment.pk]))
        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse("login"), response["Location"])
        self.assertEqual(Comment.objects.count(), 1)

    def test_comments_are_listed_in_chronological_order(self):
        Comment.objects.create(post=self.post, author=self.reader, body="First thought")
        Comment.objects.create(post=self.post, author=self.author, body="Second thought")
        response = self.client.get(reverse("post_detail", args=[self.post.pk]))
        self.assertLess(
            response.content.index(b"First thought"),
            response.content.index(b"Second thought"),
        )

    def test_gallery_card_shows_comment_count(self):
        Comment.objects.create(post=self.post, author=self.reader, body="Hello")
        response = self.client.get(reverse("gallery"))
        self.assertContains(response, 'title="1 comment"')


class FeedTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.maya = User.objects.create_user("maya", password="design-pass-123")
        cls.reza = User.objects.create_user("reza", password="design-pass-123")
        cls.sara = User.objects.create_user("sara", password="design-pass-123")
        cls.omid = User.objects.create_user("omid", password="design-pass-123")
        cls.maya_post = Post.objects.create(author=cls.maya, title="Maya coupe")
        cls.reza_post = Post.objects.create(author=cls.reza, title="Reza rally")
        cls.sara_post = Post.objects.create(author=cls.sara, title="Sara sedan")
        Follow.objects.create(follower=cls.maya, following=cls.reza)

    def test_anonymous_sees_latest_only_without_feed_tabs(self):
        response = self.client.get(reverse("gallery"))
        self.assertEqual(response.context["current_feed"], "latest")
        for title in ("Maya coupe", "Reza rally", "Sara sedan"):
            self.assertContains(response, title)
        self.assertNotContains(response, 'class="feed-tabs"')

    def test_anonymous_following_feed_falls_back_to_latest(self):
        response = self.client.get(reverse("gallery") + "?feed=following")
        self.assertEqual(response.context["current_feed"], "latest")
        self.assertContains(response, "Sara sedan")

    def test_unknown_feed_value_falls_back_to_latest(self):
        self.client.force_login(self.maya)
        response = self.client.get(reverse("gallery") + "?feed=weird")
        self.assertEqual(response.context["current_feed"], "latest")
        self.assertContains(response, "Sara sedan")

    def test_logged_in_user_sees_feed_tabs(self):
        self.client.force_login(self.maya)
        response = self.client.get(reverse("gallery"))
        self.assertContains(response, 'class="feed-tabs"')
        self.assertContains(response, reverse("gallery") + "?feed=following")
        self.assertContains(response, "Following")

    def test_following_feed_shows_followed_and_own_posts(self):
        self.client.force_login(self.maya)
        response = self.client.get(reverse("gallery") + "?feed=following")
        self.assertEqual(response.context["current_feed"], "following")
        self.assertEqual(response.context["total_posts"], 2)
        self.assertContains(response, "Maya coupe")
        self.assertContains(response, "Reza rally")
        self.assertNotContains(response, "Sara sedan")
        self.assertContains(response, "From designers you follow")

    def test_following_feed_with_no_follows_still_shows_own_posts(self):
        self.client.force_login(self.sara)
        response = self.client.get(reverse("gallery") + "?feed=following")
        self.assertEqual(response.context["total_posts"], 1)
        self.assertContains(response, "Sara sedan")
        self.assertNotContains(response, "Reza rally")

    def test_following_feed_empty_state(self):
        self.client.force_login(self.omid)
        response = self.client.get(reverse("gallery") + "?feed=following")
        self.assertContains(response, "Your following feed is quiet")
        self.assertContains(response, "Explore the latest designs")

    def test_following_feed_is_empty_after_unfollowing(self):
        self.client.force_login(self.omid)
        Follow.objects.create(follower=self.omid, following=self.reza)
        response = self.client.get(reverse("gallery") + "?feed=following")
        self.assertContains(response, "Reza rally")

        Follow.objects.filter(follower=self.omid, following=self.reza).delete()
        response = self.client.get(reverse("gallery") + "?feed=following")
        self.assertNotContains(response, "Reza rally")
        self.assertContains(response, "Your following feed is quiet")


class MarkdownFilterTests(TestCase):
    def render(self, text):
        from django.template import Context, Template

        template = Template("{% load cdsm_markdown %}{{ value|markdown }}")
        return template.render(Context({"value": text}))

    def test_headings_bold_and_lists(self):
        output = self.render("## Tools\n\n**Blender** and *Cycles*\n\n- modeling\n- shading")
        self.assertIn("<h2>Tools</h2>", output)
        self.assertIn("<strong>Blender</strong>", output)
        self.assertIn("<em>Cycles</em>", output)
        self.assertIn("<ul>", output)
        self.assertIn("<li>modeling</li>", output)

    def test_fenced_code_and_table(self):
        output = self.render(
            "```python\nprint('hi')\n```\n\n| Tool | Use |\n| --- | --- |\n| Blender | Render |"
        )
        self.assertIn("<pre><code", output)
        self.assertIn("print(", output)
        self.assertIn("<table>", output)
        self.assertIn("<th>Tool</th>", output)
        self.assertIn("<td>Render</td>", output)

    def test_script_tags_and_content_are_removed(self):
        output = self.render(
            "Safe text\n\n<script>alert('xss')</script>\n\n<style>body{display:none}</style>"
        )
        self.assertIn("Safe text", output)
        self.assertNotIn("<script", output)
        self.assertNotIn("alert(", output)
        self.assertNotIn("<style", output)
        self.assertNotIn("display:none", output)

    def test_event_handlers_and_unknown_tags_are_stripped(self):
        output = self.render(
            '<img src="https://example.com/a.png" onerror="alert(1)">\n\n'
            '<div onclick="evil()">Hi</div>'
        )
        self.assertNotIn("onerror", output)
        self.assertNotIn("onclick", output)
        self.assertNotIn("<div", output)
        self.assertIn("Hi", output)

    def test_javascript_and_data_urls_are_stripped(self):
        output = self.render("[click](javascript:alert(1))\n\n![x](data:image/png;base64,AAAA)")
        self.assertNotIn("javascript:", output)
        self.assertNotIn("data:image", output)

    def test_http_links_get_safe_rel(self):
        output = self.render("[Portfolio](https://example.com/work)")
        self.assertIn('href="https://example.com/work"', output)
        self.assertIn('rel="noopener noreferrer"', output)

    def test_empty_value_returns_empty_string(self):
        self.assertEqual(self.render(""), "")
