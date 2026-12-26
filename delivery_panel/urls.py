from django.urls import path

from . import views

urlpatterns = [
    path('login/', views.delivery_login, name='delivery_login'),
    path('register/', views.delivery_register, name='delivery_register'),
    path('verify-otp/', views.delivery_verify_otp, name='delivery_verify_otp'),
    path('dashboard/', views.delivery_dashboard, name='delivery_dashboard'),
    path('orders/', views.delivery_orders, name='delivery_orders'),
    path('orders/live-status/', views.delivery_live_status, name='delivery_live_status'),
    path('pickup-orders/', views.pickup_orders, name='delivery_pickup_orders'),
    path('out-for-delivery/', views.out_for_delivery_orders, name='delivery_out_for_delivery'),
    path('history/', views.delivery_history, name='delivery_history'),
    path('orders/<int:order_id>/', views.delivery_order_detail, name='delivery_order_detail'),
    path('orders/<int:order_id>/update-status/', views.update_order_status, name='delivery_update_order_status'),
    path('profile/', views.delivery_profile, name='delivery_profile'),
    path('change-password/', views.delivery_change_password, name='delivery_change_password'),
    path('logout/', views.delivery_logout, name='delivery_logout'),
]
