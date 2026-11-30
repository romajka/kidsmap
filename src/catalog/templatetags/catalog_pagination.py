from urllib.parse import urlunsplit

from django import template
from django.http import QueryDict


register = template.Library()


@register.inclusion_tag("catalog/includes/pagination.html", takes_context=True)
def catalog_pagination(context, page, query=None, path="", page_key="page", anchor="",
                       first_page="", labelledby=""):
    if page is None or not page.has_other_pages():
        return {}

    request = context["request"]
    params = request.GET.copy() if query is None else QueryDict(query, mutable=True)
    omit_first = first_page == "clean" or (first_page == "unfiltered" and not params)

    def page_url(number):
        target_params = params.copy()
        target_path = path
        if number == 1 and omit_first:
            target_params.pop(page_key, None)
            target_path = path or request.path
        else:
            target_params[page_key] = number
        return urlunsplit(("", "", target_path, target_params.urlencode(), anchor))

    paginator = page.paginator
    return {
        "current": page.number,
        "numbers": [
            (None, "") if number == paginator.ELLIPSIS
            else (number, "" if number == page.number else page_url(number))
            for number in paginator.get_elided_page_range(page.number, on_each_side=2, on_ends=1)
        ],
        "previous": page_url(page.previous_page_number()) if page.has_previous() else "",
        "next": page_url(page.next_page_number()) if page.has_next() else "",
        "labelledby": labelledby,
    }
