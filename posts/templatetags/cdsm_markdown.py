"""Safe Markdown rendering for post bodies and profile resumes."""

import markdown as markdown_lib
import nh3
from django import template
from django.utils.safestring import mark_safe

register = template.Library()

# Inline formatting, lists, headings, code blocks, tables and links/images.
ALLOWED_TAGS = {
    "p",
    "br",
    "hr",
    "strong",
    "em",
    "del",
    "abbr",
    "sup",
    "sub",
    "blockquote",
    "ul",
    "ol",
    "li",
    "h1",
    "h2",
    "h3",
    "h4",
    "h5",
    "h6",
    "code",
    "pre",
    "a",
    "img",
    "table",
    "thead",
    "tbody",
    "tr",
    "th",
    "td",
}

ALLOWED_ATTRIBUTES = {
    "a": {"href", "title"},
    "img": {"src", "alt", "title"},
    "abbr": {"title"},
    "code": {"class"},
    "th": {"align"},
    "td": {"align"},
}

MARKDOWN_EXTENSIONS = ["extra", "sane_lists"]


@register.filter(name="markdown")
def render_markdown(value):
    """Convert Markdown to HTML and sanitize it with nh3.

    Only http(s) and mailto links survive; scripts, event handlers, inline
    styles and javascript:/data: URLs are stripped. Output is safe to mark
    as HTML.
    """
    if not value:
        return ""
    html = markdown_lib.markdown(str(value), extensions=MARKDOWN_EXTENSIONS)
    cleaned = nh3.clean(
        html,
        tags=ALLOWED_TAGS,
        attributes=ALLOWED_ATTRIBUTES,
        clean_content_tags={"script", "style", "iframe", "object"},
        url_schemes={"http", "https", "mailto"},
        link_rel="noopener noreferrer",
    )
    return mark_safe(cleaned)
