from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin
from django.urls import reverse
from django.utils.html import format_html
from .models import CustomUser, UserProfile, VerificationRequest


@admin.register(CustomUser)
class CustomUserAdmin(BaseUserAdmin):
    readonly_fields = ('last_login', 'date_joined', 'updated_at')
    list_display = (
        'email',
        'first_name',
        'last_name',
        'is_identity_verified',
        'is_payout_connected',
        'is_verified',
        'overall_rating',
        'date_joined',
    )
    list_filter = ('is_identity_verified', 'is_payout_connected', 'is_verified', 'is_staff', 'date_joined')
    search_fields = ('email', 'first_name', 'last_name')
    ordering = ('-date_joined',)
    
    fieldsets = BaseUserAdmin.fieldsets + (
        ('Additional Info', {
            'fields': (
                'phone',
                'avatar',
                'is_verified',
                'is_identity_verified',
                'is_payout_connected',
                'stripe_account_id',
                'bio',
                'location',
                'overall_rating',
                'total_reviews',
            )
        }),
    )


@admin.register(UserProfile)
class UserProfileAdmin(admin.ModelAdmin):
    list_display = ('user', 'city', 'id_verified', 'email_verified', 'phone_verified')
    list_filter = ('id_verified', 'email_verified', 'phone_verified', 'created_at')
    search_fields = ('user__email', 'city')
    exclude = ('id_document',)
    readonly_fields = (
        'identity_document_link',
        'total_earnings',
        'total_spent',
        'created_at',
        'updated_at',
    )

    @admin.display(description='Identity document')
    def identity_document_link(self, obj):
        if not obj or not obj.id_document:
            return 'No document uploaded'
        return format_html(
            '<a href="{}">View securely</a>',
            reverse('api-profile-identity-document', kwargs={'pk': obj.pk}),
        )


@admin.register(VerificationRequest)
class VerificationRequestAdmin(admin.ModelAdmin):
    list_display = ('user', 'status', 'submitted_at', 'reviewed_at', 'reviewed_by')
    list_filter = ('status', 'submitted_at')
    search_fields = ('user__email',)
    exclude = ('document',)
    readonly_fields = ('submitted_at', 'document_link')
    actions = ['approve_verification', 'reject_verification']

    @admin.display(description='Identity document')
    def document_link(self, obj):
        if not obj or not obj.document:
            return 'No document uploaded'
        return format_html(
            '<a href="{}">View securely</a>',
            reverse('api-verification-request-document', kwargs={'pk': obj.pk}),
        )
    
    def approve_verification(self, request, queryset):
        for obj in queryset:
            obj.status = 'approved'
            obj.reviewed_by = request.user
            obj.reviewed_at = timezone.now()
            obj.save()
            if hasattr(obj.user, 'profile'):
                obj.user.profile.id_verified = True
                obj.user.profile.identity_verified = True
                obj.user.profile.save()
            obj.user.is_identity_verified = True
            obj.user.is_verified = True
            obj.user.save()
        self.message_user(request, "Verification approved!")
    approve_verification.short_description = "Approve selected verifications"
    
    def reject_verification(self, request, queryset):
        for obj in queryset:
            obj.status = 'rejected'
            obj.reviewed_by = request.user
            obj.reviewed_at = timezone.now()
            obj.save()
            if hasattr(obj.user, 'profile'):
                obj.user.profile.id_verified = False
                obj.user.profile.identity_verified = False
                obj.user.profile.save()
            obj.user.is_identity_verified = False
            obj.user.is_verified = False
            obj.user.save()
        self.message_user(request, "Verification rejected!")
    reject_verification.short_description = "Reject selected verifications"


from django.utils import timezone
