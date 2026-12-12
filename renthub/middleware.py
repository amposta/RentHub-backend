from django.shortcuts import redirect
from django.http import JsonResponse

class RoleAccessMiddleware:
    """Enforce simple role-based access on owner/admin paths.

    Rules:
    - Paths starting with /owner/ require authenticated user with role 'CLIENT_ADMIN'
    - Paths starting with /admin/ require authenticated user with role 'SYSTEM_ADMIN'

    Returns 403 JSON for API endpoints and redirects to login for browser requests.
    """
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        path = request.path
        # Owner area
        if path.startswith('/owner/'):
            user = getattr(request, 'user', None)
            is_ajax = request.headers.get('x-requested-with') == 'XMLHttpRequest'
            if not user or not user.is_authenticated:
                if request.path.endswith('.json') or is_ajax:
                    return JsonResponse({'detail': 'Forbidden'}, status=403)
                return redirect('accounts:login')
            if getattr(user, 'role', None) != 'CLIENT_ADMIN' or not getattr(user, 'is_email_verified', False):
                if request.path.endswith('.json') or is_ajax:
                    return JsonResponse({'detail': 'Forbidden'}, status=403)
                return redirect('accounts:login')

        # Admin area (extra guard)
        if path.startswith('/admin/'):
            user = getattr(request, 'user', None)
            is_admin = bool(
                user
                and user.is_authenticated
                and (
                    getattr(user, 'is_staff', False)
                    or getattr(user, 'is_superuser', False)
                    or getattr(user, 'role', None) == 'SYSTEM_ADMIN'
                )
            )
            if not is_admin:
                return redirect('accounts:login')

        response = self.get_response(request)
        return response
