from django import template

register = template.Library()


@register.filter
def absolute_url(value):
    """Ensures a URL string has an absolute protocol prefix.
    Returns the value unchanged if empty.
    Adds 'https://' if no protocol is present.

    Usage in templates:
        {% load url_filters %}
        <a href="{{ profile.website|absolute_url }}">...</a>
    """
    if not value:
        return value
    value = str(value).strip()
    if value.startswith(('http://', 'https://', '//')):
        return value
    return 'https://' + value
