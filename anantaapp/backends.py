from django.contrib.auth import get_user_model
from django.contrib.auth.backends import ModelBackend
from django.db.models import Q


class UsernameOrEmailBackend(ModelBackend):
    """
    Allow authentication with either custom username (u_name) or email.
    Django admin posts the credential as `username`, so this backend maps it.
    """

    def authenticate(self, request, username=None, password=None, **kwargs):
        user_model = get_user_model()
        identifier = username or kwargs.get(user_model.USERNAME_FIELD)
        if not identifier or not password:
            return None

        try:
            user = user_model.objects.filter(
                Q(email__iexact=identifier) | Q(u_name__iexact=identifier)
            ).first()
        except Exception:
            return None

        if user and user.check_password(password) and self.user_can_authenticate(user):
            return user
        return None

