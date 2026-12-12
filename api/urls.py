from django.urls import path
from .views import (
    CategoryListAPIView,
    BookingCreateAPIView,
    BookingStatusAPIView,
    MyListingsAPIView,
    MyRentalsAPIView,
    NotificationListAPIView,
    NotificationMarkReadAPIView,
    RentalItemCreateAPIView,
    RentalItemDeleteAPIView,
    RentalItemDetailAPIView,
    RentalItemListAPIView,
    RentalItemUpdateAPIView,
)
from .auth_views import (
    CsrfTokenAPIView,
    SignupAPIView,
    LoginAPIView,
    LogoutAPIView,
    VerifyEmailAPIView,
    IdentityVerificationAPIView,
    ResendVerificationCodeAPIView,
    CurrentUserAPIView,
)
from .admin_views import (
    IdentityDocumentAPIView,
    AdminUserListAPIView,
    AdminVerificationRequestListAPIView,
    AdminVerificationRequestActionAPIView,
    AdminCategoryListCreateAPIView,
    AdminCategoryRetrieveUpdateDestroyAPIView,
    AdminRentalItemListAPIView,
    AdminRentalItemRetrieveUpdateAPIView,
    AdminBookingListAPIView,
    AdminBookingRetrieveUpdateAPIView,
)

urlpatterns = [
    # Auth endpoints
    path('auth/csrf/', CsrfTokenAPIView.as_view(), name='api-csrf-token'),
    path('auth/signup/', SignupAPIView.as_view(), name='api-signup'),
    path('auth/login/', LoginAPIView.as_view(), name='api-login'),
    path('auth/logout/', LogoutAPIView.as_view(), name='api-logout'),
    path('auth/verify-email/', VerifyEmailAPIView.as_view(), name='api-verify-email'),
    path('auth/verify-identity/', IdentityVerificationAPIView.as_view(), name='api-verify-identity'),
    path('auth/resend-verification-code/', ResendVerificationCodeAPIView.as_view(), name='api-resend-verification-code'),
    path('auth/me/', CurrentUserAPIView.as_view(), name='api-current-user'),
    
    # Marketplace endpoints
    path('categories/', CategoryListAPIView.as_view(), name='api-categories'),
    path('items/', RentalItemListAPIView.as_view(), name='api-items'),
    path('items/my-listings/', MyListingsAPIView.as_view(), name='api-my-listings'),
    path('items/create/', RentalItemCreateAPIView.as_view(), name='api-item-create'),
    path('items/<slug:slug>/update/', RentalItemUpdateAPIView.as_view(), name='api-item-update'),
    path('items/<slug:slug>/delete/', RentalItemDeleteAPIView.as_view(), name='api-item-delete'),
    path('items/<uuid:pk>/', RentalItemDetailAPIView.as_view(), name='api-item-detail'),
    path('bookings/create/', BookingCreateAPIView.as_view(), name='api-booking-create'),
    path('bookings/my-rentals/', MyRentalsAPIView.as_view(), name='api-my-rentals'),
    path('bookings/<int:pk>/status/', BookingStatusAPIView.as_view(), name='api-booking-status'),
    path('notifications/', NotificationListAPIView.as_view(), name='api-notifications'),
    path('notifications/mark-read/', NotificationMarkReadAPIView.as_view(), name='api-notifications-mark-read'),
    path(
        'identity-documents/verification-requests/<int:pk>/',
        IdentityDocumentAPIView.as_view(),
        {'document_type': 'verification-request'},
        name='api-verification-request-document',
    ),
    path(
        'identity-documents/profiles/<int:pk>/',
        IdentityDocumentAPIView.as_view(),
        {'document_type': 'profile'},
        name='api-profile-identity-document',
    ),

    # Admin endpoints
    path('admin/users/', AdminUserListAPIView.as_view(), name='api-admin-users'),
    path('admin/verification-requests/', AdminVerificationRequestListAPIView.as_view(), name='api-admin-verification-requests'),
    path('admin/verification-requests/<int:pk>/<str:action>/', AdminVerificationRequestActionAPIView.as_view(), name='api-admin-verification-request-action'),
    path('admin/categories/', AdminCategoryListCreateAPIView.as_view(), name='api-admin-categories'),
    path('admin/categories/<int:pk>/', AdminCategoryRetrieveUpdateDestroyAPIView.as_view(), name='api-admin-category-detail'),
    path('admin/items/', AdminRentalItemListAPIView.as_view(), name='api-admin-items'),
    path('admin/items/<uuid:pk>/', AdminRentalItemRetrieveUpdateAPIView.as_view(), name='api-admin-item-detail'),
    path('admin/bookings/', AdminBookingListAPIView.as_view(), name='api-admin-bookings'),
    path('admin/bookings/<int:pk>/', AdminBookingRetrieveUpdateAPIView.as_view(), name='api-admin-booking-detail'),
]
