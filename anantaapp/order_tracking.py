from anantaapp.models import OrderTracking


def add_tracking_entry(order, status=None, updated_by='System', notes=''):
    resolved_status = status or getattr(order, 'status_name', '') or 'Pending'
    OrderTracking.objects.create(
        order=order,
        status=resolved_status,
        updated_by=updated_by or 'System',
        notes=notes or '',
    )
