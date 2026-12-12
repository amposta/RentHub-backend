from django.contrib.auth import get_user_model
from rest_framework import serializers
from django.contrib.auth import authenticate
from accounts.models import UserProfile
from .validators import validate_uploaded_image

User = get_user_model()


class UserDetailSerializer(serializers.ModelSerializer):
    can_rent = serializers.ReadOnlyField()
    can_list_items = serializers.ReadOnlyField()
    identity_verification_status = serializers.SerializerMethodField()

    class Meta:
        model = User
        fields = [
            'id',
            'username',
            'email',
            'first_name',
            'last_name',
            'avatar',
            'is_verified',
            'is_identity_verified',
            'identity_verification_status',
            'is_payout_connected',
            'stripe_account_id',
            'can_rent',
            'can_list_items',
            'is_staff',
            'is_superuser',
            'overall_rating',
        ]

    def get_identity_verification_status(self, obj):
        if obj.is_identity_verified:
            return 'approved'
        return (
            obj.verification_requests.order_by('-submitted_at')
            .values_list('status', flat=True)
            .first()
            or 'not_submitted'
        )


class SignupSerializer(serializers.ModelSerializer):
    password = serializers.CharField(write_only=True, min_length=8)
    password_confirm = serializers.CharField(write_only=True, min_length=8)

    class Meta:
        model = User
        fields = ['email', 'username', 'first_name', 'last_name', 'password', 'password_confirm']

    def validate(self, data):
        if data['password'] != data['password_confirm']:
            raise serializers.ValidationError({'password': 'Passwords do not match.'})
        return data

    def create(self, validated_data):
        validated_data.pop('password_confirm')
        password = validated_data.pop('password')
        user = User(**validated_data)
        user.set_password(password)
        user.save()
        return user


class LoginSerializer(serializers.Serializer):
    email = serializers.EmailField()
    password = serializers.CharField(write_only=True)

    def validate(self, data):
        email = data.get('email')
        password = data.get('password')

        if email and password:
            try:
                user = User.objects.get(email=email)
                if not user.is_active or not user.is_email_verified:
                    raise serializers.ValidationError(
                        {'non_field_errors': ['Account not verified. Please verify your email before signing in.']}
                    )
                user_auth = authenticate(username=user.username, password=password)
                if not user_auth:
                    raise serializers.ValidationError({'non_field_errors': ['Invalid email or password.']})
                data['user'] = user_auth
            except User.DoesNotExist:
                raise serializers.ValidationError({'non_field_errors': ['Invalid email or password.']})
        else:
            raise serializers.ValidationError({'non_field_errors': ['Must include "email" and "password".']})

        return data


class IdentityVerificationSerializer(serializers.Serializer):
    id_type = serializers.ChoiceField(choices=UserProfile.ID_TYPE_CHOICES)
    document = serializers.ImageField(validators=[validate_uploaded_image])
