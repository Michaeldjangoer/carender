import shutil
import struct
import tempfile
import zlib
from datetime import timedelta
from io import BytesIO
from pathlib import Path
from urllib.parse import urlencode

from django.conf import settings
from django.contrib.auth.models import User
from django.core.cache import cache
from django.core.files.storage import default_storage
from django.contrib.staticfiles import finders
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import connection
from django.test import Client, SimpleTestCase, TestCase, override_settings
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone
from PIL import Image, features

from accounts.models import Follow
from cdsm.caching import GALLERY_CACHE, versioned_cache_key
from projects.models import Project

from .models import Comment, Like, Post, PostImage
from .tasks import build_post_image_preview


def make_image(name="design.png", color=(90, 120, 255), image_format="PNG", size=(120, 80)):
    buffer = BytesIO()
    Image.new("RGB", size, color).save(buffer, format=image_format)
    content_type = {
        "PNG": "image/png",
        "JPEG": "image/jpeg",
        "WEBP": "image/webp",
        "GIF": "image/gif",
    }.get(image_format, "application/octet-stream")
    return SimpleUploadedFile(name, buffer.getvalue(), content_type=content_type)


def make_png_header(width, height):
    """Return a tiny PNG containing only signature + IHDR + IEND chunks."""

    def chunk(kind, data):
        checksum = zlib.crc32(kind + data) & 0xFFFFFFFF
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", checksum)

    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", ihdr)
        + chunk(b"IEND", b"")
    )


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

    def test_detail_renders_exact_like_url_and_ajax_toggle_returns_json(self):
        self.client.force_login(self.user)
        detail_url = reverse("post_detail", args=[self.post.pk])
        like_url = reverse("post_like", args=[self.post.pk])

        detail = self.client.get(detail_url)
        self.assertEqual(detail.status_code, 200)
        self.assertContains(detail, f'data-like-url="{like_url}"')
        self.assertContains(detail, f'action="{like_url}"')
        self.assertContains(detail, "data-like-label")
        self.assertContains(detail, "data-like-count")
        self.assertNotContains(detail, 'data-like-url="like/')

        response = self.client.post(
            like_url,
            HTTP_X_REQUESTED_WITH="XMLHttpRequest",
            HTTP_ACCEPT="application/json",
        )
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertTrue(data["liked"])
        self.assertEqual(data["like_count"], 1)
        self.assertEqual(data["redirect_url"], detail_url)
        self.assertEqual(Like.objects.count(), 1)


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
        self.assertContains(response, 'id="image-status"')
        self.assertContains(response, "15 MB")
        self.assertContains(response, "WebP")
        self.assertContains(response, "drafts can be saved without images")
        self.assertContains(response, "Leave unchecked to publish now")
        self.assertContains(response, "published visual posts")

    def test_optimized_webp_upload_is_accepted(self):
        self.client.force_login(self.user)
        webp = make_image("optimized.webp", image_format="WEBP", size=(640, 360))
        response = self.client.post(
            reverse("post_create"),
            {
                "title": "Optimized upload",
                "description": "Converted in the browser.",
                "images": [webp],
            },
        )
        post = Post.objects.get()
        self.assertRedirects(response, reverse("post_detail", args=[post.pk]))
        self.assertEqual(post.images.count(), 1)
        self.assertTrue(post.images.first().image.name.endswith(".webp"))

    def test_multiple_mixed_formats_are_accepted(self):
        self.client.force_login(self.user)
        files = [
            make_image("front.png"),
            make_image("rear.jpg", image_format="JPEG"),
            make_image("detail.webp", image_format="WEBP"),
            make_image("anim.gif", image_format="GIF"),
        ]
        response = self.client.post(
            reverse("post_create"),
            {"title": "Mixed formats", "description": "", "images": files},
        )
        post = Post.objects.get()
        self.assertRedirects(response, reverse("post_detail", args=[post.pk]))
        self.assertEqual(post.images.count(), 4)

    def test_oversized_image_is_rejected_with_clear_error(self):
        self.client.force_login(self.user)
        oversized = SimpleUploadedFile(
            "huge.png",
            b"0" * (settings.MAX_IMAGE_SIZE + 1),
            content_type="image/png",
        )
        response = self.client.post(
            reverse("post_create"),
            {"title": "Huge", "description": "", "images": [oversized]},
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "huge.png: Each image must be 15 MB or smaller.")
        self.assertEqual(Post.objects.count(), 0)

    def test_high_pixel_count_image_is_rejected(self):
        self.client.force_login(self.user)
        wide = SimpleUploadedFile(
            "wide.png",
            make_png_header(8000, 7000),
            content_type="image/png",
        )
        response = self.client.post(
            reverse("post_create"),
            {"title": "Too many pixels", "description": "", "images": [wide]},
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Image is too large (8000 x 7000 pixels)")
        self.assertContains(response, "50 megapixels")
        self.assertEqual(Post.objects.count(), 0)

    def test_decompression_bomb_image_is_handled_gracefully(self):
        self.client.force_login(self.user)
        bomb = SimpleUploadedFile(
            "bomb.png",
            make_png_header(20000, 20000),
            content_type="image/png",
        )
        response = self.client.post(
            reverse("post_create"),
            {"title": "Bomb", "description": "", "images": [bomb]},
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Image dimensions are too large to process safely.")
        self.assertEqual(Post.objects.count(), 0)

    def test_edit_page_shows_existing_project_file_name(self):
        self.client.force_login(self.user)
        post = Post.objects.create(
            author=self.user,
            title="With file",
            project_file=SimpleUploadedFile("benz for test.blend", b"BLEND"),
        )
        response = self.client.get(reverse("post_edit", args=[post.pk]))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "benz for test.blend")
        self.assertContains(response, "choose a new file to replace")
        self.assertContains(response, "Remove the current project file")
        self.assertNotContains(response, "Currently:")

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

    def test_create_render3d_with_image_only_succeeds_and_notes_later_project_file(self):
        self.client.force_login(self.user)
        response = self.client.post(
            reverse("post_create"),
            {
                "kind": Post.Kind.RENDER_3D,
                "title": "Image only render",
                "description": "No project file yet.",
                "images": [make_image("render.png")],
            },
            follow=True,
        )
        post = Post.objects.get()
        self.assertRedirects(response, reverse("post_detail", args=[post.pk]))
        self.assertEqual(post.kind, Post.Kind.RENDER_3D)
        self.assertEqual(post.images.count(), 1)
        self.assertFalse(post.project_file)
        self.assertContains(response, "add a project file later by editing this post")

    @override_settings(MAX_PROJECT_FILE_SIZE=2 * 1024 * 1024)
    def test_project_file_over_limit_returns_clear_form_error(self):
        self.client.force_login(self.user)
        oversized = SimpleUploadedFile(
            "too_big.blend",
            b"x" * (2 * 1024 * 1024 + 1),
            content_type="application/octet-stream",
        )
        response = self.client.post(
            reverse("post_create"),
            {
                "kind": Post.Kind.FILE,
                "title": "Huge blend",
                "project_file": oversized,
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Project files must be 2 MB or smaller.")
        self.assertEqual(Post.objects.count(), 0)

    @override_settings(DATA_UPLOAD_MAX_MEMORY_SIZE=1024)
    def test_oversized_form_post_returns_413_with_readable_message(self):
        self.client.force_login(self.user)
        response = self.client.post(
            reverse("post_create"),
            {
                "kind": Post.Kind.RENDER_3D,
                "title": "x" * 4096,
                "description": "",
                "images": [make_image()],
            },
        )
        self.assertEqual(response.status_code, 413)
        self.assertContains(
            response, "too large for the server to accept", status_code=413
        )
        self.assertEqual(Post.objects.count(), 0)

    @override_settings(DATA_UPLOAD_MAX_MEMORY_SIZE=1024)
    def test_oversized_post_with_csrf_middleware_returns_413_page(self):
        csrf_client = Client(enforce_csrf_checks=True)
        csrf_client.force_login(self.user)
        page = csrf_client.get(reverse("post_create"))
        token = page.cookies["csrftoken"].value
        response = csrf_client.post(
            reverse("post_create"),
            {
                "kind": Post.Kind.RENDER_3D,
                "title": "x" * 4096,
                "description": "",
                "images": [make_image()],
            },
            HTTP_X_CSRFTOKEN=token,
        )
        self.assertEqual(response.status_code, 413)
        self.assertContains(
            response, "too large for the server to accept", status_code=413
        )
        self.assertEqual(Post.objects.count(), 0)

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


class PostKindCreateTests(MediaTestCase):
    @classmethod
    def setUpTestData(cls):
        cls.maya = User.objects.create_user("maya", password="design-pass-123")
        cls.reza = User.objects.create_user("reza", password="design-pass-123")
        cls.maya_project = Project.objects.create(owner=cls.maya, title="Maya GT")
        cls.reza_project = Project.objects.create(owner=cls.reza, title="Reza GT")

    def post_create(self, data):
        return self.client.post(reverse("post_create"), data)

    def test_create_article_with_markdown_no_images(self):
        self.client.force_login(self.maya)
        body = (
            "# Aero study\n\n"
            "**Bold insight** and a [link](https://example.com).\n\n"
            "<script>alert('xss')</script>\n\n"
            "> Downforce matters.\n\n"
            "- Front splitter\n- Rear diffuser"
        )
        response = self.post_create(
            {
                "kind": "article",
                "title": "How I designed a Le Mans car",
                "description": "Process notes",
                "body": body,
            }
        )
        post = Post.objects.get()
        self.assertRedirects(response, reverse("post_detail", args=[post.pk]))
        self.assertEqual(post.kind, "article")
        self.assertEqual(post.images.count(), 0)
        self.assertEqual(post.video_url, "")
        self.assertEqual(post.external_url, "")

        detail = self.client.get(reverse("post_detail", args=[post.pk]))
        self.assertContains(detail, "<h1>Aero study</h1>", html=False)
        self.assertContains(detail, "<strong>Bold insight</strong>")
        self.assertContains(detail, "<blockquote>")
        self.assertContains(detail, "<li>Front splitter</li>")
        self.assertContains(detail, "Article")
        self.assertNotContains(detail, "<script>alert")
        self.assertNotContains(detail, "alert(")
        self.assertNotContains(detail, "Download Project File")

    def test_article_requires_body(self):
        self.client.force_login(self.maya)
        response = self.post_create(
            {"kind": "article", "title": "Empty article", "body": "   "}
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Please write the article content.")
        self.assertEqual(Post.objects.count(), 0)

    def test_readme_requires_body(self):
        self.client.force_login(self.maya)
        response = self.post_create(
            {"kind": "readme", "title": "Empty readme", "body": ""}
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Please write the README content.")
        self.assertEqual(Post.objects.count(), 0)

    def test_readme_with_body_renders_markdown(self):
        self.client.force_login(self.maya)
        response = self.post_create(
            {
                "kind": "readme",
                "title": "Project README",
                "body": "## Setup\n\nInstall **Blender** first.",
            }
        )
        post = Post.objects.get()
        self.assertRedirects(response, reverse("post_detail", args=[post.pk]))
        detail = self.client.get(reverse("post_detail", args=[post.pk]))
        self.assertContains(detail, "<h2>Setup</h2>")
        self.assertContains(detail, "README")

    def test_video_requires_url(self):
        self.client.force_login(self.maya)
        response = self.post_create({"kind": "video", "title": "No link"})
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Please paste a link to the video.")
        self.assertEqual(Post.objects.count(), 0)

    def test_video_with_external_link(self):
        self.client.force_login(self.maya)
        url = "https://www.youtube.com/watch?v=abc123"
        response = self.post_create(
            {"kind": "video", "title": "Modeling timelapse", "video_url": url}
        )
        post = Post.objects.get()
        self.assertRedirects(response, reverse("post_detail", args=[post.pk]))
        self.assertEqual(post.kind, "video")
        self.assertEqual(post.video_url, url)
        self.assertFalse(bool(post.images.all()))

        detail = self.client.get(reverse("post_detail", args=[post.pk]))
        self.assertContains(detail, "Watch video")
        self.assertContains(detail, f'href="{url}"')
        self.assertContains(detail, 'target="_blank"')
        self.assertContains(detail, 'rel="noopener noreferrer"')
        self.assertNotContains(detail, "data-carousel")

    def test_video_rejects_non_http_urls(self):
        self.client.force_login(self.maya)
        for bad in ("ftp://example.com/video.mp4", "javascript:alert(1)"):
            with self.subTest(url=bad):
                response = self.post_create(
                    {"kind": "video", "title": "Bad link", "video_url": bad}
                )
                self.assertEqual(response.status_code, 200)
                self.assertContains(response, "valid URL")
                self.assertEqual(Post.objects.count(), 0)

    def test_file_with_uploaded_project_file(self):
        self.client.force_login(self.maya)
        response = self.post_create(
            {
                "kind": "file",
                "title": "Le Mans .blend",
                "project_file": SimpleUploadedFile("lemans.blend", b"BLENDER-DATA"),
            }
        )
        post = Post.objects.get()
        self.assertRedirects(response, reverse("post_detail", args=[post.pk]))
        self.assertEqual(post.kind, "file")
        self.assertTrue(post.project_file.name.endswith(".blend"))
        detail = self.client.get(reverse("post_detail", args=[post.pk]))
        self.assertContains(detail, "Download Project File")
        self.assertNotContains(detail, "Open external file")

    def test_file_with_external_url_only(self):
        self.client.force_login(self.maya)
        url = "https://3dsky.org/3dmodels/show/car"
        response = self.post_create(
            {
                "kind": "file",
                "title": "External model",
                "external_url": url,
            }
        )
        post = Post.objects.get()
        self.assertRedirects(response, reverse("post_detail", args=[post.pk]))
        self.assertEqual(post.kind, "file")
        self.assertEqual(post.external_url, url)
        self.assertFalse(bool(post.project_file))
        detail = self.client.get(reverse("post_detail", args=[post.pk]))
        self.assertContains(detail, "Open external file")
        self.assertContains(detail, f'href="{url}"')
        self.assertContains(detail, 'rel="noopener noreferrer"')

    def test_file_kind_with_images_only_succeeds_and_notes_later_project_file(self):
        self.client.force_login(self.maya)
        response = self.post_create(
            {
                "kind": "file",
                "title": "Preview images first",
                "images": [make_image("preview.png")],
            }
        )
        post = Post.objects.get()
        self.assertRedirects(response, reverse("post_detail", args=[post.pk]))
        self.assertEqual(post.kind, Post.Kind.FILE)
        self.assertEqual(post.images.count(), 1)
        self.assertFalse(post.project_file)

        detail = self.client.get(reverse("post_detail", args=[post.pk]))
        self.assertContains(detail, post.images.first().image.url)

    def test_file_requires_file_or_external_link(self):
        self.client.force_login(self.maya)
        response = self.post_create({"kind": "file", "title": "Empty file"})
        self.assertEqual(response.status_code, 200)
        self.assertContains(
            response,
            "Upload a project file, paste an external download link, or choose at least one image.",
        )
        self.assertContains(response, "add a project file later by editing the post")
        self.assertEqual(Post.objects.count(), 0)

    def test_file_rejects_non_http_external_url(self):
        self.client.force_login(self.maya)
        response = self.post_create(
            {
                "kind": "file",
                "title": "FTP file",
                "external_url": "ftp://example.com/car.obj",
            }
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "valid URL")
        self.assertEqual(Post.objects.count(), 0)

    def test_visual_kinds_require_at_least_one_image(self):
        self.client.force_login(self.maya)
        for kind in ("render3d", "render2d", "sketch"):
            with self.subTest(kind=kind):
                response = self.post_create({"kind": kind, "title": f"No image {kind}"})
                self.assertEqual(response.status_code, 200)
                self.assertContains(response, "Please choose at least one image.")
                self.assertEqual(Post.objects.count(), 0)

    def test_visual_kind_with_image_works(self):
        self.client.force_login(self.maya)
        response = self.post_create(
            {
                "kind": "sketch",
                "title": "Marker sketch",
                "images": [make_image("sketch.png")],
            }
        )
        post = Post.objects.get()
        self.assertRedirects(response, reverse("post_detail", args=[post.pk]))
        self.assertEqual(post.kind, "sketch")
        self.assertEqual(post.images.count(), 1)
        detail = self.client.get(reverse("post_detail", args=[post.pk]))
        self.assertContains(detail, "Sketch")
        self.assertContains(detail, post.images.first().image.url)

    def test_article_can_have_optional_cover_image(self):
        self.client.force_login(self.maya)
        response = self.post_create(
            {
                "kind": "article",
                "title": "Covered article",
                "body": "Some **text**",
                "images": [make_image("cover.png")],
            }
        )
        post = Post.objects.get()
        self.assertRedirects(response, reverse("post_detail", args=[post.pk]))
        self.assertEqual(post.images.count(), 1)
        detail = self.client.get(reverse("post_detail", args=[post.pk]))
        self.assertContains(detail, post.images.first().image.url)
        self.assertContains(detail, "<strong>text</strong>")

    def test_irrelevant_fields_are_cleared(self):
        self.client.force_login(self.maya)
        self.post_create(
            {
                "kind": "article",
                "title": "Article only",
                "body": "Content",
                "video_url": "https://example.com/video",
                "external_url": "https://example.com/file",
            }
        )
        post = Post.objects.get()
        self.assertEqual(post.kind, "article")
        self.assertEqual(post.body, "Content")
        self.assertEqual(post.video_url, "")
        self.assertEqual(post.external_url, "")

    def test_create_post_with_own_project_shows_project_badge(self):
        self.client.force_login(self.maya)
        response = self.post_create(
            {
                "kind": "render3d",
                "title": "Project item",
                "project": self.maya_project.pk,
                "images": [make_image()],
            }
        )
        post = Post.objects.get()
        self.assertRedirects(response, reverse("post_detail", args=[post.pk]))
        self.assertEqual(post.project, self.maya_project)

        detail = self.client.get(reverse("post_detail", args=[post.pk]))
        self.assertContains(detail, self.maya_project.title)
        self.assertContains(detail, self.maya_project.get_absolute_url())

        gallery = self.client.get(reverse("gallery"))
        self.assertContains(gallery, self.maya_project.title)
        self.assertContains(gallery, self.maya_project.get_absolute_url())

    def test_cannot_attach_post_to_someone_elses_project(self):
        self.client.force_login(self.maya)
        response = self.post_create(
            {
                "kind": "render3d",
                "title": "Stolen project",
                "project": self.reza_project.pk,
                "images": [make_image()],
            }
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(Post.objects.count(), 0)

    def test_project_add_item_owner_only_and_order(self):
        url = reverse("project_add_item", args=[self.maya_project.slug])
        self.assertEqual(self.client.get(url).status_code, 302)

        self.client.force_login(self.reza)
        self.assertEqual(self.client.get(url).status_code, 403)
        self.assertEqual(
            self.client.post(url, {"kind": "article", "title": "Nope", "body": "x"}).status_code,
            403,
        )
        self.assertEqual(Post.objects.count(), 0)

        self.client.force_login(self.maya)
        page = self.client.get(url)
        self.assertEqual(page.status_code, 200)
        self.assertContains(page, f"Add content to {self.maya_project.title}")
        self.assertNotContains(page, 'name="project"')
        self.assertContains(page, "Add to project")

        response = self.client.post(
            url,
            {
                "kind": "sketch",
                "title": "First item",
                "images": [make_image()],
            },
        )
        self.assertRedirects(response, self.maya_project.get_absolute_url())
        first = Post.objects.get(title="First item")
        self.assertEqual(first.project, self.maya_project)
        self.assertEqual(first.author, self.maya)
        self.assertEqual(first.order_in_project, 0)

        response = self.client.post(
            url,
            {"kind": "article", "title": "Second item", "body": "Read me"},
        )
        self.assertRedirects(response, self.maya_project.get_absolute_url())
        second = Post.objects.get(title="Second item")
        self.assertEqual(second.project, self.maya_project)
        self.assertEqual(second.order_in_project, 1)

        detail = self.client.get(self.maya_project.get_absolute_url())
        content = detail.content.decode()
        self.assertLess(content.index("First item"), content.index("Second item"))

    def test_private_project_add_item_requires_owner(self):
        private = Project.objects.create(
            owner=self.maya, title="Private Work", visibility="private"
        )
        url = reverse("project_add_item", args=[private.slug])
        self.client.force_login(self.reza)
        self.assertEqual(self.client.get(url).status_code, 403)
        self.assertEqual(
            self.client.post(url, {"kind": "article", "title": "X", "body": "x"}).status_code,
            403,
        )


class PostEditDeleteTests(MediaTestCase):
    @classmethod
    def setUpTestData(cls):
        cls.maya = User.objects.create_user("maya", password="design-pass-123")
        cls.reza = User.objects.create_user("reza", password="design-pass-123")
        cls.maya_project = Project.objects.create(owner=cls.maya, title="Maya Project")
        cls.reza_project = Project.objects.create(owner=cls.reza, title="Reza Project")
        cls.post = Post.objects.create(
            author=cls.maya,
            title="Original title",
            description="Original description",
        )
        cls.image = PostImage.objects.create(post=cls.post, image=make_image("first.png"), order=0)
        cls.post.project_file = SimpleUploadedFile("car.blend", b"BLEND")
        cls.post.save()
        cls.private_project = Project.objects.create(
            owner=cls.maya, title="Private Work", visibility="private"
        )
        cls.private_post = Post.objects.create(
            author=cls.maya, project=cls.private_project, title="Private item"
        )

    def test_edit_requires_login(self):
        url = reverse("post_edit", args=[self.post.pk])
        response = self.client.get(url)
        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse("login"), response["Location"])

    def test_edit_owner_only(self):
        url = reverse("post_edit", args=[self.post.pk])
        self.client.force_login(self.reza)
        self.assertEqual(self.client.get(url).status_code, 403)
        response = self.client.post(
            url,
            {"kind": "render3d", "title": "Hacked", "description": ""},
        )
        self.assertEqual(response.status_code, 403)
        self.post.refresh_from_db()
        self.assertEqual(self.post.title, "Original title")

    def test_edit_private_post_non_owner_is_404(self):
        url = reverse("post_edit", args=[self.private_post.pk])
        self.client.force_login(self.reza)
        self.assertEqual(self.client.get(url).status_code, 404)
        self.assertEqual(
            self.client.post(url, {"kind": "article", "title": "Hack", "body": "x"}).status_code,
            404,
        )

    def test_edit_page_renders_existing_images(self):
        self.client.force_login(self.maya)
        response = self.client.get(reverse("post_edit", args=[self.post.pk]))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Edit post")
        self.assertContains(response, "Save changes")
        self.assertContains(response, self.image.image.url)
        self.assertContains(response, "existing-images")

    def test_owner_can_edit_and_add_images(self):
        self.client.force_login(self.maya)
        response = self.client.post(
            reverse("post_edit", args=[self.post.pk]),
            {
                "kind": "render2d",
                "title": "Updated title",
                "description": "Updated description",
                "project": self.maya_project.pk,
                "images": [make_image("second.png")],
            },
        )
        self.assertRedirects(response, reverse("post_detail", args=[self.post.pk]))
        self.post.refresh_from_db()
        self.assertEqual(self.post.title, "Updated title")
        self.assertEqual(self.post.kind, "render2d")
        self.assertEqual(self.post.project, self.maya_project)
        self.assertEqual(self.post.images.count(), 2)
        self.assertEqual(list(self.post.images.values_list("order", flat=True)), [0, 1])
        detail = self.client.get(reverse("post_detail", args=[self.post.pk]))
        self.assertContains(detail, "Updated title")
        self.assertContains(detail, "1 / 2")

    def test_edit_adds_project_file_to_post_with_images_only(self):
        self.client.force_login(self.maya)
        post = Post.objects.create(
            author=self.maya,
            kind=Post.Kind.FILE,
            title="Add blend later",
        )
        PostImage.objects.create(post=post, image=make_image("preview.png"), order=0)
        blend = SimpleUploadedFile("added.blend", b"BLEND-ADDED")
        self.assertLess(blend.size, settings.MAX_PROJECT_FILE_SIZE)

        response = self.client.post(
            reverse("post_edit", args=[post.pk]),
            {
                "kind": Post.Kind.FILE,
                "title": "Add blend later",
                "description": "",
                "project_file": blend,
            },
        )
        self.assertRedirects(response, reverse("post_detail", args=[post.pk]))
        post.refresh_from_db()
        self.assertTrue(post.project_file.name.endswith(".blend"))
        self.assertEqual(post.project_file_name, "added.blend")
        self.assertTrue(post.project_file.storage.exists(post.project_file.name))
        self.assertEqual(post.images.count(), 1)
        detail = self.client.get(reverse("post_detail", args=[post.pk]))
        self.assertContains(detail, "Download Project File")
        self.assertContains(detail, "added.blend")

    def test_edit_visual_keeps_existing_images_without_new_upload(self):
        self.client.force_login(self.maya)
        response = self.client.post(
            reverse("post_edit", args=[self.post.pk]),
            {"kind": "sketch", "title": "Renamed sketch", "description": ""},
        )
        self.assertRedirects(response, reverse("post_detail", args=[self.post.pk]))
        self.post.refresh_from_db()
        self.assertEqual(self.post.kind, "sketch")
        self.assertEqual(self.post.title, "Renamed sketch")
        self.assertEqual(self.post.images.count(), 1)

    def test_edit_kind_to_article_requires_body(self):
        self.client.force_login(self.maya)
        url = reverse("post_edit", args=[self.post.pk])
        response = self.client.post(url, {"kind": "article", "title": "A", "body": ""})
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Please write the article content.")
        self.post.refresh_from_db()
        self.assertEqual(self.post.kind, "render3d")

        response = self.client.post(
            url, {"kind": "article", "title": "A", "body": "## Notes\n\n**Done**"}
        )
        self.assertRedirects(response, reverse("post_detail", args=[self.post.pk]))
        self.post.refresh_from_db()
        self.assertEqual(self.post.kind, "article")
        self.assertEqual(self.post.body, "## Notes\n\n**Done**")
        detail = self.client.get(reverse("post_detail", args=[self.post.pk]))
        self.assertContains(detail, "<h2>Notes</h2>")
        self.assertContains(detail, "<strong>Done</strong>")

    def test_edit_cannot_move_post_to_other_users_project(self):
        self.client.force_login(self.maya)
        url = reverse("post_edit", args=[self.post.pk])
        response = self.client.post(
            url,
            {
                "kind": "render3d",
                "title": "Moved",
                "project": self.reza_project.pk,
            },
        )
        self.assertEqual(response.status_code, 200)
        self.post.refresh_from_db()
        self.assertEqual(self.post.title, "Original title")
        self.assertIsNone(self.post.project)

    def test_detail_shows_owner_controls_only_to_owner(self):
        url = reverse("post_detail", args=[self.post.pk])
        anon = self.client.get(url)
        self.assertNotContains(anon, reverse("post_edit", args=[self.post.pk]))
        self.assertNotContains(anon, reverse("post_delete", args=[self.post.pk]))

        self.client.force_login(self.reza)
        other = self.client.get(url)
        self.assertNotContains(other, reverse("post_edit", args=[self.post.pk]))
        self.assertNotContains(other, reverse("post_delete", args=[self.post.pk]))

        self.client.force_login(self.maya)
        owner = self.client.get(url)
        self.assertContains(owner, reverse("post_edit", args=[self.post.pk]))
        self.assertContains(owner, reverse("post_delete", args=[self.post.pk]))

    def test_delete_requires_login(self):
        url = reverse("post_delete", args=[self.post.pk])
        response = self.client.get(url)
        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse("login"), response["Location"])

    def test_delete_owner_only(self):
        url = reverse("post_delete", args=[self.post.pk])
        self.client.force_login(self.reza)
        self.assertEqual(self.client.get(url).status_code, 403)
        self.assertEqual(self.client.post(url).status_code, 403)
        self.assertTrue(Post.objects.filter(pk=self.post.pk).exists())

    def test_delete_private_post_non_owner_is_404(self):
        self.client.force_login(self.reza)
        response = self.client.post(reverse("post_delete", args=[self.private_post.pk]))
        self.assertEqual(response.status_code, 404)
        self.assertTrue(Post.objects.filter(pk=self.private_post.pk).exists())

    def test_edit_replacing_and_clearing_project_file_updates_name_and_storage(self):
        self.client.force_login(self.maya)
        post = Post.objects.create(
            author=self.maya,
            kind=Post.Kind.FILE,
            title="File edits",
            project_file=SimpleUploadedFile("old.blend", b"OLD-BLEND"),
        )
        storage = post.project_file.storage
        old_stored_name = post.project_file.name
        self.assertEqual(post.project_file_name, "old.blend")
        self.assertTrue(storage.exists(old_stored_name))

        url = reverse("post_edit", args=[post.pk])
        response = self.client.post(
            url,
            {
                "kind": Post.Kind.FILE,
                "title": "File edits",
                "description": "",
                "project_file": SimpleUploadedFile("new model.glb", b"NEW-GLB"),
            },
        )
        self.assertRedirects(response, reverse("post_detail", args=[post.pk]))
        post.refresh_from_db()
        self.assertEqual(post.project_file_name, "new model.glb")
        self.assertTrue(post.project_file.name.endswith(".glb"))
        self.assertFalse(storage.exists(old_stored_name))
        new_stored_name = post.project_file.name
        self.assertTrue(storage.exists(new_stored_name))
        detail = self.client.get(reverse("post_detail", args=[post.pk]))
        self.assertContains(detail, "new model.glb")
        self.assertContains(detail, "Download Project File")

        response = self.client.post(
            url,
            {
                "kind": Post.Kind.FILE,
                "title": "File edits",
                "description": "",
                "external_url": "https://example.com/model.glb",
                "project_file-clear": "on",
            },
        )
        self.assertRedirects(response, reverse("post_detail", args=[post.pk]))
        post.refresh_from_db()
        self.assertFalse(post.project_file)
        self.assertEqual(post.project_file_original_name, "")
        self.assertEqual(post.project_file_name, "")
        self.assertFalse(storage.exists(new_stored_name))
        detail = self.client.get(reverse("post_detail", args=[post.pk]))
        self.assertContains(detail, "Open external file")
        self.assertNotContains(detail, "Download Project File")

    def test_delete_removes_files_likes_and_comments(self):
        # Use a dedicated post so deleting files does not affect shared
        # class-level fixtures used by other tests (DB rolls back, media
        # files on disk do not).
        post = Post.objects.create(author=self.maya, title="Delete me")
        image = PostImage.objects.create(post=post, image=make_image("delete.png"), order=0)
        post.project_file = SimpleUploadedFile("delete.blend", b"DELETE-DATA")
        post.save()
        Like.objects.create(user=self.reza, post=post)
        Comment.objects.create(post=post, author=self.reza, body="Nice")
        image_name = image.image.name
        file_name = post.project_file.name
        storage = image.image.storage

        self.client.force_login(self.maya)
        url = reverse("post_delete", args=[post.pk])
        confirm = self.client.get(url)
        self.assertContains(confirm, "Yes, delete post")
        self.assertContains(confirm, "Delete me")

        response = self.client.post(url)
        self.assertRedirects(response, reverse("profile", args=["maya"]))
        self.assertFalse(Post.objects.filter(pk=post.pk).exists())
        self.assertEqual(Like.objects.filter(post_id=post.pk).count(), 0)
        self.assertEqual(Comment.objects.filter(post_id=post.pk).count(), 0)
        self.assertFalse(storage.exists(image_name))
        self.assertFalse(storage.exists(file_name))


class PrivateProjectVisibilityTests(MediaTestCase):
    @classmethod
    def setUpTestData(cls):
        cls.maya = User.objects.create_user("maya", password="design-pass-123")
        cls.reza = User.objects.create_user("reza", password="design-pass-123")
        cls.public_project = Project.objects.create(
            owner=cls.maya, title="Public Project", visibility="public"
        )
        cls.private_project = Project.objects.create(
            owner=cls.maya, title="Private Project", visibility="private"
        )
        cls.public_post = Post.objects.create(
            author=cls.maya, project=cls.public_project, title="Public project item"
        )
        cls.private_post = Post.objects.create(
            author=cls.maya, project=cls.private_project, title="Secret project item"
        )
        cls.private_post.project_file = SimpleUploadedFile("secret.blend", b"SECRET")
        cls.private_post.save()
        cls.standalone = Post.objects.create(author=cls.maya, title="Standalone design")
        Follow.objects.create(follower=cls.reza, following=cls.maya)

    def test_private_item_hidden_from_gallery_for_others(self):
        for user in (None, self.reza):
            if user:
                self.client.force_login(user)
            else:
                self.client.logout()
            with self.subTest(user=user):
                response = self.client.get(reverse("gallery"))
                self.assertContains(response, "Public project item")
                self.assertContains(response, "Standalone design")
                self.assertNotContains(response, "Secret project item")

    def test_owner_sees_own_private_item_in_gallery(self):
        self.client.force_login(self.maya)
        response = self.client.get(reverse("gallery"))
        self.assertContains(response, "Secret project item")
        self.assertContains(response, "Private Project")

    def test_private_item_hidden_from_following_feed_for_others(self):
        self.client.force_login(self.reza)
        response = self.client.get(reverse("gallery") + "?feed=following")
        self.assertContains(response, "Public project item")
        self.assertNotContains(response, "Secret project item")

    def test_private_item_hidden_from_other_profiles_only(self):
        other = self.client.get(reverse("profile", args=["maya"]))
        self.assertContains(other, "Public project item")
        self.assertNotContains(other, "Secret project item")

        self.client.force_login(self.maya)
        owner = self.client.get(reverse("profile", args=["maya"]))
        self.assertContains(owner, "Secret project item")

    def test_private_item_detail_hidden_from_others(self):
        url = reverse("post_detail", args=[self.private_post.pk])
        self.assertEqual(self.client.get(url).status_code, 404)
        self.client.force_login(self.reza)
        self.assertEqual(self.client.get(url).status_code, 404)
        self.client.force_login(self.maya)
        self.assertEqual(self.client.get(url).status_code, 200)

    def test_private_item_download_hidden_from_others(self):
        url = reverse("post_download", args=[self.private_post.pk])
        self.assertEqual(self.client.get(url).status_code, 404)
        self.client.force_login(self.reza)
        self.assertEqual(self.client.get(url).status_code, 404)
        self.client.force_login(self.maya)
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(b"".join(response.streaming_content), b"SECRET")

    def test_private_item_like_and_comment_hidden_from_others(self):
        self.client.force_login(self.reza)
        like_response = self.client.post(reverse("post_like", args=[self.private_post.pk]))
        self.assertEqual(like_response.status_code, 404)
        comment_response = self.client.post(
            reverse("comment_create", args=[self.private_post.pk]), {"body": "Sneaky"}
        )
        self.assertEqual(comment_response.status_code, 404)
        self.assertEqual(Like.objects.count(), 0)
        self.assertEqual(Comment.objects.count(), 0)

    def test_private_cover_requires_visibility_and_templates_use_protected_url(self):
        private_image = PostImage.objects.create(
            post=self.private_post,
            image=make_image("private-cover.png"),
            order=0,
        )
        public_image = PostImage.objects.create(
            post=self.public_post,
            image=make_image("public-cover.png"),
            order=0,
        )
        cover_url = reverse("post_cover", args=[self.private_post.pk])

        self.assertEqual(self.client.get(cover_url).status_code, 404)
        self.client.force_login(self.reza)
        self.assertEqual(self.client.get(cover_url).status_code, 404)

        self.client.force_login(self.maya)
        response = self.client.get(cover_url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Cache-Control"], "private, no-store")
        with default_storage.open(private_image.image.name, "rb") as stored:
            expected = stored.read()
        self.assertEqual(b"".join(response.streaming_content), expected)

        gallery = self.client.get(reverse("gallery"))
        self.assertContains(gallery, cover_url)
        self.assertNotContains(gallery, private_image.image.url)
        self.assertContains(gallery, public_image.image.url)

        profile = self.client.get(reverse("profile", args=["maya"]))
        self.assertContains(profile, cover_url)
        self.assertNotContains(profile, private_image.image.url)

        projects = self.client.get(reverse("project_list"))
        self.assertContains(projects, cover_url)
        self.assertNotContains(projects, private_image.image.url)

        gallery_3d = self.client.get(reverse("gallery_3d"))
        self.assertContains(gallery_3d, cover_url)
        self.assertNotContains(gallery_3d, private_image.image.url)

        self.assertEqual(
            self.client.get(reverse("post_cover", args=[self.standalone.pk])).status_code,
            404,
        )

        self.client.logout()
        public_cover = self.client.get(
            reverse("post_cover", args=[self.public_post.pk])
        )
        self.assertEqual(public_cover.status_code, 200)
        self.assertEqual(self.client.get(cover_url).status_code, 404)
        self.assertEqual(self.client.post(cover_url).status_code, 405)


class GallerySearchFilterTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.maya = User.objects.create_user("maya", password="design-pass-123")
        cls.maya.profile.display_name = "Maya Designs"
        cls.maya.profile.save()
        cls.reza = User.objects.create_user("reza", password="design-pass-123")
        cls.reza.profile.display_name = "Reza K."
        cls.reza.profile.save()

        cls.project = Project.objects.create(owner=cls.maya, title="Le Mans Aero")
        cls.post_3d = Post.objects.create(
            author=cls.maya,
            kind="render3d",
            title="Le Mans clay render",
            description="Blender lighting study",
            project=cls.project,
        )
        cls.post_2d = Post.objects.create(
            author=cls.maya,
            kind="render2d",
            title="Interior sketch",
            description="Cockpit ergonomics",
        )
        cls.article = Post.objects.create(
            author=cls.maya,
            kind="article",
            title="Aero process article",
            body="Downforce and CFD notes.",
        )
        cls.video = Post.objects.create(
            author=cls.reza,
            kind="video",
            title="Reza modeling timelapse",
            video_url="https://www.youtube.com/watch?v=abc",
        )
        cls.file_post = Post.objects.create(
            author=cls.reza,
            kind="file",
            title="Reza 3D model",
            external_url="https://example.com/model",
        )

        cls.private_project = Project.objects.create(
            owner=cls.maya, title="Secret Aero", visibility="private"
        )
        cls.secret = Post.objects.create(
            author=cls.maya,
            project=cls.private_project,
            kind="render3d",
            title="Secret hypercar",
            description="Blender hidden notes",
        )

    def gallery_get(self, params=None):
        return self.client.get(reverse("gallery"), params or {})

    def test_gallery_renders_search_and_kind_filters(self):
        response = self.gallery_get()
        self.assertContains(response, 'id="gallery-q"')
        self.assertContains(response, 'name="q"')
        self.assertContains(response, reverse("gallery") + "?kind=render3d")
        self.assertContains(response, reverse("gallery") + "?kind=video")
        self.assertContains(response, "3D Render")
        self.assertContains(response, "3D File")
        self.assertContains(response, "All")

    def test_search_by_title_description_body_author_and_project(self):
        cases = [
            ("Le Mans clay", "Le Mans clay render"),
            ("Blender lighting", "Le Mans clay render"),
            ("CFD", "Aero process article"),
            ("Reza K.", "Reza 3D model"),
            ("Le Mans Aero", "Le Mans clay render"),
        ]
        for query, expected in cases:
            with self.subTest(query=query):
                response = self.gallery_get({"q": query})
                self.assertEqual(response.status_code, 200)
                self.assertContains(response, expected)
                self.assertGreaterEqual(response.context["total_posts"], 1)

        by_author = self.gallery_get({"q": "Reza K."})
        self.assertEqual(by_author.context["total_posts"], 2)
        self.assertContains(by_author, "Reza modeling timelapse")
        self.assertNotContains(by_author, "Le Mans clay render")

    def test_search_is_case_insensitive_and_query_persists_in_form(self):
        response = self.gallery_get({"q": "le mans CLAY"})
        self.assertContains(response, "Le Mans clay render")
        self.assertContains(response, 'value="le mans CLAY"')
        self.assertEqual(response.context["search_query"], "le mans CLAY")

    def test_kind_filter_each_kind(self):
        cases = [
            ("render2d", "Interior sketch", "Le Mans clay render"),
            ("article", "Aero process article", "Interior sketch"),
            ("video", "Reza modeling timelapse", "Aero process article"),
            ("file", "Reza 3D model", "Reza modeling timelapse"),
        ]
        for kind, expected, absent in cases:
            with self.subTest(kind=kind):
                response = self.gallery_get({"kind": kind})
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.context["selected_kind"], kind)
                self.assertEqual(response.context["total_posts"], 1)
                self.assertContains(response, expected)
                self.assertNotContains(response, absent)

    def test_unknown_kind_is_ignored(self):
        response = self.gallery_get({"kind": "not-a-kind"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["selected_kind"], "")
        self.assertEqual(response.context["total_posts"], 5)
        self.assertFalse(response.context["is_filtered"])

    def test_combined_search_and_kind_filter(self):
        response = self.gallery_get({"q": "Aero", "kind": "article"})
        self.assertEqual(response.context["total_posts"], 1)
        self.assertContains(response, "Aero process article")
        self.assertNotContains(response, "Le Mans clay render")

        none = self.gallery_get({"q": "Le Mans clay", "kind": "article"})
        self.assertEqual(none.context["total_posts"], 0)
        self.assertContains(none, "No results found")
        self.assertContains(none, "Clear filters")

    def test_empty_search_result_state(self):
        response = self.gallery_get({"q": "nonexistent zzz"})
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "No results found")
        self.assertContains(response, "Clear filters")
        self.assertNotContains(response, "The gallery is empty for now")
        self.assertNotContains(response, "Your following feed is quiet")

    def test_private_project_items_never_appear_in_search_for_others(self):
        anon = self.gallery_get({"q": "Secret"})
        self.assertEqual(anon.context["total_posts"], 0)
        self.assertContains(anon, "No results found")
        self.assertNotContains(anon, "Secret hypercar")

        self.client.force_login(self.reza)
        other = self.gallery_get({"q": "Blender hidden"})
        self.assertEqual(other.context["total_posts"], 0)
        self.assertNotContains(other, "Secret hypercar")
        other_kind = self.gallery_get({"kind": "render3d"})
        self.assertNotContains(other_kind, "Secret hypercar")
        self.assertEqual(other_kind.context["total_posts"], 1)

        self.client.force_login(self.maya)
        owner = self.gallery_get({"q": "Secret"})
        self.assertEqual(owner.context["total_posts"], 1)
        self.assertContains(owner, "Secret hypercar")
        owner_kind = self.gallery_get({"kind": "render3d"})
        self.assertEqual(owner_kind.context["total_posts"], 2)

    def test_following_feed_combines_with_search_and_kind(self):
        Follow.objects.create(follower=self.reza, following=self.maya)
        self.client.force_login(self.reza)

        searched = self.gallery_get({"feed": "following", "q": "Le Mans"})
        self.assertEqual(searched.context["current_feed"], "following")
        self.assertEqual(searched.context["total_posts"], 1)
        self.assertContains(searched, "Le Mans clay render")
        self.assertNotContains(searched, "Reza modeling timelapse")
        self.assertContains(searched, 'name="feed" value="following"')

        filtered = self.gallery_get({"feed": "following", "kind": "video"})
        self.assertEqual(filtered.context["total_posts"], 1)
        self.assertContains(filtered, "Reza modeling timelapse")
        self.assertNotContains(filtered, "Le Mans clay render")
        self.assertNotContains(filtered, "Secret hypercar")

    def test_search_query_is_escaped_in_html(self):
        response = self.gallery_get({"q": "<script>alert(1)</script>"})
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "&lt;script&gt;alert(1)&lt;/script&gt;")
        self.assertNotContains(response, "<script>alert(1)</script>")

    def test_pagination_preserves_search_and_kind(self):
        for index in range(13):
            Post.objects.create(
                author=self.maya,
                kind="sketch",
                title=f"Batch aero test {index}",
            )
        response = self.gallery_get({"q": "Batch aero", "kind": "sketch"})
        self.assertEqual(response.context["total_posts"], 13)
        self.assertContains(response, "Batch aero test")
        self.assertContains(
            response, 'href="?q=Batch+aero&amp;kind=sketch&amp;page=2"'
        )

        page_two = self.gallery_get(
            {"q": "Batch aero", "kind": "sketch", "page": "2"}
        )
        self.assertEqual(page_two.context["total_posts"], 13)
        self.assertEqual(len(page_two.context["page_obj"]), 1)
        self.assertContains(page_two, 'href="?q=Batch+aero&amp;kind=sketch&amp;page=1"')


class GallerySortTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.maya = User.objects.create_user("maya", password="design-pass-123")
        cls.reza = User.objects.create_user("reza", password="design-pass-123")
        cls.sara = User.objects.create_user("sara", password="design-pass-123")
        now = timezone.now()
        cls.old_sketch = Post.objects.create(
            author=cls.reza, kind="sketch", title="Old popular sketch"
        )
        cls.middle_render = Post.objects.create(
            author=cls.maya, kind="render3d", title="Middle render"
        )
        cls.new_article = Post.objects.create(
            author=cls.maya,
            kind="article",
            title="New quiet article",
            body="Aero study",
        )
        Post.objects.filter(pk=cls.old_sketch.pk).update(
            created_at=now - timedelta(days=3)
        )
        Post.objects.filter(pk=cls.middle_render.pk).update(
            created_at=now - timedelta(days=2)
        )
        Post.objects.filter(pk=cls.new_article.pk).update(
            created_at=now - timedelta(days=1)
        )
        # Old sketch: 1 like, middle render: 3 likes, new article: 2 likes.
        Like.objects.create(user=cls.maya, post=cls.old_sketch)
        for user in (cls.maya, cls.reza, cls.sara):
            Like.objects.create(user=user, post=cls.middle_render)
        for user in (cls.maya, cls.reza):
            Like.objects.create(user=user, post=cls.new_article)

    def setUp(self):
        cache.clear()

    def test_sort_newest_oldest_and_most_liked(self):
        newest = self.client.get(reverse("gallery"))
        self.assertEqual(newest.context["selected_sort"], "newest")
        self.assertEqual(
            [post.title for post in newest.context["page_obj"]],
            ["New quiet article", "Middle render", "Old popular sketch"],
        )
        self.assertContains(newest, "Newest")
        self.assertContains(newest, "Oldest")
        self.assertContains(newest, "Most liked")
        self.assertContains(newest, "sort=oldest")
        self.assertContains(newest, "sort=liked")

        oldest = self.client.get(reverse("gallery"), {"sort": "oldest"})
        self.assertEqual(oldest.context["selected_sort"], "oldest")
        self.assertEqual(
            [post.title for post in oldest.context["page_obj"]],
            ["Old popular sketch", "Middle render", "New quiet article"],
        )

        liked = self.client.get(reverse("gallery"), {"sort": "liked"})
        self.assertEqual(liked.context["selected_sort"], "liked")
        self.assertEqual(
            [post.title for post in liked.context["page_obj"]],
            ["Middle render", "New quiet article", "Old popular sketch"],
        )

        for alias in ("most_liked", "most-liked", "popular"):
            with self.subTest(alias=alias):
                response = self.client.get(reverse("gallery"), {"sort": alias})
                self.assertEqual(response.context["selected_sort"], "liked")

        oldest_alias = self.client.get(reverse("gallery"), {"sort": "OLDEST"})
        self.assertEqual(oldest_alias.context["selected_sort"], "oldest")

        invalid = self.client.get(reverse("gallery"), {"sort": "banana"})
        self.assertEqual(invalid.context["selected_sort"], "newest")
        self.assertEqual(
            [post.title for post in invalid.context["page_obj"]],
            ["New quiet article", "Middle render", "Old popular sketch"],
        )

    def test_sort_combines_with_following_feed_kind_and_search(self):
        Follow.objects.create(follower=self.maya, following=self.reza)
        older_article = Post.objects.create(
            author=self.reza,
            kind="article",
            title="Aero article old",
            body="Searchable aero notes",
        )
        newer_article = Post.objects.create(
            author=self.reza,
            kind="article",
            title="Aero article new",
            body="Searchable aero notes",
        )
        now = timezone.now()
        Post.objects.filter(pk=older_article.pk).update(
            created_at=now - timedelta(days=10)
        )
        Post.objects.filter(pk=newer_article.pk).update(
            created_at=now - timedelta(hours=1)
        )
        Like.objects.create(user=self.maya, post=older_article)

        self.client.force_login(self.maya)
        oldest = self.client.get(
            reverse("gallery"),
            {
                "feed": "following",
                "kind": "article",
                "q": "Aero article",
                "sort": "oldest",
            },
        )
        self.assertEqual(oldest.context["current_feed"], "following")
        self.assertEqual(oldest.context["selected_kind"], "article")
        self.assertEqual(oldest.context["selected_sort"], "oldest")
        self.assertEqual(oldest.context["search_query"], "Aero article")
        self.assertEqual(oldest.context["total_posts"], 2)
        self.assertEqual(
            [post.title for post in oldest.context["page_obj"]],
            ["Aero article old", "Aero article new"],
        )
        self.assertContains(oldest, 'name="feed" value="following"')
        self.assertContains(oldest, 'name="kind" value="article"')
        self.assertContains(oldest, 'name="sort" value="oldest"')

        liked = self.client.get(
            reverse("gallery"),
            {
                "feed": "following",
                "kind": "article",
                "q": "Aero article",
                "sort": "liked",
            },
        )
        self.assertEqual(liked.context["selected_sort"], "liked")
        self.assertEqual(
            [post.title for post in liked.context["page_obj"]],
            ["Aero article old", "Aero article new"],
        )
        self.assertNotContains(liked, "New quiet article")

    def test_sort_and_filters_are_preserved_in_pagination_links(self):
        now = timezone.now()
        for index in range(13):
            post = Post.objects.create(
                author=self.maya,
                kind="sketch",
                title=f"Sorted batch {index}",
            )
            Post.objects.filter(pk=post.pk).update(
                created_at=now - timedelta(minutes=index + 1)
            )
        response = self.client.get(
            reverse("gallery"),
            {"q": "Sorted batch", "kind": "sketch", "sort": "oldest"},
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["total_posts"], 13)
        self.assertEqual(response.context["selected_sort"], "oldest")
        self.assertContains(
            response,
            'href="?q=Sorted+batch&amp;kind=sketch&amp;sort=oldest&amp;page=2"',
        )
        self.assertContains(
            response,
            'href="/gallery/?q=Sorted+batch&amp;kind=sketch&amp;sort=liked"',
        )

        page_two = self.client.get(
            reverse("gallery"),
            {
                "q": "Sorted batch",
                "kind": "sketch",
                "sort": "oldest",
                "page": "2",
            },
        )
        self.assertEqual(page_two.context["total_posts"], 13)
        self.assertEqual(len(page_two.context["page_obj"]), 1)
        self.assertEqual(page_two.context["page_obj"][0].title, "Sorted batch 0")
        self.assertContains(
            page_two,
            'href="?q=Sorted+batch&amp;kind=sketch&amp;sort=oldest&amp;page=1"',
        )

    def test_drafts_stay_hidden_from_sorted_gallery_and_search(self):
        draft = Post.objects.create(
            author=self.maya,
            kind="sketch",
            title="Sorted secret draft",
            is_draft=True,
        )
        for user in (self.maya, self.reza, self.sara):
            Like.objects.create(user=user, post=draft)

        for sort in ("newest", "oldest", "liked"):
            with self.subTest(sort=sort, viewer="anonymous"):
                response = self.client.get(reverse("gallery"), {"sort": sort})
                self.assertNotContains(response, "Sorted secret draft")
                searched = self.client.get(
                    reverse("gallery"),
                    {"q": "Sorted secret", "sort": sort},
                )
                self.assertEqual(searched.context["total_posts"], 0)
                self.assertNotContains(searched, "Sorted secret draft")

        self.client.force_login(self.reza)
        other = self.client.get(
            reverse("gallery"), {"q": "Sorted secret", "sort": "liked"}
        )
        self.assertEqual(other.context["total_posts"], 0)
        self.assertNotContains(other, "Sorted secret draft")

        self.client.force_login(self.maya)
        owner = self.client.get(
            reverse("gallery"), {"q": "Sorted secret", "sort": "liked"}
        )
        self.assertEqual(owner.context["total_posts"], 1)
        self.assertContains(owner, "Sorted secret draft")
        self.assertContains(owner, "badge-draft")


class ModelViewerTests(MediaTestCase):
    @classmethod
    def setUpTestData(cls):
        cls.maya = User.objects.create_user("maya", password="design-pass-123")
        cls.reza = User.objects.create_user("reza", password="design-pass-123")

        cls.glb = Post.objects.create(
            author=cls.maya,
            kind="file",
            title="GLB concept car",
            project_file=SimpleUploadedFile("car.glb", b"glTF-GLB-BYTES"),
        )
        cls.gltf = Post.objects.create(
            author=cls.maya,
            kind="file",
            title="GLTF concept car",
            project_file=SimpleUploadedFile(
                "car.gltf", b'{"asset":{"version":"2.0"}}'
            ),
        )
        cls.blend = Post.objects.create(
            author=cls.maya,
            kind="file",
            title="Blend source file",
            project_file=SimpleUploadedFile("car.blend", b"BLEND-DATA"),
        )
        cls.no_file = Post.objects.create(
            author=cls.maya, kind="article", title="Text only", body="Hello"
        )

        cls.private_project = Project.objects.create(
            owner=cls.maya, title="Secret Model Project", visibility="private"
        )
        cls.private_glb = Post.objects.create(
            author=cls.maya,
            kind="file",
            title="Private GLB",
            project=cls.private_project,
            project_file=SimpleUploadedFile("secret.glb", b"SECRET-GLB"),
        )

    def test_detail_shows_lazy_viewer_for_glb_and_gltf_only(self):
        for post in (self.glb, self.gltf):
            with self.subTest(post=post.title):
                response = self.client.get(reverse("post_detail", args=[post.pk]))
                self.assertEqual(response.status_code, 200)
                self.assertContains(response, "data-model-viewer")
                self.assertContains(
                    response, f'data-model-url="{reverse("post_model", args=[post.pk])}"'
                )
                self.assertContains(response, "View in 3D")
                self.assertContains(response, "js/model-viewer.js")
                self.assertContains(response, "three.module.min.js")
                self.assertContains(response, "importmap")

        for post in (self.blend, self.no_file):
            with self.subTest(post=post.title):
                response = self.client.get(reverse("post_detail", args=[post.pk]))
                self.assertEqual(response.status_code, 200)
                self.assertNotContains(response, "data-model-viewer")
                self.assertNotContains(response, "js/model-viewer.js")
                self.assertNotContains(response, "importmap")

    def test_model_endpoint_serves_inline_glb_and_gltf(self):
        cases = (
            (self.glb, "model/gltf-binary", b"glTF-GLB-BYTES"),
            (self.gltf, "model/gltf+json", b'{"asset":{"version":"2.0"}}'),
        )
        for post, content_type, payload in cases:
            with self.subTest(post=post.title):
                response = self.client.get(reverse("post_model", args=[post.pk]))
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response["Content-Type"], content_type)
                self.assertNotIn("attachment", response["Content-Disposition"])
                self.assertEqual(b"".join(response.streaming_content), payload)

    def test_non_model_and_missing_files_are_404(self):
        self.assertEqual(
            self.client.get(reverse("post_model", args=[self.blend.pk])).status_code,
            404,
        )
        self.assertEqual(
            self.client.get(reverse("post_model", args=[self.no_file.pk])).status_code,
            404,
        )

    def test_model_endpoint_only_allows_get(self):
        response = self.client.post(reverse("post_model", args=[self.glb.pk]))
        self.assertEqual(response.status_code, 405)

    def test_private_project_model_is_hidden_from_non_owners(self):
        url = reverse("post_model", args=[self.private_glb.pk])
        self.assertEqual(self.client.get(url).status_code, 404)

        self.client.force_login(self.reza)
        self.assertEqual(self.client.get(url).status_code, 404)

        self.client.force_login(self.maya)
        owner_response = self.client.get(url)
        self.assertEqual(owner_response.status_code, 200)
        self.assertEqual(
            b"".join(owner_response.streaming_content), b"SECRET-GLB"
        )

        detail = self.client.get(reverse("post_detail", args=[self.private_glb.pk]))
        self.assertEqual(detail.status_code, 200)
        self.assertContains(detail, "data-model-viewer")


class Gallery3DTests(MediaTestCase):
    @classmethod
    def setUpTestData(cls):
        cls.maya = User.objects.create_user("maya", password="design-pass-123")
        cls.maya.profile.display_name = "Maya Designs"
        cls.maya.profile.save()
        cls.reza = User.objects.create_user("reza", password="design-pass-123")

        cls.render = Post.objects.create(
            author=cls.maya, kind="render3d", title="Le Mans clay render"
        )
        PostImage.objects.create(
            post=cls.render, image=make_image("lemans.png"), order=0
        )
        cls.sketch = Post.objects.create(
            author=cls.maya, kind="render2d", title="Interior sketch"
        )
        PostImage.objects.create(
            post=cls.sketch, image=make_image("interior.png", (255, 160, 90)), order=0
        )
        cls.article_cover = Post.objects.create(
            author=cls.maya,
            kind="article",
            title="Covered article",
            body="## Aero\n\nNotes.",
        )
        PostImage.objects.create(
            post=cls.article_cover,
            image=make_image("article-cover.png", (90, 220, 180)),
            order=0,
        )
        cls.no_image = Post.objects.create(
            author=cls.maya,
            kind="article",
            title="Article without a cover",
            body="No image here.",
        )

        cls.private_project = Project.objects.create(
            owner=cls.maya, title="Secret 3D Project", visibility="private"
        )
        cls.private_render = Post.objects.create(
            author=cls.maya,
            kind="render3d",
            title="Secret covered render",
            project=cls.private_project,
            description="Hidden from 3D gallery for others.",
        )
        PostImage.objects.create(
            post=cls.private_render,
            image=make_image("secret.png", (255, 80, 120)),
            order=0,
        )

    def test_gallery_3d_renders_cylindrical_default_with_classic_fallback(self):
        response = self.client.get(reverse("gallery_3d"))
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "posts/gallery_3d.html")
        self.assertEqual(response.context["mode"], "cylindrical")
        self.assertEqual(response.context["total_posts"], 3)

        self.assertContains(response, 'data-gallery-3d')
        self.assertContains(response, 'data-mode="cylindrical"')
        self.assertContains(response, 'data-gallery3d-fallback')
        self.assertContains(response, "js/gallery3d.js")
        self.assertContains(response, "three.module.min.js")
        self.assertContains(response, "Classic gallery")
        self.assertContains(response, "Cylindrical")
        self.assertContains(response, "Spherical")
        self.assertContains(response, "Simple cards")
        self.assertContains(response, "Try 3D anyway")
        self.assertContains(response, "showing classic cards below")

        for title in ("Le Mans clay render", "Interior sketch", "Covered article"):
            self.assertContains(response, title)
        self.assertNotContains(response, "Article without a cover")
        self.assertNotContains(response, "Secret covered render")
        self.assertContains(response, "data-image-url=")

    def test_gallery_3d_mode_switching_and_classic_redirect(self):
        spherical = self.client.get(reverse("gallery_3d"), {"mode": "spherical"})
        self.assertEqual(spherical.status_code, 200)
        self.assertEqual(spherical.context["mode"], "spherical")
        self.assertContains(spherical, 'data-mode="spherical"')
        self.assertContains(spherical, 'href="/gallery-3d/?mode=cylindrical"')
        self.assertContains(spherical, 'href="/gallery-3d/?mode=spherical"')

        classic = self.client.get(reverse("gallery_3d"), {"mode": "classic"})
        self.assertRedirects(classic, reverse("gallery"))

        invalid = self.client.get(reverse("gallery_3d"), {"mode": "banana"})
        self.assertEqual(invalid.status_code, 200)
        self.assertEqual(invalid.context["mode"], "cylindrical")

    def test_private_project_images_are_visible_only_to_owner(self):
        url = reverse("gallery_3d")
        anon = self.client.get(url)
        self.assertNotContains(anon, "Secret covered render")
        self.assertEqual(anon.context["total_posts"], 3)

        self.client.force_login(self.reza)
        other = self.client.get(url)
        self.assertNotContains(other, "Secret covered render")
        self.assertEqual(other.context["total_posts"], 3)

        self.client.force_login(self.maya)
        owner = self.client.get(url)
        self.assertContains(owner, "Secret covered render")
        self.assertEqual(owner.context["total_posts"], 4)

    def test_classic_gallery_links_to_3d_page(self):
        classic = self.client.get(reverse("gallery"))
        self.assertContains(classic, reverse("gallery_3d"))
        self.assertContains(classic, "3D Gallery")

    def test_landing_car_background_is_optional_and_only_on_gallery(self):
        gallery = self.client.get(reverse("gallery"))
        self.assertContains(gallery, "data-car-bg")
        self.assertContains(gallery, "data-car-bg-toggle")
        self.assertContains(gallery, "data-car-bg-canvas")
        self.assertContains(gallery, "js/car-background.js")
        self.assertContains(gallery, "three.module.min.js")
        self.assertContains(gallery, 'aria-pressed="false"')

        detail = self.client.get(reverse("post_detail", args=[self.render.pk]))
        self.assertNotContains(detail, "data-car-bg")
        self.assertNotContains(detail, "js/car-background.js")

        profile = self.client.get(reverse("profile", args=[self.maya.username]))
        self.assertNotContains(profile, "data-car-bg")
        self.assertNotContains(profile, "js/car-background.js")

    def test_empty_gallery_3d_state(self):
        # The 3D gallery is a public view, so clear the shared fixture posts
        # inside this test transaction to check the empty state.
        PostImage.objects.all().delete()
        Post.objects.all().delete()
        sara = User.objects.create_user("sara", password="design-pass-123")
        self.client.force_login(sara)
        response = self.client.get(reverse("gallery_3d"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["total_posts"], 0)
        self.assertContains(response, "No designs with images yet")
        self.assertContains(response, "Upload a design")

    def test_gallery_3d_pagination_preserves_mode(self):
        for index in range(13):
            post = Post.objects.create(
                author=self.maya,
                kind="render3d",
                title=f"Extra 3D design {index}",
            )
            PostImage.objects.create(
                post=post,
                image=make_image(f"extra-{index}.png", (100, 100 + index * 5, 220)),
                order=0,
            )
        response = self.client.get(reverse("gallery_3d"), {"mode": "spherical"})
        self.assertEqual(response.context["total_posts"], 16)
        self.assertContains(response, 'href="?mode=spherical&amp;page=2"')

        page_two = self.client.get(
            reverse("gallery_3d"), {"mode": "spherical", "page": "2"}
        )
        self.assertEqual(len(page_two.context["page_obj"]), 4)
        self.assertContains(page_two, 'href="?mode=spherical&amp;page=1"')


class StaticThreeAssetsTests(SimpleTestCase):
    def test_self_hosted_three_assets_and_entry_scripts_exist(self):
        assets = (
            "js/vendor/three/LICENSE",
            "js/vendor/three/three.module.min.js",
            "js/vendor/three/loaders/GLTFLoader.js",
            "js/vendor/three/utils/BufferGeometryUtils.js",
            "js/model-viewer.js",
            "js/model-viewer-runtime.js",
            "js/gallery3d.js",
            "js/gallery3d-runtime.js",
            "js/car-background.js",
            "js/car-background-runtime.js",
        )
        for asset in assets:
            with self.subTest(asset=asset):
                found = finders.find(asset)
                self.assertIsNotNone(found)
                self.assertTrue(Path(found).is_file())

    def test_project_templates_and_js_do_not_reference_external_cdns(self):
        base = Path(settings.BASE_DIR)
        files = list((base / "templates").rglob("*.html"))
        js_root = base / "static" / "js"
        files += [
            path
            for path in js_root.rglob("*.js")
            if "vendor" not in path.parts
        ]
        forbidden = (
            "cdn.jsdelivr",
            "unpkg.com",
            "cdnjs.cloudflare",
            "threejs.org",
            "googleapis.com",
            "gstatic.com",
        )
        for path in files:
            text = path.read_text(encoding="utf-8").lower()
            for marker in forbidden:
                with self.subTest(path=str(path.relative_to(base)), marker=marker):
                    self.assertNotIn(marker, text)

class GalleryCachingTests(MediaTestCase):
    @classmethod
    def setUpTestData(cls):
        cls.author = User.objects.create_user(
            "cache-author", password="design-pass-123"
        )
        cls.posts = [
            Post.objects.create(
                author=cls.author,
                title=f"Cached design {index:02d}",
            )
            for index in range(14)
        ]

    def test_gallery_page_ids_and_total_are_cached(self):
        with CaptureQueriesContext(connection) as first_queries:
            first = self.client.get(reverse("gallery"))
        self.assertEqual(first.status_code, 200)
        self.assertContains(first, "Cached design 13")
        self.assertEqual(first.context["total_posts"], 14)

        key = versioned_cache_key(
            GALLERY_CACHE, "classic", 0, "", "latest", "", "", "newest"
        )
        cached = cache.get(key)
        self.assertIsNotNone(cached)
        self.assertEqual(cached["total"], 14)
        self.assertEqual(len(cached["ids"]), 12)

        with CaptureQueriesContext(connection) as second_queries:
            second = self.client.get(reverse("gallery"))
        self.assertEqual(second.status_code, 200)
        self.assertContains(second, "Cached design 13")
        self.assertLess(len(second_queries), len(first_queries))

    def test_cached_page_two_keeps_titles_and_pager(self):
        first = self.client.get(reverse("gallery"), {"page": "2"})
        self.assertEqual(first.status_code, 200)
        self.assertContains(first, "Page 2 of 2")
        self.assertEqual(len(first.context["page_obj"]), 2)
        titles = [post.title for post in first.context["page_obj"]]
        second = self.client.get(reverse("gallery"), {"page": "2"})
        self.assertEqual(second.status_code, 200)
        self.assertEqual([post.title for post in second.context["page_obj"]], titles)
        self.assertContains(second, "Page 2 of 2")

    def test_new_post_and_like_bump_gallery_cache(self):
        self.client.get(reverse("gallery"))
        Post.objects.create(author=self.author, title="Fresh cached design")
        response = self.client.get(reverse("gallery"))
        self.assertContains(response, "Fresh cached design")

        visible_post = self.posts[-1]
        Like.objects.create(user=self.author, post=visible_post)
        response = self.client.get(reverse("gallery"))
        self.assertContains(response, 'title="1 like"')

        Comment.objects.create(
            post=visible_post, author=self.author, body="Nice render"
        )
        response = self.client.get(reverse("gallery"))
        self.assertContains(response, 'title="1 comment"')

    def test_gallery_3d_page_cache_hit_uses_fewer_queries(self):
        image_post = self.posts[0]
        PostImage.objects.create(
            post=image_post,
            image=make_image("cached-cover.png"),
            order=0,
        )
        with CaptureQueriesContext(connection) as first_queries:
            first = self.client.get(reverse("gallery_3d"))
        self.assertEqual(first.status_code, 200)
        self.assertContains(first, image_post.title)

        with CaptureQueriesContext(connection) as second_queries:
            second = self.client.get(reverse("gallery_3d"))
        self.assertEqual(second.status_code, 200)
        self.assertContains(second, image_post.title)
        self.assertLess(len(second_queries), len(first_queries))

    @override_settings(CACHE_PAGE_TIMEOUT=0)
    def test_cache_can_be_disabled_by_timeout_zero(self):
        first = self.client.get(reverse("gallery"))
        self.assertEqual(first.status_code, 200)
        key = versioned_cache_key(
            GALLERY_CACHE, "classic", 0, "", "latest", "", "", "newest"
        )
        self.assertIsNone(cache.get(key))


class LandingPageTests(MediaTestCase):
    def setUp(self):
        cache.clear()
        self.addCleanup(cache.clear)
        self.maya = User.objects.create_user(
            "landing-maya", password="design-pass-123"
        )
        self.maya.profile.display_name = "Maya Landing"
        self.maya.profile.save()
        self.reza = User.objects.create_user(
            "landing-reza", password="design-pass-123"
        )

    def _post(self, title, kind=Post.Kind.RENDER_3D, **extra):
        return Post.objects.create(
            author=self.maya,
            kind=kind,
            title=title,
            **extra,
        )

    def test_homepage_renders_curated_landing_sections(self):
        visual = self._post("Landing render", Post.Kind.RENDER_3D)
        PostImage.objects.create(
            post=visual, image=make_image("landing.png"), order=0
        )
        article = self._post(
            "Landing article",
            Post.Kind.ARTICLE,
            description="A short process breakdown.",
            body="Full article body.",
        )
        video = self._post(
            "Landing video",
            Post.Kind.VIDEO,
            video_url="https://example.com/watch",
        )
        file_post = self._post("Landing file", Post.Kind.FILE)

        response = self.client.get(reverse("home"))
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "posts/home.html")
        for text in (
            "Designs &amp; renders",
            "Articles &amp; READMEs",
            "Video courses &amp; timelapses",
            "3D files &amp; marketplace picks",
            "Join Carender",
            "Landing render",
            "Landing article",
            "A short process breakdown.",
            "Landing video",
            "Landing file",
            "Maya Landing",
        ):
            self.assertContains(response, text)
        for url in (
            reverse("gallery"),
            reverse("article_list"),
            reverse("video_list"),
            reverse("file_list"),
            reverse("post_create"),
            reverse("marketplace:list"),
            reverse("about"),
        ):
            self.assertContains(response, f'href="{url}"')
        for post in (visual, article, video, file_post):
            self.assertIn(post, response.context["visual_posts"] + response.context["article_posts"] + response.context["video_posts"] + response.context["file_posts"])

        # The landing page stays lightweight: no Three.js import map or hero car fetch.
        self.assertNotContains(response, "three.module.min.js")
        self.assertNotContains(response, "js/car-background.js")
        self.assertNotContains(response, "data-car-bg")

    def test_homepage_limits_each_section(self):
        for index in range(13):
            self._post(f"Visual extra {index:02d}", Post.Kind.RENDER_3D)
        for index in range(11):
            self._post(f"Article extra {index:02d}", Post.Kind.ARTICLE)
        for index in range(7):
            self._post(f"Video extra {index:02d}", Post.Kind.VIDEO)
        for index in range(7):
            self._post(f"File extra {index:02d}", Post.Kind.FILE)

        response = self.client.get("/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.context["visual_posts"]), 12)
        self.assertEqual(len(response.context["article_posts"]), 10)
        self.assertEqual(len(response.context["video_posts"]), 6)
        self.assertEqual(len(response.context["file_posts"]), 6)
        for omitted in (
            "Visual extra 00",
            "Article extra 00",
            "Video extra 00",
            "File extra 00",
        ):
            self.assertNotContains(response, omitted)
        for shown in (
            "Visual extra 12",
            "Article extra 10",
            "Video extra 06",
            "File extra 06",
        ):
            self.assertContains(response, shown)

    def test_homepage_uses_thumbnails_and_lazy_loading(self):
        post = self._post("Thumbnail landing render", Post.Kind.RENDER_3D)
        image = PostImage.objects.create(
            post=post,
            image=make_image("landing-original.png"),
            thumbnail=make_image("landing-thumb.webp", image_format="WEBP"),
            order=0,
        )
        response = self.client.get("/")
        self.assertContains(response, f'src="{image.thumbnail_url}"')
        self.assertNotContains(response, image.image.url)
        self.assertContains(response, 'loading="lazy"')
        self.assertContains(response, 'decoding="async"')

    def test_old_gallery_page_query_urls_redirect_to_gallery(self):
        cases = (
            {"q": "coupe"},
            {"kind": "sketch"},
            {"feed": "following"},
            {"q": "coupe", "kind": "render3d", "sort": "liked", "page": "2"},
        )
        for params in cases:
            with self.subTest(params=params):
                response = self.client.get("/", params)
                self.assertEqual(response.status_code, 301)
                self.assertEqual(
                    response["Location"],
                    f'{reverse("gallery")}?{urlencode(params)}',
                )

        landing = self.client.get("/")
        self.assertEqual(landing.status_code, 200)
        self.assertTemplateUsed(landing, "posts/home.html")

    def test_drafts_and_private_project_items_hidden_from_non_owners(self):
        public_project = Project.objects.create(
            owner=self.maya, title="Public Landing Project"
        )
        private_project = Project.objects.create(
            owner=self.maya,
            title="Private Landing Project",
            visibility="private",
        )
        published = {}
        secrets = []
        for kind, slug in (
            (Post.Kind.RENDER_3D, "visual"),
            (Post.Kind.ARTICLE, "article"),
            (Post.Kind.VIDEO, "video"),
            (Post.Kind.FILE, "file"),
        ):
            published[kind] = self._post(
                f"Landing public {slug}", kind, project=public_project
            )
            draft = self._post(
                f"Landing secret draft {slug}", kind, is_draft=True
            )
            private = self._post(
                f"Landing secret private {slug}", kind, project=private_project
            )
            secrets.extend([draft.title, private.title])

        pages = ("/", reverse("gallery"), "/articles/", "/videos/", "/files/")
        for viewer in (None, self.reza):
            if viewer is None:
                self.client.logout()
            else:
                self.client.force_login(viewer)
            for url in pages:
                with self.subTest(viewer=viewer, url=url):
                    response = self.client.get(url)
                    self.assertEqual(response.status_code, 200)
                    for post in published.values():
                        if url == "/":
                            self.assertContains(response, post.title)
                        elif url == reverse("gallery"):
                            self.assertContains(response, post.title)
                        elif url == "/articles/" and post.kind in Post.BODY_KINDS:
                            self.assertContains(response, post.title)
                        elif url == "/videos/" and post.kind == Post.Kind.VIDEO:
                            self.assertContains(response, post.title)
                        elif url == "/files/" and post.kind == Post.Kind.FILE:
                            self.assertContains(response, post.title)
                    for secret in secrets:
                        self.assertNotContains(response, secret)

        self.client.force_login(self.maya)
        owner = self.client.get("/")
        for secret in secrets:
            self.assertContains(owner, secret)

    def test_homepage_cache_invalidated_when_post_or_listing_changes(self):
        self._post("Original landing design", Post.Kind.RENDER_3D)
        response = self.client.get("/")
        self.assertContains(response, "Original landing design")
        visual_key = versioned_cache_key(GALLERY_CACHE, "home:visual", 0)
        cached_ids = cache.get(visual_key)
        self.assertIsInstance(cached_ids, list)
        self.assertEqual(len(cached_ids), 1)

        self._post("Fresh landing design", Post.Kind.RENDER_3D)
        response = self.client.get("/")
        self.assertContains(response, "Fresh landing design")
        fresh_ids = cache.get(versioned_cache_key(GALLERY_CACHE, "home:visual", 0))
        self.assertIsInstance(fresh_ids, list)
        self.assertEqual(len(fresh_ids), 2)

        # Marketplace listing changes also invalidate homepage section data.
        file_post = self._post(
            "Priced landing file",
            Post.Kind.FILE,
            project_file=SimpleUploadedFile("landing-file.blend", b"BLEND"),
        )
        response = self.client.get("/")
        self.assertContains(response, "Priced landing file")
        self.assertNotContains(response, "USD 42.00")

        from marketplace.models import Product

        Product.objects.create(
            seller=self.maya,
            post=file_post,
            kind=Product.Kind.FILE,
            price="42.00",
        )
        response = self.client.get("/")
        self.assertContains(response, "USD 42.00")

    def test_gallery_page_works_with_filters_sort_and_pagination(self):
        now = timezone.now()
        sketches = []
        for index in range(13):
            post = self._post(f"Gallery batch {index:02d}", Post.Kind.SKETCH)
            Post.objects.filter(pk=post.pk).update(
                created_at=now - timedelta(minutes=index)
            )
            sketches.append(post)
        self._post("Gallery article extra", Post.Kind.ARTICLE)

        first = self.client.get("/gallery/")
        self.assertEqual(first.status_code, 200)
        self.assertEqual(first.context["total_posts"], 14)
        self.assertEqual(len(first.context["page_obj"]), 12)
        self.assertContains(first, "Gallery batch 00")

        second = self.client.get("/gallery/", {"page": "2"})
        self.assertEqual(second.status_code, 200)
        self.assertEqual(len(second.context["page_obj"]), 2)
        self.assertContains(second, "Gallery batch 12")
        self.assertNotContains(second, "Gallery article extra")

        filtered = self.client.get(
            "/gallery/",
            {"q": "Gallery batch", "kind": "sketch", "sort": "oldest"},
        )
        self.assertEqual(filtered.status_code, 200)
        self.assertEqual(filtered.context["total_posts"], 13)
        self.assertEqual(filtered.context["selected_kind"], "sketch")
        self.assertEqual(filtered.context["selected_sort"], "oldest")
        self.assertEqual(
            filtered.context["page_obj"][0].title, "Gallery batch 12"
        )
        self.assertContains(filtered, "sort=liked")
        self.assertNotContains(filtered, "Gallery article extra")

    def test_gallery_3d_classic_link_points_to_gallery(self):
        response = self.client.get(reverse("gallery_3d"))
        self.assertContains(response, f'href="{reverse("gallery")}"')
        self.assertContains(response, "Classic gallery")


class LandingEmptyStateTests(MediaTestCase):
    def setUp(self):
        cache.clear()
        self.addCleanup(cache.clear)

    def test_homepage_and_section_empty_states_render_cleanly(self):
        response = self.client.get("/")
        self.assertEqual(response.status_code, 200)
        for text in (
            "No designs yet",
            "No articles yet",
            "No videos yet",
            "No 3D files yet",
            "Upload a design",
        ):
            self.assertContains(response, text)
        for url in (
            reverse("gallery"),
            reverse("article_list"),
            reverse("video_list"),
            reverse("file_list"),
        ):
            self.assertContains(response, f'href="{url}"')

        for url, title in (
            ("/articles/", "No articles yet"),
            ("/videos/", "No videos yet"),
            ("/files/", "No 3D files yet"),
        ):
            with self.subTest(url=url):
                page = self.client.get(url)
                self.assertEqual(page.status_code, 200)
                self.assertContains(page, title)


class ContentListPageTests(MediaTestCase):
    def setUp(self):
        cache.clear()
        self.addCleanup(cache.clear)
        self.author = User.objects.create_user(
            "list-author", password="design-pass-123"
        )
        self.author.profile.display_name = "List Author"
        self.author.profile.save()

    def _post(self, title, kind, **extra):
        return Post.objects.create(
            author=self.author,
            kind=kind,
            title=title,
            **extra,
        )

    def test_articles_videos_and_files_full_lists_filter_and_paginate(self):
        now = timezone.now()
        for index in range(13):
            post = self._post(f"List article {index:02d}", Post.Kind.ARTICLE)
            Post.objects.filter(pk=post.pk).update(
                created_at=now - timedelta(minutes=index)
            )
        readme = self._post(
            "List readme extra", Post.Kind.README, body="Readme body text."
        )
        video = self._post("List video extra", Post.Kind.VIDEO)
        file_post = self._post("List file extra", Post.Kind.FILE)

        articles = self.client.get("/articles/")
        self.assertEqual(articles.status_code, 200)
        self.assertTemplateUsed(articles, "posts/content_list.html")
        self.assertEqual(articles.context["total_posts"], 14)
        self.assertEqual(len(articles.context["page_obj"]), 12)
        self.assertContains(articles, "List article 00")
        self.assertNotContains(articles, video.title)
        self.assertNotContains(articles, file_post.title)

        article_page_two = self.client.get("/articles/", {"page": "2"})
        self.assertEqual(len(article_page_two.context["page_obj"]), 2)
        self.assertContains(article_page_two, "List article 12")

        readme_filter = self.client.get("/articles/", {"kind": "readme"})
        self.assertEqual(readme_filter.context["total_posts"], 1)
        self.assertContains(readme_filter, readme.title)
        self.assertNotContains(readme_filter, "List article 00")

        videos = self.client.get("/videos/")
        self.assertEqual(videos.status_code, 200)
        self.assertEqual(videos.context["total_posts"], 1)
        self.assertContains(videos, video.title)
        self.assertNotContains(videos, readme.title)

        files = self.client.get("/files/")
        self.assertEqual(files.status_code, 200)
        self.assertEqual(files.context["total_posts"], 1)
        self.assertContains(files, file_post.title)
        self.assertNotContains(files, video.title)

        oldest = self.client.get("/articles/", {"sort": "oldest"})
        self.assertEqual(oldest.context["selected_sort"], "oldest")
        self.assertEqual(
            oldest.context["page_obj"][0].title, "List article 12"
        )


class PostTaskTests(MediaTestCase):
    def test_build_post_image_preview_creates_downscaled_thumbnail(self):
        author = User.objects.create_user("task-author", password="design-pass-123")
        post = Post.objects.create(author=author, title="Preview task post")
        post_image = PostImage.objects.create(
            post=post,
            image=make_image("large-cover.png", color=(40, 120, 220)),
            order=0,
        )
        preview_name = build_post_image_preview.apply(
            args=[post_image.pk, 64]
        ).get()
        webp = features.check("webp")
        self.assertTrue(preview_name.endswith(".webp" if webp else ".jpg"))
        self.assertTrue(default_storage.exists(preview_name))
        post_image.refresh_from_db()
        self.assertEqual(post_image.thumbnail.name, preview_name)
        self.assertEqual(post_image.thumbnail_url, post_image.thumbnail.url)
        with default_storage.open(preview_name, "rb") as stored:
            with Image.open(stored) as preview:
                self.assertLessEqual(preview.width, 64)
                self.assertLessEqual(preview.height, 64)
                self.assertEqual(preview.format, "WEBP" if webp else "JPEG")
        # The original upload stays untouched for detail pages and downloads.
        with default_storage.open(post_image.image.name, "rb") as stored:
            with Image.open(stored) as original:
                self.assertEqual(original.size, (120, 80))

    def test_build_post_image_preview_missing_image_is_noop(self):
        self.assertEqual(
            build_post_image_preview.apply(args=[999999]).get(),
            "",
        )

    def test_build_post_image_preview_missing_file_and_corrupt_upload_are_noop(self):
        author = User.objects.create_user("preview-author", password="design-pass-123")
        post = Post.objects.create(author=author, title="Preview edge cases")
        missing = PostImage.objects.create(
            post=post,
            image=make_image("vanished.png"),
            order=0,
        )
        missing.image.storage.delete(missing.image.name)
        with self.assertLogs("posts.tasks", level="WARNING"):
            self.assertEqual(
                build_post_image_preview.apply(args=[missing.pk, 64]).get(),
                "",
            )
        missing.refresh_from_db()
        self.assertFalse(missing.thumbnail)

        corrupt = PostImage.objects.create(
            post=post,
            image=SimpleUploadedFile(
                "broken.png", b"this is not an image", content_type="image/png"
            ),
            order=1,
        )
        with self.assertLogs("posts.tasks", level="WARNING"):
            self.assertEqual(
                build_post_image_preview.apply(args=[corrupt.pk, 64]).get(),
                "",
            )
        corrupt.refresh_from_db()
        self.assertFalse(corrupt.thumbnail)

    def test_build_post_image_preview_is_idempotent(self):
        author = User.objects.create_user("repeat-author", password="design-pass-123")
        post = Post.objects.create(author=author, title="Repeatable preview")
        post_image = PostImage.objects.create(
            post=post,
            image=make_image("repeatable.png"),
            order=0,
        )
        first = build_post_image_preview.apply(args=[post_image.pk, 64]).get()
        second = build_post_image_preview.apply(args=[post_image.pk, 64]).get()
        self.assertTrue(first)
        self.assertEqual(first, second)
        self.assertTrue(default_storage.exists(second))
        post_image.refresh_from_db()
        self.assertEqual(post_image.thumbnail.name, second)


class PostThumbnailTests(MediaTestCase):
    @classmethod
    def setUpTestData(cls):
        cls.maya = User.objects.create_user("maya", password="design-pass-123")
        cls.reza = User.objects.create_user("reza", password="design-pass-123")
        cls.project = Project.objects.create(owner=cls.maya, title="Thumbnail project")

    def setUp(self):
        cache.clear()
        self.client.force_login(self.maya)

    def _large_image(self, name="large.png"):
        return make_image(name, color=(30, 140, 200), size=(1400, 900))

    def _create_post_with_image(self, *, title, kind=Post.Kind.SKETCH, draft=False, **extra):
        data = {
            "kind": kind,
            "title": title,
            "description": "Thumbnail test.",
            "images": [self._large_image(f"{title}.png")],
            **extra,
        }
        if draft:
            data["is_draft"] = "on"
        response = self.client.post(reverse("post_create"), data)
        return response, Post.objects.get(title=title)

    def test_upload_generates_thumbnail_and_gallery_uses_it(self):
        response, post = self._create_post_with_image(title="Wide render")
        self.assertRedirects(response, reverse("post_detail", args=[post.pk]))
        image = post.images.get()

        self.assertTrue(image.thumbnail)
        self.assertTrue(default_storage.exists(image.thumbnail.name))
        self.assertNotEqual(image.thumbnail.name, image.image.name)
        with default_storage.open(image.thumbnail.name, "rb") as stored:
            with Image.open(stored) as thumbnail:
                self.assertLessEqual(max(thumbnail.size), 640)
                self.assertGreaterEqual(max(thumbnail.size), 600)
                self.assertEqual(
                    thumbnail.format,
                    "WEBP" if features.check("webp") else "JPEG",
                )
        with default_storage.open(image.image.name, "rb") as stored:
            with Image.open(stored) as original:
                self.assertEqual(original.size, (1400, 900))

        gallery = self.client.get(reverse("gallery"))
        self.assertContains(gallery, image.thumbnail.url)
        self.assertNotContains(gallery, image.image.url)

        gallery_3d = self.client.get(reverse("gallery_3d"))
        self.assertContains(gallery_3d, image.thumbnail.url)
        self.assertNotContains(gallery_3d, image.image.url)

        detail = self.client.get(reverse("post_detail", args=[post.pk]))
        self.assertContains(detail, image.image.url)
        self.assertNotContains(detail, image.thumbnail.url)

    def test_project_cards_use_thumbnail(self):
        response = self.client.post(
            reverse("project_add_item", args=[self.project.slug]),
            {
                "title": "Project thumb render",
                "description": "In a project.",
                "images": [self._large_image("project-render.png")],
            },
        )
        self.assertRedirects(response, self.project.get_absolute_url())
        post = Post.objects.get(title="Project thumb render")
        image = post.images.get()
        self.assertTrue(image.thumbnail)

        project_list = self.client.get(reverse("project_list"))
        self.assertContains(project_list, image.thumbnail.url)
        self.assertNotContains(project_list, image.image.url)

        project_detail = self.client.get(self.project.get_absolute_url())
        self.assertContains(project_detail, image.thumbnail.url)
        self.assertNotContains(project_detail, image.image.url)

    def test_marketplace_list_uses_thumbnail_and_detail_uses_original(self):
        from marketplace.models import Product

        response, post = self._create_post_with_image(
            title="Covered article",
            kind=Post.Kind.ARTICLE,
            body="**Body** text.",
        )
        self.assertRedirects(response, reverse("post_detail", args=[post.pk]))
        image = post.images.get()
        self.assertTrue(image.thumbnail)
        product = Product.objects.create(
            seller=self.maya,
            post=post,
            kind=Product.Kind.ARTICLE,
            price="12.00",
        )

        listing = self.client.get(reverse("marketplace:list"))
        self.assertContains(listing, image.thumbnail.url)
        self.assertNotContains(listing, image.image.url)

        detail = self.client.get(reverse("marketplace:product_detail", args=[product.pk]))
        self.assertContains(detail, image.image.url)
        self.assertNotContains(detail, image.thumbnail.url)

    def test_draft_cover_serves_thumbnail_to_owner_only(self):
        _, post = self._create_post_with_image(title="Draft render", draft=True)
        image = post.images.get()
        self.assertTrue(image.thumbnail)
        cover_url = reverse("post_cover", args=[post.pk])
        with default_storage.open(image.thumbnail.name, "rb") as stored:
            expected = stored.read()

        cover = self.client.get(cover_url)
        self.assertEqual(cover.status_code, 200)
        self.assertEqual(b"".join(cover.streaming_content), expected)
        self.assertEqual(cover["Cache-Control"], "private, no-store")

        gallery = self.client.get(reverse("gallery"))
        self.assertContains(gallery, cover_url)
        self.assertNotContains(gallery, image.image.url)
        detail = self.client.get(reverse("post_detail", args=[post.pk]))
        self.assertContains(detail, image.image.url)

        self.client.logout()
        self.assertEqual(self.client.get(cover_url).status_code, 404)
        self.client.force_login(self.reza)
        self.assertEqual(self.client.get(cover_url).status_code, 404)

    def test_edit_page_previews_existing_image_with_thumbnail(self):
        _, post = self._create_post_with_image(title="Editable render")
        image = post.images.get()
        edit = self.client.get(reverse("post_edit", args=[post.pk]))
        self.assertContains(edit, image.thumbnail.url)
        self.assertNotContains(edit, image.image.url)


class DraftVisibilityTests(MediaTestCase):
    @classmethod
    def setUpTestData(cls):
        cls.maya = User.objects.create_user("maya", password="design-pass-123")
        cls.reza = User.objects.create_user("reza", password="design-pass-123")
        cls.published = Post.objects.create(author=cls.maya, title="Published coupe")
        PostImage.objects.create(
            post=cls.published, image=make_image("published.png"), order=0
        )
        cls.draft = Post.objects.create(
            author=cls.maya, title="Secret draft", is_draft=True
        )
        cls.draft_with_image = Post.objects.create(
            author=cls.maya, title="Draft with image", is_draft=True
        )
        cls.draft_image = PostImage.objects.create(
            post=cls.draft_with_image,
            image=make_image("draft-cover.png"),
            order=0,
        )
        cls.draft_file = Post.objects.create(
            author=cls.maya,
            kind=Post.Kind.FILE,
            title="Draft GLB",
            is_draft=True,
            project_file=SimpleUploadedFile("draft.glb", b"glTF-DRAFT"),
        )
        Follow.objects.create(follower=cls.reza, following=cls.maya)

    def setUp(self):
        cache.clear()

    def test_is_draft_defaults_to_false(self):
        post = Post.objects.create(author=self.maya, title="Default visibility")
        self.assertFalse(post.is_draft)
        self.assertTrue(Post.objects.get(pk=self.published.pk).is_draft is False)

    def test_drafts_hidden_from_public_surfaces_for_others(self):
        for user in (None, self.reza):
            if user:
                self.client.force_login(user)
            else:
                self.client.logout()
            with self.subTest(user=user):
                gallery = self.client.get(reverse("gallery"))
                self.assertContains(gallery, "Published coupe")
                self.assertNotContains(gallery, "Secret draft")
                self.assertNotContains(gallery, "Draft with image")

                search = self.client.get(reverse("gallery"), {"q": "draft"})
                self.assertNotContains(search, "Secret draft")
                self.assertNotContains(search, "Draft with image")

                feed = self.client.get(reverse("gallery"), {"feed": "following"})
                self.assertContains(feed, "Published coupe")
                self.assertNotContains(feed, "Secret draft")
                self.assertNotContains(feed, "Draft with image")

                gallery_3d = self.client.get(reverse("gallery_3d"))
                self.assertNotContains(gallery_3d, "Draft with image")
                self.assertNotContains(gallery_3d, "Secret draft")

                profile = self.client.get(reverse("profile", args=["maya"]))
                self.assertContains(profile, "Published coupe")
                self.assertNotContains(profile, "Secret draft")
                self.assertEqual(profile.context["total_posts"], 1)
                self.assertEqual(profile.context["design_count"], 1)

    def test_owner_sees_and_can_edit_own_drafts_in_listings(self):
        self.client.force_login(self.maya)
        gallery = self.client.get(reverse("gallery"))
        self.assertContains(gallery, "Secret draft")
        self.assertContains(gallery, "Draft with image")
        self.assertContains(gallery, "badge-draft")

        search = self.client.get(reverse("gallery"), {"q": "Secret draft"})
        self.assertContains(search, "Secret draft")
        feed = self.client.get(reverse("gallery"), {"feed": "following"})
        self.assertContains(feed, "Secret draft")
        gallery_3d = self.client.get(reverse("gallery_3d"))
        self.assertContains(gallery_3d, "Draft with image")

        profile = self.client.get(reverse("profile", args=["maya"]))
        self.assertContains(profile, "Secret draft")
        self.assertEqual(profile.context["total_posts"], 3)

        detail = self.client.get(reverse("post_detail", args=[self.draft.pk]))
        self.assertEqual(detail.status_code, 200)
        self.assertContains(detail, "only you can see this post")
        self.assertContains(detail, "badge-draft")
        edit = self.client.get(reverse("post_edit", args=[self.draft.pk]))
        self.assertEqual(edit.status_code, 200)
        self.assertContains(edit, 'name="is_draft"')
        self.assertContains(edit, "checked")

    def test_draft_detail_and_endpoints_are_owner_only(self):
        detail_url = reverse("post_detail", args=[self.draft_with_image.pk])
        cover_url = reverse("post_cover", args=[self.draft_with_image.pk])
        download_url = reverse("post_download", args=[self.draft_file.pk])
        model_url = reverse("post_model", args=[self.draft_file.pk])

        self.assertEqual(self.client.get(detail_url).status_code, 404)
        self.assertEqual(self.client.get(cover_url).status_code, 404)
        self.assertEqual(self.client.get(download_url).status_code, 404)
        self.assertEqual(self.client.get(model_url).status_code, 404)

        self.client.force_login(self.reza)
        self.assertEqual(self.client.get(detail_url).status_code, 404)
        self.assertEqual(self.client.get(cover_url).status_code, 404)
        self.assertEqual(self.client.get(download_url).status_code, 404)
        self.assertEqual(self.client.get(model_url).status_code, 404)

        like = self.client.post(reverse("post_like", args=[self.draft.pk]))
        comment = self.client.post(
            reverse("comment_create", args=[self.draft.pk]), {"body": "Sneaky"}
        )
        self.assertEqual(like.status_code, 404)
        self.assertEqual(comment.status_code, 404)
        self.assertEqual(Like.objects.count(), 0)
        self.assertEqual(Comment.objects.count(), 0)

        self.client.force_login(self.maya)
        self.assertEqual(self.client.get(detail_url).status_code, 200)
        cover = self.client.get(cover_url)
        self.assertEqual(cover.status_code, 200)
        self.assertEqual(cover["Cache-Control"], "private, no-store")
        self.assertEqual(self.client.get(download_url).status_code, 200)
        self.assertEqual(self.client.get(model_url).status_code, 200)

        gallery = self.client.get(reverse("gallery"))
        self.assertContains(gallery, cover_url)
        self.assertNotContains(gallery, self.draft_image.image.url)

    def test_create_draft_without_image_then_publish_requires_image(self):
        self.client.force_login(self.maya)
        response = self.client.post(
            reverse("post_create"),
            {
                "kind": Post.Kind.SKETCH,
                "title": "Empty sketch draft",
                "description": "Still sketching.",
                "is_draft": "on",
            },
        )
        post = Post.objects.get(title="Empty sketch draft")
        self.assertRedirects(response, reverse("post_detail", args=[post.pk]))
        self.assertTrue(post.is_draft)
        self.assertEqual(post.images.count(), 0)

        edit_url = reverse("post_edit", args=[post.pk])
        response = self.client.post(
            edit_url,
            {
                "kind": Post.Kind.SKETCH,
                "title": "Empty sketch draft",
                "description": "Still sketching.",
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Please choose at least one image.")
        post.refresh_from_db()
        self.assertTrue(post.is_draft)
        self.assertEqual(post.images.count(), 0)

        response = self.client.post(
            edit_url,
            {
                "kind": Post.Kind.SKETCH,
                "title": "Finished sketch",
                "description": "Done.",
                "images": [make_image("finished.png")],
            },
        )
        self.assertRedirects(response, reverse("post_detail", args=[post.pk]))
        post.refresh_from_db()
        self.assertFalse(post.is_draft)
        self.assertEqual(post.images.count(), 1)
        self.assertContains(
            self.client.get(reverse("post_detail", args=[post.pk])), "Finished sketch"
        )
        self.assertContains(self.client.get(reverse("gallery")), "Finished sketch")
