from django.conf import settings
from django.contrib.auth import get_user_model, login, logout
from django.middleware.csrf import get_token
from django.utils.decorators import method_decorator
from django.views.decorators.csrf import csrf_exempt, csrf_protect, ensure_csrf_cookie
from rest_framework import permissions, status
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.response import Response
from rest_framework.views import APIView
from .auth_serializers import (
    IdentityVerificationSerializer,
    SignupSerializer,
    LoginSerializer,
    UserDetailSerializer,
)
from .throttles import (
    LoginRateThrottle,
    ResendVerificationCodeRateThrottle,
    SignupRateThrottle,
    VerifyEmailCodeRateThrottle,
)
from accounts.models import EmailVerificationToken, UserProfile, VerificationRequest
from accounts.views import send_verification_email

User = get_user_model()


@method_decorator(ensure_csrf_cookie, name='dispatch')
class CsrfTokenAPIView(APIView):
    authentication_classes = []
    permission_classes = [permissions.AllowAny]

    def get(self, request, *args, **kwargs):
        return Response({'csrfToken': get_token(request)}, status=status.HTTP_200_OK)


@method_decorator(csrf_exempt, name='dispatch')
class SignupAPIView(APIView):
    permission_classes = [permissions.AllowAny]
    throttle_classes = [SignupRateThrottle]

    def post(self, request, *args, **kwargs):
        serializer = SignupSerializer(data=request.data)
        if serializer.is_valid():
            user = serializer.save()
            user.is_active = True
            user.is_verified = False
            user.save()
            UserProfile.objects.create(user=user)
            send_verification_email(request, user)
            user_serializer = UserDetailSerializer(user)
            return Response(
                {
                    'message': 'User registered successfully. A 6-digit verification code has been sent to your email.',
                    'user': user_serializer.data,
                },
                status=status.HTTP_201_CREATED,
            )
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)


@method_decorator(csrf_protect, name='dispatch')
class LoginAPIView(APIView):
    permission_classes = [permissions.AllowAny]
    throttle_classes = [LoginRateThrottle]

    def post(self, request, *args, **kwargs):
        serializer = LoginSerializer(data=request.data)
        if serializer.is_valid():
            user = serializer.validated_data['user']
            login(request, user, backend='django.contrib.auth.backends.ModelBackend')
            user_serializer = UserDetailSerializer(user)
            return Response(
                {'message': 'Logged in successfully', 'user': user_serializer.data},
                status=status.HTTP_200_OK,
            )
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)


@method_decorator(csrf_exempt, name='dispatch')
class LogoutAPIView(APIView):
    permission_classes = [permissions.AllowAny]

    def post(self, request, *args, **kwargs):
        logout(request)
        response = Response(
            {'message': 'Logged out successfully'},
            status=status.HTTP_200_OK,
        )
        response.delete_cookie(settings.SESSION_COOKIE_NAME)
        return response


@method_decorator(csrf_exempt, name='dispatch')
class VerifyEmailAPIView(APIView):
    permission_classes = [permissions.AllowAny]
    throttle_classes = [VerifyEmailCodeRateThrottle]

    def post(self, request, *args, **kwargs):
        email = request.data.get('email', '').strip()
        otp_code = request.data.get('otp_code', '').strip()

        if not email or not otp_code:
            return Response(
                {'detail': 'Email and verification code are required.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            user = User.objects.get(email=email)
        except User.DoesNotExist:
            return Response(
                {'detail': 'No account found for that email address.'},
                status=status.HTTP_404_NOT_FOUND,
            )

        verification_token = (
            EmailVerificationToken.objects.filter(user=user)
            .order_by('-created_at')
            .first()
        )

        if verification_token is None or verification_token.used or verification_token.is_expired():
            return Response(
                {'detail': 'That verification code is no longer valid. Please request a new code.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if verification_token.otp_code != otp_code:
            return Response(
                {'detail': 'The verification code is incorrect. Please try again.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        user.is_active = True
        user.is_verified = True
        user.save()

        if hasattr(user, 'profile'):
            user.profile.email_verified = True
            user.profile.save()

        verification_token.used = True
        verification_token.save()

        login(request, user, backend='django.contrib.auth.backends.ModelBackend')

        user_serializer = UserDetailSerializer(user)
        return Response(
            {'message': 'Email verified successfully.', 'user': user_serializer.data},
            status=status.HTTP_200_OK,
        )


@method_decorator(csrf_exempt, name='dispatch')
class ResendVerificationCodeAPIView(APIView):
    permission_classes = [permissions.AllowAny]
    throttle_classes = [ResendVerificationCodeRateThrottle]

    def post(self, request, *args, **kwargs):
        email = request.data.get('email', '').strip()

        if not email:
            return Response(
                {'detail': 'Email address is required.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            user = User.objects.get(email=email)
        except User.DoesNotExist:
            return Response(
                {'detail': 'No account found for that email address.'},
                status=status.HTTP_404_NOT_FOUND,
            )

        if user.is_active and user.is_verified:
            return Response(
                {'message': 'This account is already verified.'},
                status=status.HTTP_200_OK,
            )

        EmailVerificationToken.objects.filter(user=user).update(used=True)
        send_verification_email(request, user)

        return Response(
            {'message': 'A fresh verification code was sent to your email.'},
            status=status.HTTP_200_OK,
        )


@method_decorator(csrf_exempt, name='dispatch')
class CurrentUserAPIView(APIView):
    permission_classes = [permissions.AllowAny]

    def get(self, request, *args, **kwargs):
        if request.user and request.user.is_authenticated:
            serializer = UserDetailSerializer(request.user)
            return Response({'user': serializer.data}, status=status.HTTP_200_OK)
        return Response({'user': None}, status=status.HTTP_200_OK)


class IdentityVerificationAPIView(APIView):
    permission_classes = [permissions.IsAuthenticated]
    parser_classes = [MultiPartParser, FormParser]

    def post(self, request, *args, **kwargs):
        if request.user.is_identity_verified:
            return Response(
                {'detail': 'Your identity is already verified.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        serializer = IdentityVerificationSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        verification_request = VerificationRequest.objects.filter(
            user=request.user,
            status='pending',
        ).first()
        if verification_request:
            return Response(
                {
                    'id': verification_request.id,
                    'status': verification_request.status,
                    'status_display': 'Pending Admin Review',
                    'submitted_at': verification_request.submitted_at,
                },
                status=status.HTTP_200_OK,
            )

        profile, _ = UserProfile.objects.get_or_create(user=request.user)
        profile.id_type = serializer.validated_data['id_type']
        profile.save(update_fields=['id_type', 'updated_at'])

        verification_request = VerificationRequest.objects.create(
            user=request.user,
            document=serializer.validated_data['document'],
        )
        return Response(
            {
                'id': verification_request.id,
                'status': verification_request.status,
                'status_display': 'Pending Admin Review',
                'submitted_at': verification_request.submitted_at,
            },
            status=status.HTTP_201_CREATED,
        )
