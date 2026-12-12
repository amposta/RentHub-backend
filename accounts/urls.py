from django.contrib.auth import views as auth_views
from django.urls import path
from django.views.decorators.http import require_GET
from . import views

app_name = 'accounts'

urlpatterns = [
    path('signup/', require_GET(views.SignUpView.as_view()), name='signup'),
    path('login/', require_GET(views.login_view), name='login'),
    path('password-reset/', auth_views.PasswordResetView.as_view(
        template_name='accounts/password_reset_form.html',
        email_template_name='accounts/password_reset_email.txt',
        subject_template_name='accounts/password_reset_subject.txt',
        success_url='/accounts/password-reset/done/',
    ), name='password_reset'),
    path('password-reset/done/', auth_views.PasswordResetDoneView.as_view(
        template_name='accounts/password_reset_done.html',
    ), name='password_reset_done'),
    path('reset/<uidb64>/<token>/', auth_views.PasswordResetConfirmView.as_view(
        template_name='accounts/password_reset_confirm.html',
        success_url='/accounts/reset/done/',
    ), name='password_reset_confirm'),
    path('reset/done/', auth_views.PasswordResetCompleteView.as_view(
        template_name='accounts/password_reset_complete.html',
    ), name='password_reset_complete'),
    path('logout/', views.logout_view, name='logout'),
    
    path('profile/', views.profile_view, name='profile'),
    path('profile/edit/', views.profile_edit_view, name='profile_edit'),
    path('profile/<str:username>/', views.public_profile_view, name='public_profile'),
    
    path('dashboard/', views.dashboard_view, name='dashboard'),
    path('owner/onboarding/', views.owner_onboarding_view, name='owner_onboarding'),
]