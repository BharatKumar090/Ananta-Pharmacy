import os
import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE','Ananta.settings')
django.setup()

from django.test import Client
from django.contrib.auth import get_user_model
from anantaapp.models import User_Role
from django.conf import settings


def main():
    if 'testserver' not in settings.ALLOWED_HOSTS:
        settings.ALLOWED_HOSTS.append('testserver')

    test_admin_password = os.getenv('TEST_ADMIN_PASSWORD', '')
    if not test_admin_password:
        raise RuntimeError('TEST_ADMIN_PASSWORD is not set in .env')

    User = get_user_model()
    admin = User.objects.filter(role_id__role_name__iexact='admin').first()
    if not admin:
        admin = User.objects.create_user('testadmin', 'test@example.com', test_admin_password)
        role = User_Role.objects.get_or_create(role_name='Admin')[0]
        admin.role_id = role
        admin.is_active = True
        admin.email_verified = True
        admin.save()
    else:
        admin.set_password(test_admin_password)
        admin.save()

    print('admin exists', admin, admin.role_id)
    client = Client()
    print('login', client.login(username=admin.email, password=test_admin_password))
    response = client.get('/admin-dashboard/reports/export/sales/')
    print('status', response.status_code)
    print('ctype', response.get('Content-Type'))
    print('cdisp', response.get('Content-Disposition'))
    print('len', len(response.content))


if __name__ == '__main__':
    main()
