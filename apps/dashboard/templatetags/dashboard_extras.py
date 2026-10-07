from django import template

register = template.Library()


@register.filter
def get_item(d, key):
    """dict 取值模板过滤器：urls.cats[category]、cat_counts[category]。"""
    return (d or {}).get(key)
