import random
import string

from django.conf import settings
from django.core.mail import send_mail
from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth import authenticate, login, logout
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.views.generic import CreateView, DetailView, UpdateView, TemplateView
from django.contrib.auth.mixins import LoginRequiredMixin
from django.urls import reverse, reverse_lazy
from django.db.models import Q
from django.utils.http import urlencode
from .forms import (
    CustomUserCreationForm,
    LoginForm,
    UserProfileForm,
    UserBasicInfoForm,
    VerificationUploadForm,
    EmailVerificationCodeForm,
)
from .models import CustomUser, UserProfile, VerificationRequest, EmailVerificationToken
from marketplace.models import RentalItem


def build_email_verification_link(request, token):
    return request.build_absolute_uri(reverse('accounts:verify_email', args=[str(token.token)]))


def generate_otp_code():
    return ''.join(random.choice(string.digits) for _ in range(6))


def send_verification_email(request, user):
    token = EmailVerificationToken.objects.create(user=user, otp_code=generate_otp_code())
    subject = 'Verify your RentHub email address'
    message = (
        f'Hi {user.first_name or user.email},\n\n'
        'Thanks for signing up for RentHub. Use the verification code below to activate your account:\n\n'
        f'{token.otp_code}\n\n'
        'If you did not create an account, please ignore this email.\n\n'
        'Thanks,\nRentHub Team'
    )
    send_mail(
        subject,
        message,
        settings.DEFAULT_FROM_EMAIL,
        [user.email],
        fail_silently=False,
    )


class SignUpView(CreateView):
    """User registration view"""
    form_class = CustomUserCreationForm
    template_name = 'accounts/signup.html'
    success_url = reverse_lazy('accounts:login')
    
    def form_valid(self, form):
        user = form.save(commit=False)
        user.is_active = True
        user.is_verified = False
        user.save()
        UserProfile.objects.create(user=user)
        send_verification_email(self.request, user)
        messages.success(
            self.request,
            'Account created successfully! We sent a 6-digit verification code to your email.'
        )
        return redirect('accounts:verify_email_code')
    
    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['page_title'] = 'Sign Up'
        return context


def login_view(request):
    """Custom login view with email authentication"""
    if request.user.is_authenticated:
        return redirect('marketplace:home')
    
    if request.method == 'POST':
        form = LoginForm(request.POST)
        if form.is_valid():
            email = form.cleaned_data['email']
            password = form.cleaned_data['password']
            
            # Find user by email
            try:
                candidate = CustomUser.objects.get(email=email)
                if not candidate.is_active:
                    messages.warning(
                        request,
                        'Please verify your email address before logging in. Enter the code we sent to your inbox.'
                    )
                    return redirect(f"{reverse('accounts:verify_email_code')}?email={candidate.email}")

                user = authenticate(request, username=candidate.username, password=password)
                if user is not None:
                    login(request, user)
                    messages.success(request, f'Welcome back, {user.first_name}!')
                    
                    # Determine post-login redirect based on role when no explicit next provided
                    next_page = request.POST.get('next') or request.GET.get('next')
                    if not next_page:
                        user_role = getattr(user, 'role', None)
                        if user_role == 'SYSTEM_ADMIN':
                            return redirect(reverse('admin:index'))
                        if user_role == 'CLIENT_ADMIN':
                            return redirect('marketplace:owner_dashboard')
                        return redirect('marketplace:home')
                    return redirect(next_page)
                else:
                    messages.error(request, 'Invalid email or password')
            except CustomUser.DoesNotExist:
                messages.error(request, 'Invalid email or password')
    else:
        form = LoginForm()
    
    context = {
        'form': form,
        'page_title': 'Login',
    }
    return render(request, 'accounts/login.html', context)


def verify_email(request, token):
    """Verify email address using a token."""
    try:
        verification_token = EmailVerificationToken.objects.select_related('user').get(token=token)
    except EmailVerificationToken.DoesNotExist:
        messages.error(request, 'Invalid or expired verification link.')
        return redirect('accounts:signup')

    if verification_token.used or verification_token.is_expired():
        messages.error(request, 'This verification link is no longer valid. Please sign up again or request a new link.')
        return redirect('accounts:signup')

    user = verification_token.user
    user.is_active = True
    user.is_verified = True
    user.save()

    if hasattr(user, 'profile'):
        user.profile.email_verified = True
        user.profile.save()

    verification_token.used = True
    verification_token.save()

    messages.success(request, 'Email verified successfully! You can now log in.')
    return redirect('accounts:login')


def resend_verification_code(request):
    """Send a fresh verification code to a user's email."""
    if request.method == 'POST':
        email = request.POST.get('email', '').strip()
        if email:
            try:
                user = CustomUser.objects.get(email=email)
            except CustomUser.DoesNotExist:
                messages.error(request, 'No account found for that email address.')
            else:
                if user.is_active and user.is_verified:
                    messages.info(request, 'This account is already verified.')
                else:
                    EmailVerificationToken.objects.filter(user=user).update(used=True)
                    send_verification_email(request, user)
                    messages.success(request, 'A fresh verification code was sent to your email.')
        else:
            messages.error(request, 'Please provide an email address.')
    redirect_url = reverse('accounts:verify_email_code')
    if email:
        return redirect(f"{redirect_url}?{urlencode({'email': email})}")
    return redirect(redirect_url)


def verify_email_code(request):
    """Verify a user account using an email and OTP sent to the inbox."""
    form = EmailVerificationCodeForm(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        email = form.cleaned_data['email']
        otp_code = form.cleaned_data['otp_code']

        try:
            user = CustomUser.objects.get(email=email)
        except CustomUser.DoesNotExist:
            messages.error(request, 'No account found for that email address.')
            return render(request, 'accounts/verify_email_code.html', {'form': form, 'page_title': 'Verify Email'})

        verification_token = (
            EmailVerificationToken.objects.filter(user=user)
            .order_by('-created_at')
            .first()
        )

        if verification_token is None or verification_token.used or verification_token.is_expired():
            messages.error(request, 'That verification code is no longer valid. Please sign up again or request a new code.')
            return redirect('accounts:signup')

        if verification_token.otp_code != otp_code:
            messages.error(request, 'The verification code is incorrect. Please try again.')
            return render(request, 'accounts/verify_email_code.html', {'form': form, 'page_title': 'Verify Email'})

        user.is_active = True
        user.is_verified = True
        user.save()

        if hasattr(user, 'profile'):
            user.profile.email_verified = True
            user.profile.save()

        verification_token.used = True
        verification_token.save()

        messages.success(request, 'Email verified successfully! You can now log in.')
        return redirect('accounts:login')

    if request.GET.get('email'):
        form.initial['email'] = request.GET.get('email')

    return render(request, 'accounts/verify_email_code.html', {'form': form, 'page_title': 'Verify Email'})


@login_required(login_url='accounts:login')
def logout_view(request):
    """Logout view"""
    logout(request)
    messages.success(request, 'You have been logged out successfully.')
    return redirect('marketplace:home')


@login_required(login_url='accounts:login')
def profile_view(request):
    profile = get_object_or_404(UserProfile, user=request.user)
    context = {
        'profile': profile,
        'page_title': 'My Profile',
        'user_stats': {
            'listings': request.user.rental_items.count(),
            'bookings': request.user.bookings_as_renter.count(),
            'earnings': profile.total_earnings,
        }
    }
    return render(request, 'accounts/profile.html', context)


@login_required(login_url='accounts:login')
def profile_edit_view(request):
    """Edit user profile information"""
    profile = get_object_or_404(UserProfile, user=request.user)
    
    if request.method == 'POST':
        user_form = UserBasicInfoForm(request.POST, request.FILES, instance=request.user)
        profile_form = UserProfileForm(request.POST, instance=profile)
        
        if user_form.is_valid() and profile_form.is_valid():
            user_form.save()
            profile_form.save()
            messages.success(request, 'Profile updated successfully!')
            return redirect('accounts:profile')
    else:
        user_form = UserBasicInfoForm(instance=request.user)
        profile_form = UserProfileForm(instance=profile)
    
    context = {
        'user_form': user_form,
        'profile_form': profile_form,
        'page_title': 'Edit Profile',
    }
    return render(request, 'accounts/profile_edit.html', context)


@login_required(login_url='accounts:login')
def dashboard_view(request):
    """User dashboard with stats"""
    profile = get_object_or_404(UserProfile, user=request.user)
    
    # Get user statistics
    stats = {
        'total_listings': request.user.rental_items.count(),
        'active_rentals': request.user.rental_items.filter(is_available=True).count(),
        'total_bookings_made': request.user.bookings_as_renter.count(),
        'pending_bookings': request.user.bookings_as_owner.filter(status='pending').count(),
        'total_earnings': profile.total_earnings,
        'average_rating': request.user.overall_rating,
        'total_reviews': request.user.total_reviews,
    }
    
    # Recent bookings
    recent_bookings = request.user.bookings_as_owner.all()[:5]
    
    context = {
        'stats': stats,
        'recent_bookings': recent_bookings,
        'profile': profile,
        'page_title': 'Dashboard',
    }
    return render(request, 'accounts/dashboard.html', context)


@login_required(login_url='accounts:login')
def verification_upload_view(request):
    """Upload verification document"""
    profile = get_object_or_404(UserProfile, user=request.user)
    verification_request = None
    
    # Check if there's a pending verification
    try:
        verification_request = VerificationRequest.objects.filter(
            user=request.user,
            status='pending'
        ).latest('submitted_at')
    except VerificationRequest.DoesNotExist:
        pass
    
    if request.method == 'POST':
        form = VerificationUploadForm(request.POST, request.FILES)
        if form.is_valid():
            verification = VerificationRequest(
                user=request.user,
                document=form.cleaned_data['document'],
                status='pending'
            )
            verification.save()
            messages.success(request, 'Verification document submitted successfully. We will review it shortly.')
            return redirect('accounts:profile')
    else:
        form = VerificationUploadForm()
    
    context = {
        'form': form,
        'profile': profile,
        'verification_request': verification_request,
        'page_title': 'Verify Identity',
        'trust_badges': request.user.trust_badges.all(),
    }
    return render(request, 'accounts/verification_upload.html', context)


@login_required(login_url='accounts:login')
def owner_onboarding_view(request):
    """Show owner onboarding for payout setup."""
    profile = get_object_or_404(UserProfile, user=request.user)
    context = {
        'profile': profile,
        'page_title': 'Owner Onboarding',
        'onboarding_required': True,
    }
    return render(request, 'accounts/verification.html', context)


def public_profile_view(request, username):
    """View public profile of another user"""
    user = get_object_or_404(CustomUser, username=username)
    profile = get_object_or_404(UserProfile, user=user)
    
    # Get user's listings
    listings = user.rental_items.filter(is_available=True)[:6]
    
    # Get user's reviews
    reviews = user.reviews_received.all()[:5]
    
    context = {
        'profile_user': user,
        'profile': profile,
        'listings': listings,
        'reviews': reviews,
        'page_title': f"{user.first_name}'s Profile",
        'trust_badges': user.trust_badges.all(),
    }
    return render(request, 'accounts/public_profile.html', context)

def verification(request):
    return render(request, 'accounts/verification.html')

def complete_verification(request):
    return render(request, 'accounts/complete_verification.html')