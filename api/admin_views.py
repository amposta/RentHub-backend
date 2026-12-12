from django.contrib.auth import get_user_model
from django.http import FileResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone
from PIL import Image
from rest_framework import permissions, status
from rest_framework.exceptions import PermissionDenied
from rest_framework.generics import ListAPIView, ListCreateAPIView, RetrieveUpdateAPIView, RetrieveUpdateDestroyAPIView
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.models import UserProfile, VerificationRequest
from bookings.models import Booking
from marketplace.models import Category, RentalItem
from .serializers import (
    AdminUserSerializer,
    AdminVerificationRequestSerializer,
    AdminCategorySerializer,
    AdminRentalItemSerializer,
    AdminBookingSerializer,
)

User = get_user_model()


class IdentityDocumentAPIView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request, pk, document_type):
        if document_type == 'verification-request':
            record = get_object_or_404(
                VerificationRequest.objects.select_related('user'),
                pk=pk,
            )
            document = record.document
            owner_id = record.user_id
        else:
            record = get_object_or_404(
                UserProfile.objects.select_related('user'),
                pk=pk,
            )
            document = record.id_document
            owner_id = record.user_id

        if not (request.user.is_staff or request.user.pk == owner_id):
            raise PermissionDenied('You do not have permission to view this identity document.')
        if not document:
            return Response({'detail': 'Identity document not found.'}, status=status.HTTP_404_NOT_FOUND)

        document_file = document.open('rb')
        image = Image.open(document_file)
        image_format = image.format
        document_file.seek(0)
        response = FileResponse(
            document_file,
            content_type=Image.MIME.get(image_format, 'application/octet-stream'),
            as_attachment=False,
            filename=f'identity-document-{pk}.{image_format.lower()}',
        )
        response['Cache-Control'] = 'private, no-store'
        response['Pragma'] = 'no-cache'
        response['X-Content-Type-Options'] = 'nosniff'
        return response


class AdminUserListAPIView(ListAPIView):
    permission_classes = [permissions.IsAdminUser]
    queryset = User.objects.order_by('-date_joined')
    serializer_class = AdminUserSerializer

class AdminVerificationRequestListAPIView(ListAPIView):
    permission_classes = [permissions.IsAdminUser]
    queryset = VerificationRequest.objects.select_related('user', 'reviewed_by').order_by('-submitted_at')
    serializer_class = AdminVerificationRequestSerializer

class AdminVerificationRequestActionAPIView(APIView):
    permission_classes = [permissions.IsAdminUser]

    def post(self, request, pk, action):
        verification_request = get_object_or_404(VerificationRequest, pk=pk)

        if action == 'approve':
            verification_request.status = 'approved'
        elif action == 'reject':
            verification_request.status = 'rejected'
        else:
            return Response({'detail': 'Invalid action.'}, status=status.HTTP_400_BAD_REQUEST)

        verification_request.reviewed_by = request.user
        verification_request.reviewed_at = timezone.now()
        verification_request.save()

        if action == 'approve':
            if hasattr(verification_request.user, 'profile'):
                verification_request.user.profile.id_verified = True
                verification_request.user.profile.identity_verified = True
                verification_request.user.profile.save()
            verification_request.user.is_identity_verified = True
            verification_request.user.is_verified = True
            verification_request.user.save()

        serializer = AdminVerificationRequestSerializer(verification_request)
        return Response(serializer.data, status=status.HTTP_200_OK)

class AdminCategoryListCreateAPIView(ListCreateAPIView):
    permission_classes = [permissions.IsAdminUser]
    queryset = Category.objects.order_by('display_order', 'name')
    serializer_class = AdminCategorySerializer

class AdminCategoryRetrieveUpdateDestroyAPIView(RetrieveUpdateDestroyAPIView):
    permission_classes = [permissions.IsAdminUser]
    queryset = Category.objects.order_by('display_order', 'name')
    serializer_class = AdminCategorySerializer

class AdminRentalItemListAPIView(ListAPIView):
    permission_classes = [permissions.IsAdminUser]
    queryset = RentalItem.objects.select_related('category', 'owner').order_by('-created_at')
    serializer_class = AdminRentalItemSerializer

class AdminRentalItemRetrieveUpdateAPIView(RetrieveUpdateAPIView):
    permission_classes = [permissions.IsAdminUser]
    queryset = RentalItem.objects.select_related('category', 'owner').all()
    serializer_class = AdminRentalItemSerializer
    lookup_field = 'id'
    lookup_url_kwarg = 'pk'

class AdminBookingListAPIView(ListAPIView):
    permission_classes = [permissions.IsAdminUser]
    queryset = Booking.objects.select_related(
        'renter',
        'renter__profile',
        'owner',
        'owner__profile',
        'item',
        'item__owner',
        'item__owner__profile',
        'item__category',
    ).order_by('-created_at')
    serializer_class = AdminBookingSerializer

class AdminBookingRetrieveUpdateAPIView(RetrieveUpdateAPIView):
    permission_classes = [permissions.IsAdminUser]
    queryset = Booking.objects.select_related(
        'renter',
        'renter__profile',
        'owner',
        'owner__profile',
        'item',
        'item__owner',
        'item__owner__profile',
        'item__category',
    ).all()
    serializer_class = AdminBookingSerializer
