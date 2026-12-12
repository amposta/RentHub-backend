from uuid import UUID

from django.contrib.auth import get_user_model
from django.db.models import Q
from django.urls import reverse
from django.utils import timezone
from rest_framework import serializers
from rest_framework.exceptions import ValidationError
from accounts.models import VerificationRequest
from bookings.models import Booking, Notification
from marketplace.models import Category, RentalItem
from .validators import validate_uploaded_image

User = get_user_model()


class CategorySerializer(serializers.ModelSerializer):
    class Meta:
        model = Category
        fields = ['id', 'name', 'slug', 'description', 'icon']


class NotificationSerializer(serializers.ModelSerializer):
    notification_type_display = serializers.CharField(
        source='get_notification_type_display',
        read_only=True,
    )
    booking_id = serializers.IntegerField(read_only=True)

    class Meta:
        model = Notification
        fields = [
            'id',
            'notification_type',
            'notification_type_display',
            'message',
            'booking_id',
            'is_read',
            'created_at',
        ]


class ListingOwnerSerializer(serializers.ModelSerializer):
    class Meta:
        model = User
        fields = ['id', 'username', 'avatar', 'overall_rating']


class SimpleUserSerializer(serializers.ModelSerializer):
    can_rent = serializers.ReadOnlyField()
    can_list_items = serializers.ReadOnlyField()

    class Meta:
        model = User
        fields = [
            'id',
            'username',
            'email',
            'avatar',
            'is_verified',
            'is_identity_verified',
            'is_payout_connected',
            'can_rent',
            'can_list_items',
        ]


class RentalItemSerializer(serializers.ModelSerializer):
    category = CategorySerializer(read_only=True)
    owner = ListingOwnerSerializer(read_only=True)
    images = serializers.SerializerMethodField()
    main_image = serializers.SerializerMethodField()

    class Meta:
        model = RentalItem
        fields = [
            'id',
            'title',
            'slug',
            'description',
            'price_per_day',
            'security_deposit',
            'dynamic_attributes',
            'location',
            'city',
            'state',
            'condition',
            'is_available',
            'average_rating',
            'total_bookings',
            'created_at',
            'updated_at',
            'category',
            'owner',
            'main_image',
            'images',
        ]

    def get_images(self, obj):
        return [image.url for image in obj.get_images() if image]

    def get_main_image(self, obj):
        image = obj.get_main_image()
        return image.url if image else None


class RentalItemDetailSerializer(RentalItemSerializer):
    booked_dates = serializers.SerializerMethodField()

    class Meta(RentalItemSerializer.Meta):
        fields = RentalItemSerializer.Meta.fields + ['booked_dates']

    def get_booked_dates(self, obj):
        bookings = Booking.objects.filter(
            item=obj,
            status__in=['pending', 'confirmed', 'active', 'disputed'],
        ).order_by('start_date', 'end_date')
        return [
            {
                'start_date': start_date.isoformat(),
                'end_date': end_date.isoformat(),
            }
            for start_date, end_date in bookings.values_list('start_date', 'end_date')
        ]


class RentalItemCreateSerializer(serializers.ModelSerializer):
    category = serializers.PrimaryKeyRelatedField(queryset=Category.objects.filter(is_active=True))
    image1 = serializers.ImageField(validators=[validate_uploaded_image])

    class Meta:
        model = RentalItem
        fields = [
            'category',
            'title',
            'description',
            'price_per_day',
            'security_deposit',
            'location',
            'city',
            'state',
            'condition',
            'image1',
        ]


class RentalItemUpdateSerializer(RentalItemCreateSerializer):
    is_available = serializers.BooleanField(required=False)

    class Meta(RentalItemCreateSerializer.Meta):
        fields = RentalItemCreateSerializer.Meta.fields + ['is_available']
        extra_kwargs = {'image1': {'required': False}}


class AdminUserSerializer(serializers.ModelSerializer):
    can_rent = serializers.ReadOnlyField()
    can_list_items = serializers.ReadOnlyField()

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
            'is_payout_connected',
            'stripe_account_id',
            'can_rent',
            'can_list_items',
            'is_staff',
            'is_superuser',
            'date_joined',
        ]


class AdminVerificationRequestSerializer(serializers.ModelSerializer):
    user = SimpleUserSerializer(read_only=True)
    reviewed_by = SimpleUserSerializer(read_only=True)
    document = serializers.SerializerMethodField()

    class Meta:
        model = VerificationRequest
        fields = [
            'id',
            'user',
            'status',
            'document',
            'submitted_at',
            'reviewed_at',
            'reviewed_by',
            'admin_notes',
        ]

    def get_document(self, obj):
        url = reverse(
            'api-verification-request-document',
            kwargs={'pk': obj.pk},
        )
        request = self.context.get('request')
        return request.build_absolute_uri(url) if request else url


class AdminCategorySerializer(serializers.ModelSerializer):
    class Meta:
        model = Category
        fields = ['id', 'name', 'slug', 'description', 'icon', 'display_order', 'is_active', 'created_at']
        read_only_fields = ['created_at']


class AdminRentalItemSerializer(serializers.ModelSerializer):
    category = CategorySerializer(read_only=True)
    owner = SimpleUserSerializer(read_only=True)
    images = serializers.SerializerMethodField()
    main_image = serializers.SerializerMethodField()

    class Meta:
        model = RentalItem
        fields = [
            'id',
            'title',
            'slug',
            'description',
            'price_per_day',
            'security_deposit',
            'dynamic_attributes',
            'location',
            'city',
            'state',
            'condition',
            'is_available',
            'average_rating',
            'total_bookings',
            'created_at',
            'updated_at',
            'category',
            'owner',
            'main_image',
            'images',
        ]
        read_only_fields = ['slug', 'average_rating', 'total_bookings', 'created_at', 'updated_at', 'category', 'owner']

    def get_images(self, obj):
        return [image.url for image in obj.get_images() if image]

    def get_main_image(self, obj):
        image = obj.get_main_image()
        return image.url if image else None


class AdminBookingSerializer(serializers.ModelSerializer):
    renter = SimpleUserSerializer(read_only=True)
    owner = SimpleUserSerializer(read_only=True)
    item = AdminRentalItemSerializer(read_only=True)
    handover_method_display = serializers.CharField(
        source='get_handover_method_display',
        read_only=True,
    )

    class Meta:
        model = Booking
        fields = [
            'id',
            'renter',
            'owner',
            'item',
            'start_date',
            'end_date',
            'total_price',
            'status',
            'handover_method',
            'handover_method_display',
            'created_at',
            'updated_at',
            'confirmed_at',
            'completed_at',
            'special_requests',
        ]
        read_only_fields = ['created_at', 'updated_at', 'confirmed_at', 'completed_at', 'renter', 'owner', 'item', 'total_price']


class BookingCreateSerializer(serializers.Serializer):
    item_id = serializers.CharField(required=False)
    slug = serializers.SlugField(required=False)
    start_date = serializers.DateField()
    end_date = serializers.DateField()
    handover_method = serializers.ChoiceField(
        choices=Booking.HANDOVER_METHOD_CHOICES,
        default='self_pickup',
    )

    def validate(self, attrs):
        user = self.context['request'].user
        if not user.is_identity_verified:
            raise ValidationError({'detail': 'Identity verification is required to request a rental.'})

        item_id = attrs.get('item_id')
        slug = attrs.get('slug')
        if bool(item_id) == bool(slug):
            raise ValidationError({'item_id': 'Provide exactly one of item_id or slug.'})

        try:
            if item_id:
                item = RentalItem.objects.select_related('owner').get(pk=UUID(item_id))
            else:
                item = RentalItem.objects.select_related('owner').get(slug=slug)
        except (RentalItem.DoesNotExist, ValueError, TypeError):
            raise ValidationError({'item_id': 'The requested rental item was not found.'})

        start_date = attrs['start_date']
        end_date = attrs['end_date']
        if start_date < timezone.localdate():
            raise ValidationError({'start_date': 'Start date must be today or a future date.'})
        if end_date <= start_date:
            raise ValidationError({'end_date': 'End date must be after the start date.'})
        if item.owner_id == user.id:
            raise ValidationError({'item_id': 'You cannot request a rental for your own item.'})
        if not item.is_available:
            raise ValidationError({'item_id': 'This item is not currently available.'})
        if Booking.objects.filter(
            item=item,
            status__in=['pending', 'confirmed', 'active', 'disputed'],
            start_date__lte=end_date,
            end_date__gte=start_date,
        ).exists():
            raise ValidationError({'detail': 'The item is already booked for some or all of these dates.'})

        attrs.pop('item_id', None)
        attrs.pop('slug', None)
        attrs['item'] = item
        return attrs

    def create(self, validated_data):
        item = validated_data['item']
        start_date = validated_data['start_date']
        end_date = validated_data['end_date']
        rental_days = (end_date - start_date).days + 1
        return Booking.objects.create(
            renter=self.context['request'].user,
            owner=item.owner,
            item=item,
            start_date=start_date,
            end_date=end_date,
            total_price=item.price_per_day * rental_days,
            handover_method=validated_data['handover_method'],
        )


class BookingStatusUpdateSerializer(serializers.Serializer):
    status = serializers.ChoiceField(
        choices=['confirmed', 'rejected', 'active', 'disputed', 'completed']
    )
