from django.db import models
from django.db.models.signals import post_save
from django.dispatch import receiver
from django.conf import settings
from anantaapp.rbac import normalize_role_name, ROLE_ADMIN, ROLE_CUSTOMER, ROLE_DELIVERY


class UserProfile(models.Model):
    class Role(models.TextChoices):
        ADMIN = 'ADMIN', 'Admin'
        CUSTOMER = 'CUSTOMER', 'Customer'
        DELIVERY = 'DELIVERY', 'Delivery'

    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='profile')
    role = models.CharField(max_length=20, choices=Role.choices, default=Role.CUSTOMER)
    phone = models.CharField(max_length=20, blank=True, null=True)
    address = models.TextField(blank=True, null=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        user_name = getattr(self.user, 'u_name', '') or getattr(self.user, 'email', 'User')
        return f"{user_name} ({self.role})"


@receiver(post_save, sender=settings.AUTH_USER_MODEL)
def create_or_update_profile(sender, instance, created, **kwargs):
    role_name = getattr(getattr(instance, "role_id", None), "role_name", "")
    role_code = normalize_role_name(role_name)
    profile_role = (
        UserProfile.Role.ADMIN if role_code == ROLE_ADMIN else
        UserProfile.Role.DELIVERY if role_code == ROLE_DELIVERY else
        UserProfile.Role.CUSTOMER
    )
    if created:
        UserProfile.objects.create(user=instance, role=profile_role)
    else:
        profile, _ = UserProfile.objects.get_or_create(user=instance)
        if profile.role != profile_role:
            profile.role = profile_role
            profile.save(update_fields=['role', 'updated_at'])
