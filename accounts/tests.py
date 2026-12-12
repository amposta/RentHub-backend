from django.core import mail
from django.core.management import call_command
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from django.utils.http import urlencode
from django.contrib.auth.tokens import default_token_generator
from django.utils.encoding import force_bytes
from django.utils.http import urlsafe_base64_encode

from .models import CustomUser, EmailVerificationToken


class EmailOtpVerificationTests(TestCase):
    def test_logout_endpoint_succeeds_without_authentication(self):
        response = self.client.post(reverse('api-logout'))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['message'], 'Logged out successfully')

    def test_api_signup_accepts_testserver_host(self):
        response = self.client.post(
            reverse('api-signup'),
            {
                'email': 'apitest@example.com',
                'username': 'apitest@example.com',
                'first_name': 'API',
                'last_name': 'Tester',
                'password': 'StrongPass123!',
                'password_confirm': 'StrongPass123!',
            },
            content_type='application/json',
        )

        self.assertEqual(response.status_code, 201)
        self.assertTrue(CustomUser.objects.filter(email='apitest@example.com').exists())

    def test_api_login_rejects_unverified_user(self):
        CustomUser.objects.create_user(
            username='unverified@example.com',
            email='unverified@example.com',
            password='StrongPass123!',
            is_active=True,
            is_verified=False,
        )

        response = self.client.post(
            reverse('api-login'),
            {'email': 'unverified@example.com', 'password': 'StrongPass123!'},
            content_type='application/json',
        )

        self.assertEqual(response.status_code, 400)
        self.assertIn('verify your email', str(response.json()).lower())

    def test_api_verified_login_me_and_logout_flow(self):
        CustomUser.objects.create_user(
            username='verified@example.com',
            email='verified@example.com',
            password='StrongPass123!',
            is_active=True,
            is_verified=True,
        )

        login_response = self.client.post(
            reverse('api-login'),
            {'email': 'verified@example.com', 'password': 'StrongPass123!'},
            content_type='application/json',
        )

        self.assertEqual(login_response.status_code, 200)
        self.assertEqual(login_response.json()['user']['email'], 'verified@example.com')

        current_user_response = self.client.get(reverse('api-current-user'))
        self.assertEqual(current_user_response.status_code, 200)
        self.assertEqual(current_user_response.json()['user']['email'], 'verified@example.com')

        logout_response = self.client.post(reverse('api-logout'))
        self.assertEqual(logout_response.status_code, 200)

        current_user_response = self.client.get(reverse('api-current-user'))
        self.assertIsNone(current_user_response.json()['user'])

    def test_authenticated_api_post_accepts_frontend_csrf_token(self):
        user = CustomUser.objects.create_user(
            username='csrf@example.com',
            email='csrf@example.com',
            password='StrongPass123!',
            is_active=True,
            is_verified=True,
        )
        client = Client(enforce_csrf_checks=True)
        frontend_origin = 'http://127.0.0.1:3000'

        csrf_response = client.get(reverse('api-csrf-token'), HTTP_ORIGIN=frontend_origin)
        self.assertEqual(csrf_response.status_code, 200)
        self.assertIn('csrftoken', csrf_response.cookies)

        token = csrf_response.json()['csrfToken']
        missing_token_login_response = client.post(
            reverse('api-login'),
            {'email': user.email, 'password': 'StrongPass123!'},
            content_type='application/json',
            HTTP_ORIGIN=frontend_origin,
        )
        self.assertEqual(missing_token_login_response.status_code, 403)

        login_response = client.post(
            reverse('api-login'),
            {'email': user.email, 'password': 'StrongPass123!'},
            content_type='application/json',
            HTTP_ORIGIN=frontend_origin,
            HTTP_X_CSRFTOKEN=token,
        )
        self.assertEqual(login_response.status_code, 200)

        csrf_response = client.get(reverse('api-csrf-token'), HTTP_ORIGIN=frontend_origin)
        token = csrf_response.json()['csrfToken']
        missing_token_response = client.post(
            reverse('api-resend-verification-code'),
            {'email': user.email},
            content_type='application/json',
            HTTP_ORIGIN=frontend_origin,
        )
        self.assertEqual(missing_token_response.status_code, 403)

        response = client.post(
            reverse('api-resend-verification-code'),
            {'email': user.email},
            content_type='application/json',
            HTTP_ORIGIN=frontend_origin,
            HTTP_X_CSRFTOKEN=token,
        )

        self.assertEqual(response.status_code, 200)

    def test_signup_sends_otp_and_creates_unverified_user(self):
        response = self.client.post(
            reverse('accounts:signup'),
            {
                'first_name': 'Ada',
                'last_name': 'Lovelace',
                'email': 'ada@example.com',
                'phone': '1234567890',
                'password1': 'StrongPass123!',
                'password2': 'StrongPass123!',
            },
            follow=False,
        )

        self.assertEqual(response.status_code, 302)
        user = CustomUser.objects.get(email='ada@example.com')
        self.assertTrue(user.is_active)
        self.assertFalse(user.is_email_verified)
        self.assertTrue(EmailVerificationToken.objects.filter(user=user).exists())
        self.assertEqual(len(mail.outbox), 1)

    def test_verifying_with_correct_otp_activates_user(self):
        user = CustomUser.objects.create_user(
            username='tester@example.com',
            email='tester@example.com',
            password='StrongPass123!',
            first_name='Test',
            last_name='User',
            is_active=False,
            is_verified=False,
        )
        token = EmailVerificationToken.objects.create(user=user, otp_code='123456')

        response = self.client.post(
            reverse('accounts:verify_email_code'),
            {'email': user.email, 'otp_code': '123456'},
            follow=False,
        )

        self.assertEqual(response.status_code, 302)
        user.refresh_from_db()
        self.assertTrue(user.is_active)
        self.assertTrue(user.is_email_verified)
        token.refresh_from_db()
        self.assertTrue(token.used)

    @override_settings(EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend')
    def test_resend_verification_code_sends_new_otp(self):
        user = CustomUser.objects.create_user(
            username='resend@example.com',
            email='resend@example.com',
            password='StrongPass123!',
            first_name='Resend',
            last_name='User',
            is_active=False,
            is_verified=False,
        )
        EmailVerificationToken.objects.create(user=user, otp_code='111111')
        mail.outbox = []

        response = self.client.post(
            reverse('accounts:resend_verification_code'),
            {'email': user.email},
            follow=False,
        )

        self.assertEqual(response.status_code, 302)
        expected_url = f"{reverse('accounts:verify_email_code')}?{urlencode({'email': user.email})}"
        self.assertEqual(response.url, expected_url)
        self.assertEqual(EmailVerificationToken.objects.filter(user=user).count(), 2)
        self.assertEqual(len(mail.outbox), 1)

    def test_verification_page_prefills_email_from_query_parameter(self):
        response = self.client.get(
            reverse('accounts:verify_email_code'),
            {'email': 'prefill+verification@example.com'},
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'value="prefill+verification@example.com"')

    @override_settings(EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend')
    def test_password_reset_sends_mail_to_known_active_user(self):
        user = CustomUser.objects.create_user(
            username='reset@example.com',
            email='reset@example.com',
            password='OldPass123!',
            is_active=True,
        )
        mail.outbox = []

        response = self.client.post(
            reverse('accounts:password_reset'),
            {'email': user.email},
            follow=False,
        )

        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.url, reverse('accounts:password_reset_done'))
        self.assertEqual(len(mail.outbox), 1)

    @override_settings(EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend')
    def test_password_reset_does_not_reveal_unknown_account(self):
        CustomUser.objects.create_user(
            username='known-reset@example.com',
            email='known-reset@example.com',
            password='OldPass123!',
            is_active=True,
        )
        mail.outbox = []

        known = self.client.post(
            reverse('accounts:password_reset'),
            {'email': 'known-reset@example.com'},
            follow=False,
        )
        unknown = self.client.post(
            reverse('accounts:password_reset'),
            {'email': 'unknown-reset@example.com'},
            follow=False,
        )

        self.assertEqual(known.status_code, 302)
        self.assertEqual(unknown.status_code, 302)
        self.assertEqual(known.url, unknown.url)
        self.assertEqual(len(mail.outbox), 1)

    def test_password_reset_confirm_changes_password(self):
        user = CustomUser.objects.create_user(
            username='confirm-reset@example.com',
            email='confirm-reset@example.com',
            password='OldPass123!',
            is_active=True,
        )
        uid = urlsafe_base64_encode(force_bytes(user.pk))
        token = default_token_generator.make_token(user)
        confirm_url = reverse(
            'accounts:password_reset_confirm',
            kwargs={'uidb64': uid, 'token': token},
        )

        entry_response = self.client.get(confirm_url, follow=False)
        self.assertEqual(entry_response.status_code, 302)

        set_password_url = entry_response.url
        response = self.client.post(
            set_password_url,
            {
                'new_password1': 'NewStrongPass123!',
                'new_password2': 'NewStrongPass123!',
            },
            follow=False,
        )

        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.url, reverse('accounts:password_reset_complete'))
        user.refresh_from_db()
        self.assertTrue(user.check_password('NewStrongPass123!'))

    def test_login_redirects_customer_to_home(self):
        user = CustomUser.objects.create_user(
            username='customer@example.com',
            email='customer@example.com',
            password='StrongPass123!',
            first_name='Customer',
            last_name='User',
            role='CUSTOMER',
            is_active=True,
            is_email_verified=True,
        )

        response = self.client.post(
            reverse('accounts:login'),
            {'email': user.email, 'password': 'StrongPass123!'},
            follow=False,
        )

        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.url, '/')

    def test_create_superuser_sets_admin_role_and_flags(self):
        call_command(
            'create_superuser',
            email='admin-regression@example.com',
            password='StrongPass123!',
            first_name='Admin',
            last_name='Regression',
        )

        user = CustomUser.objects.get(email='admin-regression@example.com')
        self.assertEqual(user.role, 'SYSTEM_ADMIN')
        self.assertTrue(user.is_staff)
        self.assertTrue(user.is_superuser)

    def test_admin_middleware_accepts_superuser_by_admin_flags(self):
        user = CustomUser.objects.create_superuser(
            username='superuser-middleware@example.com',
            email='superuser-middleware@example.com',
            password='StrongPass123!',
            role='CUSTOMER',
        )
        self.client.force_login(user)

        response = self.client.get('/admin/', follow=False)

        self.assertEqual(response.status_code, 200)

    def test_owner_routes_are_blocked_for_unverified_users(self):
        user = CustomUser.objects.create_user(
            username='owner@example.com',
            email='owner@example.com',
            password='StrongPass123!',
            first_name='Owner',
            last_name='User',
            role='CLIENT_ADMIN',
            is_active=True,
            is_email_verified=False,
        )
        self.client.force_login(user)

        response = self.client.get('/owner/dashboard/', follow=False)

        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.url, reverse('accounts:login'))
