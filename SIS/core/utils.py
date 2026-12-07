from django.core.paginator import Paginator


DEFAULT_PAGE_SIZE = 25
_CSV_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")


def paginate_queryset(request, queryset, per_page=DEFAULT_PAGE_SIZE, page_param="page"):
    """Paginate a queryset using the request's query parameter (safe against invalid pages)."""
    paginator = Paginator(queryset, per_page)
    return paginator.get_page(request.GET.get(page_param))


def csv_safe(value):
    """Neutralize spreadsheet formula injection while preserving plain '-' placeholders."""
    if value is None:
        return ""
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return value
    text = str(value)
    if not text or text == "-":
        return text
    stripped = text.lstrip(" ")
    if text[0] in _CSV_FORMULA_PREFIXES or (
        stripped and stripped[0] in _CSV_FORMULA_PREFIXES and stripped != "-"
    ):
        return f"'{text}"
    return text


def csv_safe_row(values):
    """Sanitize every cell in a CSV row against formula injection."""
    return [csv_safe(v) for v in values]
