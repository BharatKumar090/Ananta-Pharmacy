from django import forms
from django.contrib.auth.hashers import check_password, make_password

from anantaapp.models import User


class DeliveryLoginForm(forms.Form):
    email = forms.EmailField(widget=forms.EmailInput(attrs={'class': 'form-control'}))
    password = forms.CharField(widget=forms.PasswordInput(attrs={'class': 'form-control'}))


class DeliveryRegisterForm(forms.Form):
    u_name = forms.CharField(max_length=150, widget=forms.TextInput(attrs={'class': 'form-control'}))
    email = forms.EmailField(widget=forms.EmailInput(attrs={'class': 'form-control'}))
    contact_no = forms.CharField(max_length=20, required=False, widget=forms.TextInput(attrs={'class': 'form-control'}))
    address = forms.CharField(widget=forms.Textarea(attrs={'rows': 3, 'class': 'form-control'}), required=False)
    password1 = forms.CharField(widget=forms.PasswordInput(attrs={'class': 'form-control'}))
    password2 = forms.CharField(widget=forms.PasswordInput(attrs={'class': 'form-control'}))

    def clean_email(self):
        email = self.cleaned_data['email'].strip().lower()
        if User.objects.filter(email__iexact=email).exists():
            raise forms.ValidationError('Email already exists.')
        return email

    def clean_contact_no(self):
        contact_no = (self.cleaned_data.get('contact_no') or '').strip()
        if contact_no and User.objects.filter(contact_no=contact_no).exists():
            raise forms.ValidationError('Contact number already exists.')
        return contact_no

    def clean(self):
        cleaned_data = super().clean()
        if cleaned_data.get('password1') != cleaned_data.get('password2'):
            self.add_error('password2', 'Passwords do not match.')
        return cleaned_data


class DeliveryProfileForm(forms.Form):
    u_name = forms.CharField(max_length=150, widget=forms.TextInput(attrs={'class': 'form-control'}))
    email = forms.EmailField(widget=forms.EmailInput(attrs={'class': 'form-control'}))
    contact_no = forms.CharField(max_length=20, required=False, widget=forms.TextInput(attrs={'class': 'form-control'}))
    address = forms.CharField(widget=forms.Textarea(attrs={'rows': 3, 'class': 'form-control'}), required=False)

    def __init__(self, *args, **kwargs):
        self.delivery_user = kwargs.pop('delivery_user')
        super().__init__(*args, **kwargs)

    def clean_email(self):
        email = self.cleaned_data['email'].strip().lower()
        if User.objects.exclude(pk=self.delivery_user.pk).filter(email__iexact=email).exists():
            raise forms.ValidationError('Email already exists.')
        return email

    def clean_contact_no(self):
        contact_no = (self.cleaned_data.get('contact_no') or '').strip()
        if contact_no and User.objects.exclude(pk=self.delivery_user.pk).filter(contact_no=contact_no).exists():
            raise forms.ValidationError('Contact number already exists.')
        return contact_no

    def save(self):
        self.delivery_user.u_name = (self.cleaned_data.get('u_name') or '').strip() or self.delivery_user.u_name
        self.delivery_user.email = self.cleaned_data['email']
        self.delivery_user.contact_no = (self.cleaned_data.get('contact_no') or '').strip()
        self.delivery_user.address = (self.cleaned_data.get('address') or '').strip()
        self.delivery_user.save(update_fields=['u_name', 'email', 'contact_no', 'address'])
        return self.delivery_user


class DeliveryStatusUpdateForm(forms.Form):
    STATUS_CHOICES = [
        ('Pickup', 'Pickup'),
        ('Out For Delivery', 'Out For Delivery'),
        ('Out for Delivery', 'Out for Delivery'),
        ('Delivered', 'Delivered'),
        ('Delivery Failed', 'Delivery Failed'),
        ('Cancelled', 'Cancelled'),
        ('Returned', 'Returned'),
    ]

    status_name = forms.ChoiceField(choices=STATUS_CHOICES)
    payment_status = forms.ChoiceField(
        required=False,
        choices=[
            ('', 'Keep current payment status'),
            ('PENDING', 'Pending'),
            ('VERIFIED', 'Verified'),
            ('FAILED', 'Failed'),
        ],
    )
    delivery_notes = forms.CharField(required=False, widget=forms.Textarea(attrs={'rows': 2, 'class': 'form-control'}))
    delivery_otp = forms.CharField(required=False, max_length=6, widget=forms.TextInput(attrs={'class': 'form-control'}))
    delivery_photo = forms.ImageField(required=False)
    otp_verified = forms.BooleanField(required=False)


class DeliveryPasswordForm(forms.Form):
    old_password = forms.CharField(widget=forms.PasswordInput(attrs={'class': 'form-control'}))
    new_password1 = forms.CharField(widget=forms.PasswordInput(attrs={'class': 'form-control'}))
    new_password2 = forms.CharField(widget=forms.PasswordInput(attrs={'class': 'form-control'}))

    def __init__(self, *args, **kwargs):
        self.delivery_user = kwargs.pop('delivery_user')
        super().__init__(*args, **kwargs)

    def clean_old_password(self):
        old_password = self.cleaned_data.get('old_password', '')
        if not (self.delivery_user.password == old_password or check_password(old_password, self.delivery_user.password)):
            raise forms.ValidationError('Old password is incorrect.')
        return old_password

    def clean(self):
        cleaned_data = super().clean()
        if cleaned_data.get('new_password1') != cleaned_data.get('new_password2'):
            self.add_error('new_password2', 'New passwords do not match.')
        return cleaned_data

    def save(self):
        self.delivery_user.password = make_password(self.cleaned_data['new_password1'])
        self.delivery_user.save(update_fields=['password'])
        return self.delivery_user
