from django.test import TestCase, Client, override_settings
from django.contrib.auth import get_user_model
from django.urls import reverse
from .models import UserProfile, Item


def test_image(name, image_format):
    from io import BytesIO
    from PIL import Image
    from django.core.files.uploadedfile import SimpleUploadedFile
    buffer = BytesIO()
    Image.new('RGB', (2, 2), color='red').save(buffer, format=image_format)
    return SimpleUploadedFile(
        name, buffer.getvalue(), content_type=f'image/{image_format.lower()}'
    )

@override_settings(SESSION_COOKIE_SECURE=False, CSRF_COOKIE_SECURE=False)
class AuthenticationTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(username='student', email='student@sdu.edu.kz', password='Good-password-123')
        UserProfile.objects.create(user=self.user)

    def test_email_login_session_and_logout(self):
        response = self.client.post(reverse('login'), {'username': self.user.email, 'password': 'Good-password-123'})
        self.assertEqual(response.status_code, 302)
        self.assertIn('_auth_user_id', self.client.session)
        self.assertTrue(self.client.get(reverse('account')).context['user'].is_authenticated)
        self.client.post(reverse('logout'))
        self.assertNotIn('_auth_user_id', self.client.session)

    def test_invalid_or_inactive_login_fails_generically(self):
        for email, password in [('student@sdu.edu.kz', 'wrong'), ('missing@sdu.edu.kz', 'wrong')]:
            response = self.client.post(reverse('login'), {'username': email, 'password': password})
            self.assertEqual(response.status_code, 200)
            self.assertNotIn('_auth_user_id', self.client.session)
        self.user.is_active = False
        self.user.save()
        response = self.client.post(reverse('login'), {'username': self.user.email, 'password': 'Good-password-123'})
        self.assertNotIn('_auth_user_id', self.client.session)

    def test_protected_api_owner_and_role(self):
        self.assertEqual(self.client.post('/api/items/', {'title': 'x', 'contact': 'x'}).status_code, 401)
        self.client.force_login(self.user)
        # API requires JSON content type for the body
        import json
        created = self.client.post('/api/items/', json.dumps({'title': 'Test Item', 'contact': 'test@example.com', 'price': '1000'}), content_type='application/json')
        self.assertEqual(created.status_code, 201, f"Expected 201, got {created.status_code}: {created.json()}")
        item_id = created.json()['item']['id']
        self.assertEqual(self.client.delete(f'/api/items/{item_id}/').status_code, 200)

    def test_csrf_required_for_login(self):
        client = Client(enforce_csrf_checks=True)
        response = client.post(reverse('login'), {'username': self.user.email, 'password': 'Good-password-123'})
        self.assertEqual(response.status_code, 403)


@override_settings(SESSION_COOKIE_SECURE=False, CSRF_COOKIE_SECURE=False)
class ModerationTests(TestCase):
    def setUp(self):
        # Create regular user
        self.user = get_user_model().objects.create_user(username='student', email='student@sdu.edu.kz', password='Good-password-123')
        UserProfile.objects.create(user=self.user, role='regularUser')
        
        # Create moderator
        self.moderator = get_user_model().objects.create_user(username='mod', email='mod@sdu.edu.kz', password='Mod-password-123')
        UserProfile.objects.create(user=self.moderator, role='moderator')
        
        # Create admin
        self.admin = get_user_model().objects.create_user(username='admin', email='admin@sdu.edu.kz', password='Admin-password-123')
        UserProfile.objects.create(user=self.admin, role='admin')

    def test_new_item_has_pending_status(self):
        """New items should have status='pending' by default."""
        import json
        self.client.force_login(self.user)
        response = self.client.post('/api/items/', json.dumps({'title': 'Test Item', 'contact': 'test@example.com', 'price': '1000'}), content_type='application/json')
        self.assertEqual(response.status_code, 201)
        data = response.json()
        self.assertEqual(data['item']['status'], 'pending')
        
        # Item should not appear in public API for regular users
        self.client.logout()
        response = self.client.get('/api/items/')
        items = response.json()['items']
        self.assertEqual(len(items), 0)


    def test_moderator_can_access_moderation_panel(self):
        """Moderators should be able to access the moderation panel."""
        self.client.force_login(self.moderator)
        response = self.client.get(reverse('moderation'))
        self.assertEqual(response.status_code, 200)

    def test_regular_user_cannot_access_moderation_panel(self):
        """Regular users should not be able to access the moderation panel."""
        self.client.force_login(self.user)
        response = self.client.get(reverse('moderation'))
        self.assertEqual(response.status_code, 302)  # Redirect to index

    def test_moderator_can_approve_item(self):
        """Moderators should be able to approve pending items."""
        import json
        # Create a pending item
        self.client.force_login(self.user)
        response = self.client.post('/api/items/', json.dumps({'title': 'Test Item', 'contact': 'test@example.com', 'price': '1000'}), content_type='application/json')
        item_id = response.json()['item']['id']
        
        # Moderator approves the item
        self.client.force_login(self.moderator)
        response = self.client.post(reverse('moderate_item', args=[item_id]), {'action': 'approve'})
        self.assertEqual(response.status_code, 302)  # Redirect
        
        # Check item is now approved
        item = Item.objects.get(pk=item_id)
        self.assertEqual(item.status, 'approved')
        
        # Item should now appear in public API
        self.client.logout()
        response = self.client.get('/api/items/')
        items = response.json()['items']
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]['id'], item_id)

    def test_moderator_can_reject_item(self):
        """Moderators should be able to reject pending items with a reason."""
        import json
        # Create a pending item
        self.client.force_login(self.user)
        response = self.client.post('/api/items/', json.dumps({'title': 'Test Item', 'contact': 'test@example.com', 'price': '1000'}), content_type='application/json')
        item_id = response.json()['item']['id']
        
        # Moderator rejects the item
        self.client.force_login(self.moderator)
        response = self.client.post(reverse('moderate_item', args=[item_id]), {'action': 'reject', 'rejection_reason': 'Inappropriate content'})
        self.assertEqual(response.status_code, 302)
        
        # Check item is rejected
        item = Item.objects.get(pk=item_id)
        self.assertEqual(item.status, 'rejected')
        self.assertEqual(item.rejection_reason, 'Inappropriate content')
        
        # Item should not appear in public API
        self.client.logout()
        response = self.client.get('/api/items/')
        items = response.json()['items']
        self.assertEqual(len(items), 0)


@override_settings(SESSION_COOKIE_SECURE=False, CSRF_COOKIE_SECURE=False)
class ListingImageAndVisibilityTests(TestCase):
    def setUp(self):
        import tempfile
        from django.test import override_settings
        temp_media = tempfile.TemporaryDirectory()
        self.addCleanup(temp_media.cleanup)
        media_settings = override_settings(MEDIA_ROOT=temp_media.name)
        media_settings.enable()
        self.addCleanup(media_settings.disable)
        self.user = get_user_model().objects.create_user(
            username='photo-owner', email='photo-owner@sdu.edu.kz', password='Good-password-123'
        )
        UserProfile.objects.create(user=self.user)

    def test_create_post_accepts_multiple_png_jpg_and_shows_gallery(self):
        self.client.force_login(self.user)
        response = self.client.post(reverse('create_post'), {
            'title': 'Photo listing', 'description': 'Test', 'category': 'other',
            'subcategory': '', 'condition': 'new', 'listing_type': 'Sale',
            'price': '100', 'contact': 'student@sdu.edu.kz',
            'images': [test_image('first.png', 'PNG'), test_image('second.jpg', 'JPEG')],
        })
        self.assertEqual(response.status_code, 302)
        item = Item.objects.get(title='Photo listing')
        photos = list(item.images.all())
        self.assertEqual(len(photos), 2)
        self.assertEqual(photos[0].image_data[:8], b'\x89PNG\r\n\x1a\n')
        self.assertEqual(photos[0].image_mime_type, 'image/png')
        self.assertTrue(item.to_dict()['image_url'].startswith('data:image/png;base64,'))

        detail = self.client.get(reverse('item_detail', args=[item.pk]))
        self.assertEqual(detail.status_code, 200)
        self.assertContains(detail, photos[0].data_url)
        self.assertContains(detail, photos[1].data_url)
        api_detail = self.client.get(reverse('api_item_detail', args=[item.pk]))
        self.assertEqual(api_detail.status_code, 200)
        self.assertTrue(api_detail.json()['item']['image_url'].startswith('data:image/png;base64,'))

    def test_pending_item_detail_is_visible_to_owner_but_not_public(self):
        item = Item.objects.create(
            title='Pending', contact='student@sdu.edu.kz', owner=self.user, price=100, status='pending'
        )
        self.assertEqual(self.client.get(reverse('item_detail', args=[item.pk])).status_code, 404)
        self.client.force_login(self.user)
        self.assertEqual(self.client.get(reverse('item_detail', args=[item.pk])).status_code, 200)
