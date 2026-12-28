from django.contrib.auth.signals import user_logged_in,user_logged_out
from django.dispatch import receiver
from apps.core.models import UserActivity
def get_client_ip(request):
    if not request:
        return None
    x_forwarded_for=request.META.get('HTTP_X_FORWARDED_FOR')
    if x_forwarded_for:
        return x_forwarded_for.split(',')[0].strip()
    return request.META.get('REMOTE_ADDR')

@receiver(user_logged_in)
def log_user_login(sender, request, user, **kwargs):
    
    UserActivity.objects.create(
        user=user,
        action="LOGIN",
        ip_address=get_client_ip(request)
    )

@receiver(user_logged_out)
def log_user_logout(sender, request, user, **kwargs):
    UserActivity.objects.create(
        user=user,
        action="LOGOUT",
        ip_address=get_client_ip(request)
    )