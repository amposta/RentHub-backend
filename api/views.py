from django.contrib.auth import get_user_model
from django.db import transaction
from django.db.models import Q
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import permissions, status
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.generics import CreateAPIView, ListAPIView, RetrieveAPIView
from rest_framework.response import Response
from rest_framework.views import APIView

from bookings.models import Booking, Notification
from marketplace.models import Category, RentalItem
from .serializers import (
    AdminBookingSerializer,
    BookingCreateSerializer,
    BookingStatusUpdateSerializer,
    CategorySerializer,
    NotificationSerializer,
    RentalItemDetailSerializer,
    RentalItemCreateSerializer,
    RentalItemSerializer,
    RentalItemUpdateSerializer,
)

User = get_user_model()
ITEM_SORT_OPTIONS = {
    'created_at',
    '-created_at',
    'price_per_day',
    '-price_per_day',
    'average_rating',
    '-average_rating',
    'title',
    '-title',
}


class CategoryListAPIView(ListAPIView):
    queryset = Category.objects.filter(is_active=True).order_by('display_order', 'name')
    serializer_class = CategorySerializer
    permission_classes = [permissions.AllowAny]


class RentalItemListAPIView(ListAPIView):
    serializer_class = RentalItemSerializer
    permission_classes = [permissions.AllowAny]

    def get_queryset(self):
        queryset = RentalItem.objects.filter(is_available=True).select_related('category', 'owner')
        category = self.request.query_params.get('category')
        query = self.request.query_params.get('q')
        city = self.request.query_params.get('city')
        condition = self.request.query_params.get('condition')
        min_price = self.request.query_params.get('min_price')
        max_price = self.request.query_params.get('max_price')
        sort = self.request.query_params.get('sort', '-created_at')
        if sort not in ITEM_SORT_OPTIONS:
            sort = '-created_at'

        if category:
            queryset = queryset.filter(category__slug=category)
        if query:
            queryset = queryset.filter(
                Q(title__icontains=query) |
                Q(description__icontains=query) |
                Q(location__icontains=query)
            )
        if city:
            queryset = queryset.filter(city__icontains=city)
        if condition:
            queryset = queryset.filter(condition=condition)
        if min_price:
            queryset = queryset.filter(price_per_day__gte=min_price)
        if max_price:
            queryset = queryset.filter(price_per_day__lte=max_price)

        return queryset.order_by(sort)


class RentalItemDetailAPIView(RetrieveAPIView):
    queryset = RentalItem.objects.select_related('category', 'owner').all()
    serializer_class = RentalItemDetailSerializer
    permission_classes = [permissions.AllowAny]
    lookup_field = 'id'
    lookup_url_kwarg = 'pk'


class RentalItemCreateAPIView(CreateAPIView):
    serializer_class = RentalItemCreateSerializer
    permission_classes = [permissions.IsAuthenticated]

    def perform_create(self, serializer):
        if not self.request.user.is_identity_verified:
            raise PermissionDenied('Complete identity verification before creating a listing.')
        serializer.save(owner=self.request.user)

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        self.perform_create(serializer)
        item = serializer.instance
        output = RentalItemSerializer(item, context=self.get_serializer_context())
        headers = self.get_success_headers(output.data)
        return Response(output.data, status=status.HTTP_201_CREATED, headers=headers)


class MyListingsAPIView(ListAPIView):
    serializer_class = RentalItemSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        return (
            RentalItem.objects.filter(owner=self.request.user)
            .select_related('category', 'owner')
            .order_by('-created_at')
        )


class RentalItemUpdateAPIView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def patch(self, request, slug):
        item = get_object_or_404(RentalItem, slug=slug)
        if item.owner_id != request.user.id:
            raise PermissionDenied('Only the item owner can update this listing.')

        serializer = RentalItemUpdateSerializer(
            item,
            data=request.data,
            partial=True,
            context={'request': request},
        )
        serializer.is_valid(raise_exception=True)
        item = serializer.save()
        response_serializer = RentalItemSerializer(
            item,
            context={'request': request},
        )
        return Response(response_serializer.data, status=status.HTTP_200_OK)


class RentalItemDeleteAPIView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def delete(self, request, slug):
        with transaction.atomic():
            item = get_object_or_404(
                RentalItem.objects.select_for_update(),
                slug=slug,
            )
            if item.owner_id != request.user.id:
                raise PermissionDenied('Only the item owner can delete this listing.')
            if Booking.objects.filter(
                item=item,
                status__in=['active', 'confirmed', 'disputed'],
            ).exists():
                raise ValidationError(
                    {
                        'detail': (
                            'Listings with active, confirmed, or disputed bookings '
                            'cannot be deleted.'
                        )
                    }
                )
            item.delete()

        return Response(status=status.HTTP_204_NO_CONTENT)


class BookingCreateAPIView(CreateAPIView):
    serializer_class = BookingCreateSerializer
    permission_classes = [permissions.IsAuthenticated]

    def perform_create(self, serializer):
        item = serializer.validated_data['item']
        with transaction.atomic():
            item = RentalItem.objects.select_for_update().select_related('owner').get(pk=item.pk)
            has_conflict = Booking.objects.filter(
                item=item,
                status__in=['pending', 'confirmed', 'active', 'disputed'],
                start_date__lte=serializer.validated_data['end_date'],
                end_date__gte=serializer.validated_data['start_date'],
            ).exists()
            if has_conflict:
                raise ValidationError({'detail': 'The item is already booked for some or all of these dates.'})
            if item.owner_id == self.request.user.id:
                raise ValidationError({'item_id': 'You cannot request a rental for your own item.'})
            if not item.is_available:
                raise ValidationError({'item_id': 'This item is not currently available.'})
            serializer.validated_data['item'] = item
            booking = serializer.save()
            Notification.objects.create(
                recipient=booking.owner,
                booking=booking,
                notification_type='booking_requested',
                message=(
                    f'{booking.renter.get_full_name() or booking.renter.username} '
                    f'requested to rent {booking.item.title}.'
                ),
            )

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        self.perform_create(serializer)
        response_serializer = AdminBookingSerializer(
            serializer.instance,
            context=self.get_serializer_context(),
        )
        return Response(response_serializer.data, status=status.HTTP_201_CREATED)


class MyRentalsAPIView(ListAPIView):
    serializer_class = AdminBookingSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        return (
            Booking.objects.filter(Q(renter=self.request.user) | Q(owner=self.request.user))
            .select_related(
                'renter',
                'renter__profile',
                'owner',
                'owner__profile',
                'item',
                'item__owner',
                'item__owner__profile',
                'item__category',
            )
            .order_by('-created_at')
        )


class NotificationListAPIView(ListAPIView):
    serializer_class = NotificationSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        return Notification.objects.filter(
            recipient=self.request.user,
        ).select_related('booking').order_by('-created_at')


class NotificationMarkReadAPIView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request):
        marked_read = Notification.objects.filter(
            recipient=request.user,
            is_read=False,
        ).update(is_read=True)
        return Response({'marked_read': marked_read}, status=status.HTTP_200_OK)


class BookingStatusAPIView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def patch(self, request, pk):
        serializer = BookingStatusUpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        next_status = serializer.validated_data['status']

        with transaction.atomic():
            booking = get_object_or_404(
                Booking.objects.select_for_update(),
                pk=pk,
            )
            if booking.status == 'pending':
                if booking.owner_id != request.user.id:
                    raise PermissionDenied('Only the item owner can approve or reject this request.')
                allowed_statuses = {'confirmed', 'rejected'}
            elif booking.status == 'confirmed':
                if booking.renter_id != request.user.id:
                    raise PermissionDenied('Only the renter can confirm receipt or report non-delivery.')
                allowed_statuses = {'active', 'disputed'}
            elif booking.status == 'active':
                if booking.owner_id != request.user.id:
                    raise PermissionDenied('Only the item owner can mark this rental returned.')
                allowed_statuses = {'completed'}
            else:
                raise ValidationError({'status': 'This booking can no longer be updated.'})

            if next_status not in allowed_statuses:
                raise ValidationError(
                    {'status': 'That status transition is not allowed for this booking.'}
                )

            booking.status = next_status
            if next_status == 'confirmed':
                booking.confirmed_at = timezone.now()
            elif next_status == 'completed':
                booking.completed_at = timezone.now()
            booking.save(update_fields=['status', 'confirmed_at', 'completed_at', 'updated_at'])

            notification_details = {
                'confirmed': (
                    booking.renter,
                    'booking_approved',
                    f'Your rental request for {booking.item.title} was approved.',
                ),
                'rejected': (
                    booking.renter,
                    'booking_rejected',
                    f'Your rental request for {booking.item.title} was rejected.',
                ),
                'active': (
                    booking.owner,
                    'item_received',
                    f'The renter confirmed receipt of {booking.item.title}.',
                ),
                'disputed': (
                    booking.owner,
                    'booking_disputed',
                    f'The renter reported a non-delivery issue for {booking.item.title}.',
                ),
            }
            if next_status in notification_details:
                recipient, notification_type, message = notification_details[next_status]
                Notification.objects.create(
                    recipient=recipient,
                    booking=booking,
                    notification_type=notification_type,
                    message=message,
                )

        response_serializer = AdminBookingSerializer(
            booking,
            context={'request': request},
        )
        return Response(response_serializer.data, status=status.HTTP_200_OK)
