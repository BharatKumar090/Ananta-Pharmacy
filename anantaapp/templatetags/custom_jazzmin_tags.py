from django import template
from django.utils.safestring import mark_safe
from django.utils.html import format_html
import logging

try:
    from jazzmin.templatetags.jazzmin import jazzmin_paginator_number
except ImportError:
    # Fallback if jazzmin not available
    def jazzmin_paginator_number(context, cl, i):
        return str(i)

logger = logging.getLogger(__name__)

register = template.Library()

@register.simple_tag(takes_context=True)
def safe_jazzmin_paginator_number(context, cl, i):
    """
    Safe wrapper for jazzmin_paginator_number that handles None/empty values 
    and exceptions causing format_html TypeError.
    """
    try:
        if i is None or i == '' or not str(i).strip():
            return mark_safe('')
        
        # Ensure i is properly formatted
        page_num = str(i).strip()
        if not page_num.isdigit():
            return mark_safe(page_num)
            
        # Call original Jazzmin tag
        result = jazzmin_paginator_number(context, cl, i)
        return result
        
    except Exception as e:
        logger.error(f"Jazzmin pagination error: {e}, cl={getattr(cl, 'paginator', 'N/A')}, i={i}")
        # Graceful fallback - just show page number
        return mark_safe(str(i) if i else mark_safe(''))


@register.simple_tag(takes_context=True)
def debug_paginator(context, cl):
    """
    Debug tag to inspect pagination state (remove after fix).
    """
    if hasattr(cl, 'paginator') and cl.paginator:
        return mark_safe(f"Pages: {cl.paginator.num_pages}, Range: {list(cl.page_range)[:5]}...")
    return mark_safe('No paginator')
