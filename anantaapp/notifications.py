from django.conf import settings
from django.core.mail import send_mail


def _to_list(value):
    if not value:
        return []
    if isinstance(value, (list, tuple, set)):
        return [str(v).strip() for v in value if str(v).strip()]
    return [str(value).strip()]


def send_customer_email(subject, message, recipients):
    recipient_list = _to_list(recipients)
    if not recipient_list:
        return False
    try:
        send_mail(
            subject=subject,
            message=message,
            from_email=getattr(settings, "EMAIL_HOST_USER", None) or "webmaster@localhost",
            recipient_list=recipient_list,
            fail_silently=False,
        )
        return True
    except Exception:
        return False


def send_customer_sms(phone, message):
    """
    SMS integration placeholder.
    Hook your provider API here (Twilio/Fast2SMS/etc).
    """
    # Intentionally non-failing until provider is configured.
    return False


def notify_delivery_otp_generated(order):
    order_uid = order.order_uid or f"Order #{order.id}"
    otp = (order.delivery_otp or "").strip()
    if not otp:
        return {"email_sent": False, "sms_sent": False}

    customer_email = (order.customer_email or "").strip() or getattr(order.u_id, "email", "")
    customer_phone = (order.delivery_contact_no or "").strip() or getattr(order.u_id, "contact_no", "")
    customer_name = (order.customer_name or "").strip() or getattr(order.u_id, "u_name", "Customer")

    subject = f"Ananta Pharmacy - Delivery OTP for {order_uid}"
    message = (
        f"Hello {customer_name},\n\n"
        f"Your delivery OTP for {order_uid} is: {otp}\n\n"
        "Share this OTP with the delivery partner only at delivery time.\n\n"
        "Thank you,\nAnanta Pharmacy"
    )

    email_sent = send_customer_email(subject, message, customer_email)
    sms_sent = send_customer_sms(customer_phone, message)
    return {"email_sent": email_sent, "sms_sent": sms_sent}


def notify_order_status_changed(order, previous_status, new_status, updated_by="", notes=""):
    order_uid = order.order_uid or f"Order #{order.id}"
    customer_email = (order.customer_email or "").strip() or getattr(order.u_id, "email", "")
    customer_phone = (order.delivery_contact_no or "").strip() or getattr(order.u_id, "contact_no", "")
    customer_name = (order.customer_name or "").strip() or getattr(order.u_id, "u_name", "Customer")

    subject = f"Ananta Pharmacy - Order {order_uid} status updated"
    note_line = f"\nNotes: {notes}\n" if notes else ""
    message = (
        f"Hello {customer_name},\n\n"
        f"Your order {order_uid} status has been updated.\n"
        f"Previous Status: {previous_status or '-'}\n"
        f"Current Status: {new_status or '-'}\n"
        f"Updated By: {updated_by or 'System'}\n"
        f"{note_line}\n"
        "Thank you,\nAnanta Pharmacy"
    )

    email_sent = send_customer_email(subject, message, customer_email)
    sms_sent = send_customer_sms(customer_phone, message)
    return {"email_sent": email_sent, "sms_sent": sms_sent}


def send_order_receipt_email(order):
    customer_email = (order.customer_email or "").strip() or getattr(order.u_id, "email", "")
    customer_name = (order.customer_name or "").strip() or getattr(order.u_id, "u_name", "Customer")
    if not customer_email:
        return False

    order_uid = order.order_uid or f"Order #{order.id}"
    subject = f"Ananta Pharmacy - Order Receipt {order_uid}"
    message = (
        f"Hello {customer_name},\n\n"
        f"Thank you for your order.\n"
        f"Order ID: {order_uid}\n"
        f"Order Date: {order.order_date:%d %b %Y %I:%M %p}\n"
        f"Payment Method: {order.payment_method}\n"
        f"Payment Status: {order.payment_status}\n"
        f"Grand Total: INR {order.final_amount:.2f}\n\n"
        "You can view/download your receipt from your order details page.\n\n"
        "Thank you,\nAnanta Pharmacy"
    )
    return send_customer_email(subject, message, customer_email)


def create_customer_notification(user, title, message, notification_type="SYSTEM", reference_type="", reference_id=None):
    if not user:
        return None
    try:
        from .models import CustomerNotification
        return CustomerNotification.objects.create(
            user=user,
            title=(title or "").strip()[:140],
            message=(message or "").strip(),
            notification_type=notification_type or CustomerNotification.NotificationType.SYSTEM,
            reference_type=(reference_type or "").strip()[:60],
            reference_id=reference_id,
        )
    except Exception:
        return None
