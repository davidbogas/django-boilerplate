from utils.htmx import is_page_swap


def htmx(request):
    """`page_swap`: the request is an htmx page navigation (see utils.htmx.is_page_swap)."""
    return {'page_swap': is_page_swap(request)}
