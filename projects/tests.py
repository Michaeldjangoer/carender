import shutil
import tempfile
from io import BytesIO

from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from PIL import Image

from posts.models import Post, PostImage

from .models import Project


def make_image(name="render.png"):
    buffer = BytesIO()
    Image.new("RGB", (64, 48), (90, 120, 220)).save(buffer, format="PNG")
    return SimpleUploadedFile(name, buffer.getvalue(), content_type="image/png")


class ProjectCrudTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.maya = User.objects.create_user("maya", password="design-pass-123")
        cls.maya.profile.display_name = "Maya Farhadi"
        cls.maya.profile.save()
        cls.reza = User.objects.create_user("reza", password="design-pass-123")
        cls.reza.profile.display_name = "Reza K."
        cls.reza.profile.save()
        cls.public_project = Project.objects.create(
            owner=cls.maya,
            title="1970s Le Mans Concept",
            summary="From clay to final render.",
            visibility=Project.Visibility.PUBLIC,
        )
        cls.private_project = Project.objects.create(
            owner=cls.maya,
            title="Secret Hypercar",
            visibility=Project.Visibility.PRIVATE,
        )
        cls.reza_private = Project.objects.create(
            owner=cls.reza,
            title="Reza Private Study",
            visibility=Project.Visibility.PRIVATE,
        )

    def test_create_requires_login(self):
        self.assertEqual(self.client.get(reverse("project_create")).status_code, 302)
        response = self.client.post(reverse("project_create"), {"title": "Anon"})
        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse("login"), response["Location"])
        self.assertFalse(Project.objects.filter(title="Anon").exists())

    def test_create_project_generates_slug_and_redirects(self):
        self.client.force_login(self.maya)
        response = self.client.post(
            reverse("project_create"),
            {
                "title": "WRC Rally Hatch Study!",
                "summary": "Livery and aero experiments.",
                "visibility": "public",
            },
        )
        project = Project.objects.get(title="WRC Rally Hatch Study!")
        self.assertEqual(project.owner, self.maya)
        self.assertEqual(project.slug, "wrc-rally-hatch-study")
        self.assertEqual(project.visibility, "public")
        self.assertRedirects(response, f"/projects/{project.slug}/")
        self.assertEqual(project.get_absolute_url(), f"/projects/{project.slug}/")

    def test_duplicate_titles_get_unique_slugs(self):
        self.client.force_login(self.maya)
        self.client.post(reverse("project_create"), {"title": "Le Mans", "visibility": "public"})
        response = self.client.post(
            reverse("project_create"), {"title": "Le Mans", "visibility": "public"}
        )
        self.assertEqual(response.status_code, 302)
        self.assertEqual(Project.objects.get(slug="le-mans").owner, self.maya)
        self.assertTrue(Project.objects.filter(slug="le-mans-2").exists())

    def test_blank_title_rejected(self):
        self.client.force_login(self.maya)
        response = self.client.post(
            reverse("project_create"), {"title": "   ", "visibility": "public"}
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(Project.objects.filter(owner=self.maya).count(), 2)

    def test_project_list_visibility(self):
        anon = self.client.get(reverse("project_list"))
        self.assertContains(anon, "1970s Le Mans Concept")
        self.assertNotContains(anon, "Secret Hypercar")
        self.assertNotContains(anon, "Reza Private Study")

        self.client.force_login(self.maya)
        owner = self.client.get(reverse("project_list"))
        self.assertContains(owner, "1970s Le Mans Concept")
        self.assertContains(owner, "Secret Hypercar")
        self.assertContains(owner, "Private")
        self.assertNotContains(owner, "Reza Private Study")

        self.client.force_login(self.reza)
        other = self.client.get(reverse("project_list"))
        self.assertContains(other, "Reza Private Study")
        self.assertNotContains(other, "Secret Hypercar")

    def test_private_project_detail_hidden_from_public_and_other_users(self):
        url = reverse("project_detail", args=[self.private_project.slug])
        self.assertEqual(self.client.get(url).status_code, 404)

        self.client.force_login(self.reza)
        self.assertEqual(self.client.get(url).status_code, 404)

        self.client.force_login(self.maya)
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Secret Hypercar")
        self.assertContains(response, "Private project")

    def test_public_project_detail_visible_to_anonymous(self):
        response = self.client.get(self.public_project.get_absolute_url())
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "1970s Le Mans Concept")
        self.assertContains(response, "Maya Farhadi")
        self.assertContains(response, "Nothing here yet")
        self.assertContains(response, "hasn't added any items")
        # Not the owner: no edit/delete controls.
        self.assertNotContains(response, reverse("project_edit", args=[self.public_project.slug]))
        self.assertNotContains(response, reverse("project_delete", args=[self.public_project.slug]))

    def test_owner_sees_manage_controls(self):
        self.client.force_login(self.maya)
        response = self.client.get(self.public_project.get_absolute_url())
        self.assertContains(response, reverse("project_edit", args=[self.public_project.slug]))
        self.assertContains(response, reverse("project_delete", args=[self.public_project.slug]))

    def test_edit_project_owner_only(self):
        url = reverse("project_edit", args=[self.public_project.slug])
        self.assertEqual(self.client.get(url).status_code, 302)

        self.client.force_login(self.reza)
        self.assertEqual(self.client.get(url).status_code, 403)
        self.assertEqual(
            self.client.post(url, {"title": "Hijacked", "visibility": "public"}).status_code,
            403,
        )
        self.public_project.refresh_from_db()
        self.assertEqual(self.public_project.title, "1970s Le Mans Concept")

        self.client.force_login(self.maya)
        response = self.client.post(
            url,
            {
                "title": "1970s Le Mans — Updated",
                "summary": "New summary.",
                "visibility": "private",
            },
        )
        self.assertRedirects(response, self.public_project.get_absolute_url())
        self.public_project.refresh_from_db()
        self.assertEqual(self.public_project.title, "1970s Le Mans — Updated")
        self.assertEqual(self.public_project.summary, "New summary.")
        self.assertEqual(self.public_project.visibility, "private")
        self.assertEqual(self.public_project.slug, "1970s-le-mans-concept")

    def test_delete_project_owner_only(self):
        url = reverse("project_delete", args=[self.public_project.slug])
        self.assertEqual(self.client.get(url).status_code, 302)

        self.client.force_login(self.reza)
        self.assertEqual(self.client.get(url).status_code, 403)
        self.assertEqual(self.client.post(url).status_code, 403)
        self.assertTrue(Project.objects.filter(pk=self.public_project.pk).exists())

        self.client.force_login(self.maya)
        confirm = self.client.get(url)
        self.assertEqual(confirm.status_code, 200)
        self.assertContains(confirm, "1970s Le Mans Concept")

        response = self.client.post(url)
        self.assertRedirects(response, reverse("project_list"))
        self.assertFalse(Project.objects.filter(pk=self.public_project.pk).exists())

    def test_projects_link_in_navigation(self):
        response = self.client.get(reverse("gallery"))
        self.assertContains(response, reverse("project_list"))
        self.assertContains(response, "Projects")


class ProjectMediaTests(TestCase):
    @classmethod
    def setUpClass(cls):
        cls._media_dir = tempfile.mkdtemp(prefix="cdsm-test-project-delete-")
        cls._override = override_settings(MEDIA_ROOT=cls._media_dir)
        cls._override.enable()
        super().setUpClass()

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        cls._override.disable()
        shutil.rmtree(cls._media_dir, ignore_errors=True)

    def test_deleting_project_removes_items_and_uploaded_files(self):
        maya = User.objects.create_user("maya", password="design-pass-123")
        project = Project.objects.create(owner=maya, title="Delete me")
        post = Post.objects.create(author=maya, project=project, title="Item")
        image = PostImage.objects.create(post=post, order=0, image=make_image())
        post.project_file.save("car.blend", SimpleUploadedFile("car.blend", b"blend-data"))
        image_name = image.image.name
        file_name = post.project_file.name

        self.client.force_login(maya)
        response = self.client.post(reverse("project_delete", args=[project.slug]))
        self.assertRedirects(response, reverse("project_list"))
        self.assertFalse(Project.objects.filter(pk=project.pk).exists())
        self.assertFalse(Post.objects.filter(pk=post.pk).exists())
        storage = image.image.storage
        self.assertFalse(storage.exists(image_name))
        self.assertFalse(storage.exists(file_name))

    def test_owner_can_add_item_with_images_and_project_file(self):
        maya = User.objects.create_user("maya", password="design-pass-123")
        project = Project.objects.create(owner=maya, title="Add item test")
        self.client.force_login(maya)

        page = self.client.get(reverse("project_add_item", args=[project.slug]))
        self.assertEqual(page.status_code, 200)
        self.assertContains(page, 'id="image-status"')
        self.assertContains(page, f"Add content to {project.title}")

        response = self.client.post(
            reverse("project_add_item", args=[project.slug]),
            {
                "title": "Project render",
                "description": "Added from the project page.",
                "images": [make_image("front.png"), make_image("rear.png")],
                "project_file": SimpleUploadedFile("benz for test.blend", b"BLEND-DATA"),
            },
        )
        self.assertRedirects(response, project.get_absolute_url())
        post = Post.objects.get(project=project)
        self.assertEqual(post.author, maya)
        self.assertEqual(post.images.count(), 2)
        self.assertEqual(post.project_file_name, "benz for test.blend")
        self.assertEqual(post.order_in_project, 0)

        detail = self.client.get(project.get_absolute_url())
        self.assertContains(detail, "Project render")

    def test_non_owner_cannot_add_item(self):
        maya = User.objects.create_user("maya", password="design-pass-123")
        reza = User.objects.create_user("reza", password="design-pass-123")
        project = Project.objects.create(owner=maya, title="Private add test")
        self.client.force_login(reza)
        url = reverse("project_add_item", args=[project.slug])
        self.assertEqual(self.client.get(url).status_code, 403)
        response = self.client.post(
            url,
            {
                "title": "Nope",
                "description": "",
                "images": [make_image("nope.png")],
            },
        )
        self.assertEqual(response.status_code, 403)
        self.assertFalse(Post.objects.filter(project=project).exists())

    def test_draft_project_items_are_hidden_from_public_views_and_covers(self):
        maya = User.objects.create_user("maya", password="design-pass-123")
        reza = User.objects.create_user("reza", password="design-pass-123")
        project = Project.objects.create(owner=maya, title="Draft project test")
        draft = Post.objects.create(
            author=maya,
            project=project,
            title="Project draft item",
            is_draft=True,
            order_in_project=0,
        )
        draft_image = PostImage.objects.create(
            post=draft, order=0, image=make_image("draft-project.png")
        )
        published = Post.objects.create(
            author=maya,
            project=project,
            title="Project published item",
            order_in_project=1,
        )
        published_image = PostImage.objects.create(
            post=published, order=0, image=make_image("published-project.png")
        )

        for user in (None, reza):
            if user:
                self.client.force_login(user)
            else:
                self.client.logout()
            detail = self.client.get(project.get_absolute_url())
            self.assertContains(detail, "Project published item")
            self.assertNotContains(detail, "Project draft item")

            listing = self.client.get(reverse("project_list"))
            self.assertContains(listing, published_image.image.url)
            self.assertNotContains(listing, draft_image.image.url)

        self.client.force_login(maya)
        owner_detail = self.client.get(project.get_absolute_url())
        self.assertContains(owner_detail, "Project draft item")
        self.assertContains(owner_detail, "Project published item")

    def test_project_cover_uses_first_item_with_image(self):
        maya = User.objects.create_user("maya", password="design-pass-123")
        project = Project.objects.create(owner=maya, title="Cover test")
        Post.objects.create(
            author=maya,
            project=project,
            title="Sketch without image",
            order_in_project=0,
        )
        second = Post.objects.create(
            author=maya,
            project=project,
            title="First render",
            order_in_project=1,
        )
        image = PostImage.objects.create(post=second, order=0, image=make_image())

        from django.db.models import Prefetch

        prefetched = Project.objects.prefetch_related(
            Prefetch(
                "items",
                queryset=Post.objects.order_by("order_in_project", "created_at", "id")
                .prefetch_related("images"),
            )
        ).get(pk=project.pk)
        self.assertEqual(prefetched.cover_image.image, image.image)

        response = self.client.get(reverse("project_list"))
        self.assertContains(response, image.image.url)
