from django.test import TestCase, Client, override_settings
from django.contrib.auth import get_user_model
from django.urls import reverse
from .models import UserProfile, Item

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
