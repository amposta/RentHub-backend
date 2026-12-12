from rest_framework.throttling import SimpleRateThrottle


class IPRateThrottle(SimpleRateThrottle):
    def get_cache_key(self, request, view):
        return self.cache_format % {
            'scope': self.scope,
            'ident': self.get_ident(request),
        }


class LoginRateThrottle(IPRateThrottle):
    scope = 'login'


class SignupRateThrottle(IPRateThrottle):
    scope = 'signup'


class VerifyEmailCodeRateThrottle(IPRateThrottle):
    scope = 'verify_email_code'


class ResendVerificationCodeRateThrottle(IPRateThrottle):
    scope = 'resend_verification_code'
