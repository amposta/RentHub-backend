import json
from datetime import timedelta
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.files.storage import FileSystemStorage
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from io import BytesIO
from PIL import Image
from tempfile import TemporaryDirectory
from django.utils import timezone
from rest_framework.test import APIClient

from accounts.models import UserProfile, VerificationRequest
from bookings.models import Booking, Notification
from marketplace.models import Category, RentalItem
from api.validators import MAX_IMAGE_UPLOAD_SIZE


User = get_user_model()


class RentalItemDetailApiTests(TestCase):
    missing_item_id = '00000000-0000-0000-0000-000000000000'

    def test_public_item_detail_returns_not_found_for_unknown_uuid(self):
        response = self.client.get(
            reverse('api-item-detail', kwargs={'pk': self.missing_item_id})
        )

        self.assertEqual(response.status_code, 404)

    def test_admin_item_detail_returns_not_found_for_unknown_uuid(self):
        user = User.objects.create_user(
            username='apiadmin@example.com',
            email='apiadmin@example.com',
            password='StrongPass123!',
            is_staff=True,
        )
        self.client.force_login(user)

        response = self.client.get(
            reverse('api-admin-item-detail', kwargs={'pk': self.missing_item_id})
        )

        self.assertEqual(response.status_code, 404)


class LegacyMutationRouteTests(TestCase):
    def test_legacy_html_booking_post_is_not_allowed(self):
        response = self.client.post(
            reverse(
                'marketplace:listing_detail',
                kwargs={'item_id': '00000000-0000-0000-0000-000000000000'},
            ),
            {'start_date': '2030-01-01', 'end_date': '2030-01-02'},
        )

        self.assertEqual(response.status_code, 405)

    def test_legacy_html_listing_delete_route_is_removed(self):
        response = self.client.post(
            '/item/00000000-0000-0000-0000-000000000000/delete/'
        )

        self.assertEqual(response.status_code, 404)


class RentalItemListApiTests(TestCase):
    def test_unknown_sort_value_falls_back_to_default_order(self):
        response = self.client.get(
            reverse('api-items'),
            {'sort': 'not_a_field'},
        )

        self.assertEqual(response.status_code, 200)
        self.assertIn('results', response.json())

    def test_page_size_is_capped_at_fifty(self):
        owner = User.objects.create_user(
            username='page-size-owner@example.com',
            email='page-size-owner@example.com',
            password='StrongPass123!',
        )
        category = Category.objects.create(
            name='Page Size Category',
            slug='page-size-category',
            icon='box',
        )
        for index in range(55):
            RentalItem.objects.create(
                owner=owner,
                category=category,
                title=f'Listing {index}',
                slug=f'page-size-listing-{index}',
                description='A test listing.',
                price_per_day='10.00',
                location='Test address',
                city='Test city',
                state='Test province',
                image1='listing.png',
            )

        response = self.client.get(reverse('api-items'), {'page_size': 100})

        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(len(response.json()['results']), 50)
        self.assertEqual(response.json()['count'], 55)


class RentalItemCreateApiTests(TestCase):
    def make_image(self, name):
        image_buffer = BytesIO()
        Image.new('RGB', (1, 1), color='orange').save(image_buffer, format='PNG')
        return SimpleUploadedFile(
            name,
            image_buffer.getvalue(),
            content_type='image/png',
        )

    def make_oversized_image(self, name):
        image = self.make_image(name)
        content = image.read()
        content += b' ' * (MAX_IMAGE_UPLOAD_SIZE + 1 - len(content))
        return SimpleUploadedFile(name, content, content_type='image/png')

    def setUp(self):
        self.media_directory = TemporaryDirectory()
        self.override = override_settings(MEDIA_ROOT=self.media_directory.name)
        self.override.enable()

    def tearDown(self):
        self.override.disable()
        self.media_directory.cleanup()

    def test_identity_verified_user_can_create_listing_with_image(self):
        category = Category.objects.create(
            name='Power Tools',
            slug='power-tools',
            is_active=True,
        )
        user = User.objects.create_user(
            username='host@example.com',
            email='host@example.com',
            password='StrongPass123!',
            is_identity_verified=True,
        )
        self.client.force_login(user)
        image = self.make_image('drill.png')

        response = self.client.post(
            reverse('api-item-create'),
            {
                'title': 'Cordless Drill',
                'description': 'A reliable drill for home projects.',
                'category': category.pk,
                'price_per_day': '12.50',
                'security_deposit': '25.00',
                'location': 'Central Station',
                'city': 'Metro City',
                'state': 'Metro State',
                'image1': image,
            },
        )

        self.assertEqual(response.status_code, 201, response.content)
        listing = response.json()
        self.assertEqual(listing['title'], 'Cordless Drill')
        self.assertEqual(listing['owner']['username'], user.username)
        self.assertNotIn('email', listing['owner'])
        self.assertEqual(listing['category']['slug'], 'power-tools')
        self.assertIsNotNone(listing['main_image'])
        self.assertTrue(listing['images'])

        self.client.logout()
        detail_response = self.client.get(
            reverse('api-item-detail', kwargs={'pk': listing['id']})
        )
        self.assertEqual(detail_response.status_code, 200, detail_response.content)
        self.assertNotIn('email', detail_response.json()['owner'])
        listing_response = self.client.get(reverse('api-items'))
        self.assertEqual(listing_response.status_code, 200, listing_response.content)
        self.assertNotIn('email', listing_response.json()['results'][0]['owner'])

    def test_unverified_user_cannot_create_listing(self):
        category = Category.objects.create(
            name='Cameras',
            slug='cameras',
            is_active=True,
        )
        user = User.objects.create_user(
            username='unverified@example.com',
            email='unverified@example.com',
            password='StrongPass123!',
            is_identity_verified=False,
        )
        self.client.force_login(user)

        response = self.client.post(
            reverse('api-item-create'),
            {
                'title': 'Camera',
                'description': 'A compact camera.',
                'category': category.pk,
                'price_per_day': '20.00',
                'location': 'Main Street',
                'city': 'Metro City',
                'state': 'Metro State',
                'image1': self.make_image('camera.png'),
            },
        )

        self.assertEqual(response.status_code, 403, response.content)

    def test_listing_rejects_corrupted_image(self):
        category = Category.objects.create(
            name='Invalid Image Tools',
            slug='invalid-image-tools',
            is_active=True,
        )
        user = User.objects.create_user(
            username='invalid-image-host@example.com',
            email='invalid-image-host@example.com',
            password='StrongPass123!',
            is_identity_verified=True,
        )
        self.client.force_login(user)

        response = self.client.post(
            reverse('api-item-create'),
            {
                'title': 'Broken Image Listing',
                'description': 'The image is not valid.',
                'category': category.pk,
                'price_per_day': '12.50',
                'location': 'Central Station',
                'city': 'Metro City',
                'state': 'Metro State',
                'image1': SimpleUploadedFile(
                    'broken.png',
                    b'not an image',
                    content_type='image/png',
                ),
            },
        )

        self.assertEqual(response.status_code, 400, response.content)
        self.assertIn('image1', response.json())

    def test_listing_rejects_image_larger_than_five_megabytes(self):
        category = Category.objects.create(
            name='Large Image Tools',
            slug='large-image-tools',
            is_active=True,
        )
        user = User.objects.create_user(
            username='large-image-host@example.com',
            email='large-image-host@example.com',
            password='StrongPass123!',
            is_identity_verified=True,
        )
        self.client.force_login(user)

        response = self.client.post(
            reverse('api-item-create'),
            {
                'title': 'Oversized Image Listing',
                'description': 'The image is too large.',
                'category': category.pk,
                'price_per_day': '12.50',
                'location': 'Central Station',
                'city': 'Metro City',
                'state': 'Metro State',
                'image1': self.make_oversized_image('large.png'),
            },
        )

        self.assertEqual(response.status_code, 400, response.content)
        self.assertIn('5 MB', str(response.json()))


class RentalItemManagementApiTests(TestCase):
    def setUp(self):
        self.media_directory = TemporaryDirectory()
        self.override = override_settings(MEDIA_ROOT=self.media_directory.name)
        self.override.enable()
        self.client = APIClient()
        self.owner = User.objects.create_user(
            username='listing-owner@example.com',
            email='listing-owner@example.com',
            password='StrongPass123!',
        )
        self.other_user = User.objects.create_user(
            username='listing-other@example.com',
            email='listing-other@example.com',
            password='StrongPass123!',
        )
        self.renter = User.objects.create_user(
            username='listing-renter@example.com',
            email='listing-renter@example.com',
            password='StrongPass123!',
        )
        self.category = Category.objects.create(
            name='Listing Tools',
            slug='listing-tools',
            is_active=True,
        )
        self.item = RentalItem.objects.create(
            owner=self.owner,
            category=self.category,
            title='Cordless Drill',
            slug='cordless-drill-owner',
            description='A drill for home projects.',
            price_per_day='10.00',
            location='Central Station',
            city='Metro City',
            state='Metro State',
            image1=self.make_image('drill.png'),
        )

    def tearDown(self):
        self.override.disable()
        self.media_directory.cleanup()

    def make_image(self, name):
        image_buffer = BytesIO()
        Image.new('RGB', (1, 1), color='orange').save(image_buffer, format='PNG')
        return SimpleUploadedFile(name, image_buffer.getvalue(), content_type='image/png')

    def test_my_listings_requires_authentication_and_only_returns_owned_items(self):
        response = self.client.get(reverse('api-my-listings'))
        self.assertEqual(response.status_code, 403)

        RentalItem.objects.create(
            owner=self.other_user,
            title='Other Item',
            slug='other-item',
            description='Not owned by the first user.',
            price_per_day='20.00',
            location='Oak Avenue',
            city='Metro City',
            state='Metro State',
            image1=self.make_image('other.png'),
        )
        self.client.force_login(self.owner)

        response = self.client.get(reverse('api-my-listings'))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.json()['results']), 1)
        self.assertEqual(response.json()['results'][0]['slug'], self.item.slug)

    def test_owner_can_patch_listing_and_replace_image_with_multipart_data(self):
        self.client.force_login(self.owner)

        response = self.client.patch(
            reverse('api-item-update', kwargs={'slug': self.item.slug}),
            {'title': 'Updated Drill', 'image1': self.make_image('updated-drill.png')},
            format='multipart',
        )

        self.assertEqual(response.status_code, 200, response.content)
        self.item.refresh_from_db()
        self.assertEqual(self.item.title, 'Updated Drill')
        self.assertTrue(self.item.image1.name.endswith('updated-drill.png'))

    def test_owner_can_toggle_listing_availability(self):
        self.client.force_login(self.owner)

        response = self.client.patch(
            reverse('api-item-update', kwargs={'slug': self.item.slug}),
            {'is_available': 'false'},
            format='multipart',
        )

        self.assertEqual(response.status_code, 200, response.content)
        self.item.refresh_from_db()
        self.assertFalse(self.item.is_available)

    def test_non_owner_cannot_update_or_delete_listing(self):
        self.client.force_login(self.other_user)

        update_response = self.client.patch(
            reverse('api-item-update', kwargs={'slug': self.item.slug}),
            {'title': 'Unauthorized title'},
            format='multipart',
        )
        delete_response = self.client.delete(
            reverse('api-item-delete', kwargs={'slug': self.item.slug})
        )

        self.assertEqual(update_response.status_code, 403)
        self.assertEqual(delete_response.status_code, 403)
        self.item.refresh_from_db()
        self.assertEqual(self.item.title, 'Cordless Drill')

    def test_owner_can_delete_listing_without_active_or_confirmed_bookings(self):
        self.client.force_login(self.owner)

        response = self.client.delete(
            reverse('api-item-delete', kwargs={'slug': self.item.slug})
        )

        self.assertEqual(response.status_code, 204)
        self.assertFalse(RentalItem.objects.filter(pk=self.item.pk).exists())

    def test_owner_cannot_delete_listing_with_active_confirmed_or_disputed_bookings(self):
        self.client.force_login(self.owner)

        for booking_status in ('active', 'confirmed', 'disputed'):
            with self.subTest(status=booking_status):
                Booking.objects.create(
                    renter=self.renter,
                    item=self.item,
                    owner=self.owner,
                    start_date=timezone.localdate(),
                    end_date=timezone.localdate() + timedelta(days=1),
                    total_price='20.00',
                    status=booking_status,
                )

                response = self.client.delete(
                    reverse('api-item-delete', kwargs={'slug': self.item.slug})
                )

                self.assertEqual(response.status_code, 400, response.content)
                self.assertTrue(RentalItem.objects.filter(pk=self.item.pk).exists())


class VerificationApprovalApiTests(TestCase):
    def test_approval_updates_all_verification_flags(self):
        admin = User.objects.create_user(
            username='apiadmin@example.com',
            email='apiadmin@example.com',
            password='StrongPass123!',
            is_staff=True,
        )
        user = User.objects.create_user(
            username='pending@example.com',
            email='pending@example.com',
            password='StrongPass123!',
        )
        UserProfile.objects.create(user=user)
        verification_request = VerificationRequest.objects.create(
            user=user,
            status='pending',
        )

        self.client.force_login(admin)
        response = self.client.post(
            reverse(
                'api-admin-verification-request-action',
                kwargs={'pk': verification_request.pk, 'action': 'approve'},
            )
        )

        self.assertEqual(response.status_code, 200)
        user.refresh_from_db()
        user.profile.refresh_from_db()
        self.assertTrue(user.is_identity_verified)
        self.assertTrue(user.is_verified)
        self.assertTrue(user.profile.id_verified)
        self.assertTrue(user.profile.identity_verified)

    def test_admin_action_requires_csrf_for_session_authenticated_staff(self):
        admin = User.objects.create_user(
            username='csrf-admin@example.com',
            email='csrf-admin@example.com',
            password='StrongPass123!',
            is_staff=True,
        )
        user = User.objects.create_user(
            username='csrf-pending@example.com',
            email='csrf-pending@example.com',
            password='StrongPass123!',
        )
        verification_request = VerificationRequest.objects.create(user=user)
        client = Client(enforce_csrf_checks=True)
        client.force_login(admin)
        action_url = reverse(
            'api-admin-verification-request-action',
            kwargs={'pk': verification_request.pk, 'action': 'approve'},
        )

        rejected_response = client.post(action_url)
        self.assertEqual(rejected_response.status_code, 403)

        csrf_response = client.get(reverse('api-csrf-token'))
        response = client.post(
            action_url,
            HTTP_X_CSRFTOKEN=csrf_response.json()['csrfToken'],
        )

        self.assertEqual(response.status_code, 200)


class IdentityVerificationApiTests(TestCase):
    def setUp(self):
        self.media_directory = TemporaryDirectory()
        self.override = override_settings(MEDIA_ROOT=self.media_directory.name)
        self.override.enable()
        self.document_field = VerificationRequest._meta.get_field('document')
        self.original_document_storage = self.document_field.storage
        self.document_field.storage = FileSystemStorage(location=self.media_directory.name)

    def tearDown(self):
        self.document_field.storage = self.original_document_storage
        self.override.disable()
        self.media_directory.cleanup()

    def make_image(self):
        image_buffer = BytesIO()
        Image.new('RGB', (1, 1), color='orange').save(image_buffer, format='PNG')
        return SimpleUploadedFile(
            'identity.png',
            image_buffer.getvalue(),
            content_type='image/png',
        )

    def make_oversized_image(self):
        image = self.make_image()
        content = image.read()
        content += b' ' * (MAX_IMAGE_UPLOAD_SIZE + 1 - len(content))
        return SimpleUploadedFile('large-identity.png', content, content_type='image/png')

    def test_authenticated_user_can_submit_identity_document_for_review(self):
        user = User.objects.create_user(
            username='identity@example.com',
            email='identity@example.com',
            password='StrongPass123!',
        )
        self.client.force_login(user)

        response = self.client.post(
            reverse('api-verify-identity'),
            {'id_type': 'passport', 'document': self.make_image()},
        )

        self.assertEqual(response.status_code, 201, response.content)
        self.assertEqual(response.json()['status_display'], 'Pending Admin Review')
        verification_request = VerificationRequest.objects.get(user=user, status='pending')
        self.assertTrue(verification_request.document.name)
        user.profile.refresh_from_db()
        self.assertEqual(user.profile.id_type, 'passport')

    def test_identity_submission_requires_authentication(self):
        response = self.client.post(
            reverse('api-verify-identity'),
            {'id_type': 'passport', 'document': self.make_image()},
        )

        self.assertEqual(response.status_code, 403)
        self.assertEqual(VerificationRequest.objects.count(), 0)

    def test_identity_submission_rejects_corrupted_document(self):
        user = User.objects.create_user(
            username='corrupted-identity@example.com',
            email='corrupted-identity@example.com',
            password='StrongPass123!',
        )
        self.client.force_login(user)

        response = self.client.post(
            reverse('api-verify-identity'),
            {
                'id_type': 'passport',
                'document': SimpleUploadedFile(
                    'broken.png',
                    b'not an image',
                    content_type='image/png',
                ),
            },
        )

        self.assertEqual(response.status_code, 400, response.content)
        self.assertIn('document', response.json())
        self.assertEqual(VerificationRequest.objects.filter(user=user).count(), 0)

    def test_identity_submission_rejects_document_larger_than_five_megabytes(self):
        user = User.objects.create_user(
            username='large-identity@example.com',
            email='large-identity@example.com',
            password='StrongPass123!',
        )
        self.client.force_login(user)

        response = self.client.post(
            reverse('api-verify-identity'),
            {'id_type': 'passport', 'document': self.make_oversized_image()},
        )

        self.assertEqual(response.status_code, 400, response.content)
        self.assertIn('5 MB', str(response.json()))
        self.assertEqual(VerificationRequest.objects.filter(user=user).count(), 0)

    def test_user_with_pending_request_receives_pending_status_again(self):
        user = User.objects.create_user(
            username='pending-identity@example.com',
            email='pending-identity@example.com',
            password='StrongPass123!',
        )
        VerificationRequest.objects.create(
            user=user,
            document=self.make_image(),
        )
        self.client.force_login(user)

        response = self.client.post(
            reverse('api-verify-identity'),
            {'id_type': 'passport', 'document': self.make_image()},
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['status_display'], 'Pending Admin Review')
        self.assertEqual(VerificationRequest.objects.filter(user=user, status='pending').count(), 1)

    def test_current_user_includes_pending_identity_verification_status(self):
        user = User.objects.create_user(
            username='current-pending@example.com',
            email='current-pending@example.com',
            password='StrongPass123!',
        )
        VerificationRequest.objects.create(user=user)
        self.client.force_login(user)

        response = self.client.get(reverse('api-current-user'))

        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(response.json()['user']['identity_verification_status'], 'pending')


class AuthenticationThrottleApiTests(TestCase):
    def setUp(self):
        cache.clear()
        self.client = APIClient()

    def tearDown(self):
        cache.clear()

    def assert_endpoint_is_throttled(self, url, data, remote_addr):
        self.client.defaults['REMOTE_ADDR'] = remote_addr
        for _ in range(5):
            response = self.client.post(url, data)
            self.assertNotEqual(response.status_code, 429, response.content)

        response = self.client.post(url, data)
        self.assertEqual(response.status_code, 429, response.content)

    def test_login_endpoint_is_rate_limited(self):
        self.assert_endpoint_is_throttled(
            reverse('api-login'),
            {'email': 'unknown@example.com', 'password': 'wrong-password'},
            '198.51.100.11',
        )

    def test_signup_endpoint_is_rate_limited(self):
        self.assert_endpoint_is_throttled(
            reverse('api-signup'),
            {},
            '198.51.100.12',
        )

    def test_email_verification_code_endpoint_is_rate_limited(self):
        self.assert_endpoint_is_throttled(
            reverse('api-verify-email'),
            {'email': 'unknown@example.com', 'otp_code': '000000'},
            '198.51.100.13',
        )

    def test_resend_verification_endpoint_is_rate_limited(self):
        self.assert_endpoint_is_throttled(
            reverse('api-resend-verification-code'),
            {'email': 'unknown@example.com'},
            '198.51.100.14',
        )


class IdentityDocumentAccessApiTests(TestCase):
    def setUp(self):
        self.private_directory = TemporaryDirectory()
        self.document_field = VerificationRequest._meta.get_field('document')
        self.profile_document_field = UserProfile._meta.get_field('id_document')
        self.original_document_storage = self.document_field.storage
        self.original_profile_document_storage = self.profile_document_field.storage
        self.test_storage = FileSystemStorage(location=self.private_directory.name)
        self.document_field.storage = self.test_storage
        self.profile_document_field.storage = self.test_storage
        self.document_responses = []

        self.owner = User.objects.create_user(
            username='document-owner@example.com',
            email='document-owner@example.com',
            password='StrongPass123!',
        )
        self.other_user = User.objects.create_user(
            username='document-other@example.com',
            email='document-other@example.com',
            password='StrongPass123!',
        )
        self.admin = User.objects.create_user(
            username='document-admin@example.com',
            email='document-admin@example.com',
            password='StrongPass123!',
            is_staff=True,
        )
        self.verification_request = VerificationRequest.objects.create(
            user=self.owner,
            document=self.make_image('private-id.png'),
        )

    def tearDown(self):
        for response in self.document_responses:
            response.close()
        self.document_field.storage = self.original_document_storage
        self.profile_document_field.storage = self.original_profile_document_storage
        self.private_directory.cleanup()

    def make_image(self, name):
        image_buffer = BytesIO()
        Image.new('RGB', (1, 1), color='orange').save(image_buffer, format='PNG')
        return SimpleUploadedFile(name, image_buffer.getvalue(), content_type='image/png')

    def document_url(self):
        return reverse(
            'api-verification-request-document',
            kwargs={'pk': self.verification_request.pk},
        )

    def get_document(self, url=None):
        response = self.client.get(url or self.document_url())
        self.document_responses.append(response)
        return response

    def test_identity_document_is_not_available_to_anonymous_users(self):
        response = self.get_document()

        self.assertEqual(response.status_code, 403)

    def test_private_storage_does_not_expose_a_public_url(self):
        with self.assertRaises(ValueError):
            self.original_document_storage.url(self.verification_request.document.name)

    def test_uploader_can_view_document_with_private_response_headers(self):
        self.client.force_login(self.owner)

        response = self.get_document()

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response['Content-Type'], 'image/png')
        self.assertEqual(response['Cache-Control'], 'private, no-store')
        self.assertEqual(response['X-Content-Type-Options'], 'nosniff')
        self.assertTrue(
            b''.join(response.streaming_content).startswith(b'\x89PNG\r\n\x1a\n')
        )

    def test_other_user_cannot_view_document_but_staff_can(self):
        self.client.force_login(self.other_user)
        denied_response = self.get_document()
        self.assertEqual(denied_response.status_code, 403)

        self.client.force_login(self.admin)
        allowed_response = self.get_document()
        self.assertEqual(allowed_response.status_code, 200)

    def test_admin_serializer_links_to_authorized_endpoint(self):
        self.client.force_login(self.admin)

        response = self.client.get(reverse('api-admin-verification-requests'))

        self.assertEqual(response.status_code, 200)
        result = response.json()['results'][0]
        self.assertTrue(result['document'].endswith(self.document_url()))
        self.assertNotIn('/media/', result['document'])

    def test_profile_identity_document_can_be_viewed_by_its_uploader(self):
        profile = UserProfile.objects.create(
            user=self.owner,
            id_document=self.make_image('profile-id.png'),
        )
        self.client.force_login(self.owner)

        response = self.get_document(
            reverse('api-profile-identity-document', kwargs={'pk': profile.pk})
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response['Content-Type'], 'image/png')


class BookingApiTests(TestCase):
    def setUp(self):
        self.media_directory = TemporaryDirectory()
        self.override = override_settings(MEDIA_ROOT=self.media_directory.name)
        self.override.enable()
        self.owner = User.objects.create_user(
            username='booking-owner@example.com',
            email='booking-owner@example.com',
            password='StrongPass123!',
        )
        self.renter = User.objects.create_user(
            username='booking-renter@example.com',
            email='booking-renter@example.com',
            password='StrongPass123!',
            is_identity_verified=True,
        )
        self.other_renter = User.objects.create_user(
            username='other-renter@example.com',
            email='other-renter@example.com',
            password='StrongPass123!',
            is_identity_verified=True,
        )
        self.item = RentalItem.objects.create(
            owner=self.owner,
            title='Rental Camera',
            slug='rental-camera',
            description='Camera for rent',
            price_per_day='15.00',
            location='Main Street',
            city='Metro City',
            state='Metro State',
            image1=SimpleUploadedFile('camera.png', b'image-data', content_type='image/png'),
        )
        self.start_date = timezone.localdate() + timedelta(days=3)
        self.end_date = self.start_date + timedelta(days=2)

    def tearDown(self):
        self.override.disable()
        self.media_directory.cleanup()

    def post_booking(self, **data):
        return self.client.post(reverse('api-booking-create'), data)

    def test_identity_verified_user_can_create_booking_and_price_is_snapshotted(self):
        self.client.force_login(self.renter)

        response = self.post_booking(
            item_id=str(self.item.pk),
            start_date=self.start_date.isoformat(),
            end_date=self.end_date.isoformat(),
        )

        self.assertEqual(response.status_code, 201, response.content)
        booking = Booking.objects.get()
        self.assertEqual(booking.total_price, 45)
        self.assertEqual(response.json()['total_price'], '45.00')
        notification = Notification.objects.get(booking=booking)
        self.assertEqual(notification.recipient, self.owner)
        self.assertEqual(notification.notification_type, 'booking_requested')

        self.item.price_per_day = '99.00'
        self.item.save()
        booking.refresh_from_db()
        self.assertEqual(booking.total_price, 45)

    def test_booking_can_reference_item_by_slug(self):
        self.client.force_login(self.renter)

        response = self.post_booking(
            slug=self.item.slug,
            start_date=self.start_date.isoformat(),
            end_date=self.end_date.isoformat(),
            handover_method='third_party_courier',
        )

        self.assertEqual(response.status_code, 201, response.content)
        self.assertEqual(Booking.objects.get().item, self.item)
        self.assertEqual(Booking.objects.get().handover_method, 'third_party_courier')
        self.assertEqual(
            response.json()['handover_method_display'],
            'Third-Party Courier (Lalamove/Grab)',
        )

    def test_item_detail_includes_pending_confirmed_active_and_disputed_booked_dates(self):
        expected = []
        for index, booking_status in enumerate(('pending', 'confirmed', 'active', 'disputed')):
            start_date = self.start_date + timedelta(days=index * 3)
            end_date = start_date + timedelta(days=1)
            Booking.objects.create(
                renter=self.renter,
                item=self.item,
                owner=self.owner,
                start_date=start_date,
                end_date=end_date,
                total_price='30.00',
                status=booking_status,
            )
            expected.append({
                'start_date': start_date.isoformat(),
                'end_date': end_date.isoformat(),
            })

        Booking.objects.create(
            renter=self.renter,
            item=self.item,
            owner=self.owner,
            start_date=self.start_date + timedelta(days=12),
            end_date=self.start_date + timedelta(days=13),
            total_price='30.00',
            status='completed',
        )

        response = self.client.get(
            reverse('api-item-detail', kwargs={'pk': self.item.pk})
        )

        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(response.json()['booked_dates'], expected)

    def test_past_start_date_is_rejected(self):
        self.client.force_login(self.renter)
        past_date = timezone.localdate() - timedelta(days=1)

        response = self.post_booking(
            item_id=str(self.item.pk),
            start_date=past_date.isoformat(),
            end_date=(past_date + timedelta(days=1)).isoformat(),
        )

        self.assertEqual(response.status_code, 400)
        self.assertIn('start_date', response.json())
        self.assertEqual(Booking.objects.count(), 0)

    def test_overlapping_pending_booking_is_rejected(self):
        Booking.objects.create(
            renter=self.other_renter,
            item=self.item,
            owner=self.owner,
            start_date=self.start_date,
            end_date=self.end_date,
            total_price='45.00',
            status='pending',
        )
        self.client.force_login(self.renter)

        response = self.post_booking(
            item_id=str(self.item.pk),
            start_date=(self.start_date + timedelta(days=1)).isoformat(),
            end_date=(self.end_date + timedelta(days=1)).isoformat(),
        )

        self.assertEqual(response.status_code, 400)
        self.assertIn('already booked', str(response.json()).lower())
        self.assertEqual(Booking.objects.count(), 1)

    def test_overlapping_disputed_booking_is_rejected(self):
        Booking.objects.create(
            renter=self.other_renter,
            item=self.item,
            owner=self.owner,
            start_date=self.start_date,
            end_date=self.end_date,
            total_price='45.00',
            status='disputed',
        )
        self.client.force_login(self.renter)

        response = self.post_booking(
            item_id=str(self.item.pk),
            start_date=(self.start_date + timedelta(days=1)).isoformat(),
            end_date=(self.end_date + timedelta(days=1)).isoformat(),
        )

        self.assertEqual(response.status_code, 400)
        self.assertIn('already booked', str(response.json()).lower())
        self.assertEqual(Booking.objects.count(), 1)

    def test_owner_cannot_book_their_own_item(self):
        self.owner.is_identity_verified = True
        self.owner.save(update_fields=['is_identity_verified'])
        self.client.force_login(self.owner)

        response = self.post_booking(
            item_id=str(self.item.pk),
            start_date=self.start_date.isoformat(),
            end_date=self.end_date.isoformat(),
        )

        self.assertEqual(response.status_code, 400)
        self.assertIn('own item', str(response.json()).lower())
        self.assertEqual(Booking.objects.count(), 0)

    def test_my_rentals_includes_rented_and_owned_item_bookings(self):
        Booking.objects.create(
            renter=self.renter,
            item=self.item,
            owner=self.owner,
            start_date=self.start_date,
            end_date=self.end_date,
            total_price='45.00',
        )
        incoming_item = RentalItem.objects.create(
            owner=self.renter,
            title='Renter Owned Item',
            slug='renter-owned-item',
            description='Another item',
            price_per_day='20.00',
            location='Oak Avenue',
            city='Metro City',
            state='Metro State',
            image1=SimpleUploadedFile('item.png', b'image-data', content_type='image/png'),
        )
        Booking.objects.create(
            renter=self.other_renter,
            item=incoming_item,
            owner=self.renter,
            start_date=self.start_date,
            end_date=self.end_date,
            total_price='60.00',
        )
        self.client.force_login(self.renter)

        response = self.client.get(reverse('api-my-rentals'))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.json()['results']), 2)

    def create_pending_booking(self):
        return Booking.objects.create(
            renter=self.renter,
            item=self.item,
            owner=self.owner,
            start_date=self.start_date,
            end_date=self.end_date,
            total_price='45.00',
        )

    def patch_booking_status(self, booking, status_value):
        return self.client.patch(
            reverse('api-booking-status', kwargs={'pk': booking.pk}),
            data=json.dumps({'status': status_value}),
            content_type='application/json',
        )

    def test_owner_can_confirm_pending_booking(self):
        booking = self.create_pending_booking()
        self.client.force_login(self.owner)

        response = self.patch_booking_status(booking, 'confirmed')

        self.assertEqual(response.status_code, 200, response.content)
        booking.refresh_from_db()
        self.assertEqual(booking.status, 'confirmed')
        self.assertIsNotNone(booking.confirmed_at)
        notification = Notification.objects.get(booking=booking)
        self.assertEqual(notification.recipient, self.renter)
        self.assertEqual(notification.notification_type, 'booking_approved')

    def test_owner_can_reject_pending_booking(self):
        booking = self.create_pending_booking()
        self.client.force_login(self.owner)

        response = self.patch_booking_status(booking, 'rejected')

        self.assertEqual(response.status_code, 200, response.content)
        booking.refresh_from_db()
        self.assertEqual(booking.status, 'rejected')
        notification = Notification.objects.get(booking=booking)
        self.assertEqual(notification.recipient, self.renter)
        self.assertEqual(notification.notification_type, 'booking_rejected')

    def test_renter_cannot_update_booking_status(self):
        booking = self.create_pending_booking()
        self.client.force_login(self.renter)

        response = self.patch_booking_status(booking, 'confirmed')

        self.assertEqual(response.status_code, 403)
        booking.refresh_from_db()
        self.assertEqual(booking.status, 'pending')

    def test_owner_cannot_reject_a_confirmed_booking(self):
        booking = self.create_pending_booking()
        booking.status = 'confirmed'
        booking.save(update_fields=['status'])
        self.client.force_login(self.owner)

        response = self.patch_booking_status(booking, 'rejected')

        self.assertEqual(response.status_code, 403)
        booking.refresh_from_db()
        self.assertEqual(booking.status, 'confirmed')

    def test_renter_can_confirm_item_received(self):
        booking = self.create_pending_booking()
        booking.status = 'confirmed'
        booking.save(update_fields=['status'])
        self.client.force_login(self.renter)

        response = self.patch_booking_status(booking, 'active')

        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(response.json()['status'], 'active')
        booking.refresh_from_db()
        self.assertEqual(booking.status, 'active')
        notification = Notification.objects.get(booking=booking)
        self.assertEqual(notification.recipient, self.owner)
        self.assertEqual(notification.notification_type, 'item_received')

    def test_renter_can_report_not_delivered(self):
        booking = self.create_pending_booking()
        booking.status = 'confirmed'
        booking.save(update_fields=['status'])
        self.client.force_login(self.renter)

        response = self.patch_booking_status(booking, 'disputed')

        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(response.json()['status'], 'disputed')
        booking.refresh_from_db()
        self.assertEqual(booking.status, 'disputed')
        notification = Notification.objects.get(booking=booking)
        self.assertEqual(notification.recipient, self.owner)
        self.assertEqual(notification.notification_type, 'booking_disputed')

    def test_owner_can_mark_active_booking_returned(self):
        booking = self.create_pending_booking()
        booking.status = 'active'
        booking.save(update_fields=['status'])
        self.client.force_login(self.owner)

        response = self.patch_booking_status(booking, 'completed')

        self.assertEqual(response.status_code, 200, response.content)
        booking.refresh_from_db()
        self.assertEqual(booking.status, 'completed')
        self.assertIsNotNone(booking.completed_at)

    def test_renter_cannot_mark_active_booking_returned(self):
        booking = self.create_pending_booking()
        booking.status = 'active'
        booking.save(update_fields=['status'])
        self.client.force_login(self.renter)

        response = self.patch_booking_status(booking, 'completed')

        self.assertEqual(response.status_code, 403)
        booking.refresh_from_db()
        self.assertEqual(booking.status, 'active')


class NotificationApiTests(TestCase):
    def setUp(self):
        self.owner = User.objects.create_user(
            username='notification-owner@example.com',
            email='notification-owner@example.com',
            password='StrongPass123!',
        )
        self.renter = User.objects.create_user(
            username='notification-renter@example.com',
            email='notification-renter@example.com',
            password='StrongPass123!',
        )
        self.item = RentalItem.objects.create(
            owner=self.owner,
            title='Notification Camera',
            slug='notification-camera',
            description='Camera for rent',
            price_per_day='15.00',
            location='Main Street',
            city='Metro City',
            state='Metro State',
            image1=SimpleUploadedFile('camera.png', b'image-data', content_type='image/png'),
        )
        self.booking = Booking.objects.create(
            renter=self.renter,
            item=self.item,
            owner=self.owner,
            start_date=timezone.localdate() + timedelta(days=1),
            end_date=timezone.localdate() + timedelta(days=2),
            total_price='30.00',
        )

    def create_notification(self, recipient, is_read=False):
        return Notification.objects.create(
            recipient=recipient,
            booking=self.booking,
            notification_type='booking_requested',
            message='A rental request was submitted.',
            is_read=is_read,
        )

    def test_notifications_endpoint_requires_authentication(self):
        response = self.client.get(reverse('api-notifications'))

        self.assertEqual(response.status_code, 403)

    def test_user_only_receives_their_own_notifications(self):
        own_notification = self.create_notification(self.renter)
        self.create_notification(self.owner)
        self.client.force_login(self.renter)

        response = self.client.get(reverse('api-notifications'))

        self.assertEqual(response.status_code, 200, response.content)
        results = response.json()['results']
        self.assertEqual([notification['id'] for notification in results], [own_notification.id])

    def test_mark_read_only_updates_authenticated_users_notifications(self):
        own_notification = self.create_notification(self.renter)
        other_notification = self.create_notification(self.owner)
        self.client.force_login(self.renter)

        response = self.client.post(reverse('api-notifications-mark-read'))

        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(response.json()['marked_read'], 1)
        own_notification.refresh_from_db()
        other_notification.refresh_from_db()
        self.assertTrue(own_notification.is_read)
        self.assertFalse(other_notification.is_read)