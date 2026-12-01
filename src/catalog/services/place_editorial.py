"""Readable public text and photo attribution for stored place content."""

import re
from urllib.parse import urlsplit

_WEB_URL = re.compile(r"""(?<![\w@])(?:https?://|www\.)[^\s<>"']+""", re.IGNORECASE)
_MARKDOWN_LINK = re.compile(r"\[([^\]\n]+)\]\((?:https?://|www\.)[^\s()]*(?:\([^()\n]*\)[^\s()]*)*\)", re.I)
_PHOTO_CREDIT = re.compile(
    r"^(?:(?:архивные\s+)?фото(?:графии)?(?:[ ,][^:\n]{0,80})?|"
    r"автор(?:\s+фото)?|источник\s+фото|лицензия|CC\s+BY(?:-[A-Z]+)*[^:\n]*|"
    r"(?:(?:archive|archival)\s+)?photos?(?:[ ,][^:\n]{0,80})?|"
    r"credits?|author|photo source|licen[cs]e|"
    r"(?:arxiv\s+)?foto(?:şəkillər)?(?:[ ,][^:\n]{0,80})?|şəkillər|müəllif|lisenziya)\s*:",
    re.IGNORECASE,
)
_REFERENCE = re.compile(
    r"^(?:источник(?:и| расписания| сведений)?|sources?(?: of (?:the )?schedule)?"
    r"|mənbə(?:lər)?|cədvəlin mənbəyi)\s*[:—–]",
    re.IGNORECASE,
)
_PHOTO_HOSTS = {"commons.wikimedia.org", "upload.wikimedia.org", "creativecommons.org", "www.creativecommons.org"}
_EDITOR_MARKERS = {"проверено по источнику", "verified against source", "mənbə üzrə yoxlanılıb"}


def _url_and_suffix(value):
    url = value.rstrip(".,;:!?")
    while url.endswith(")") and url.count(")") > url.count("("):
        url = url[:-1].rstrip(".,;:!?")
    url = url.rstrip("]")
    return url, value[len(url):]


def _photo_host(value):
    try:
        return urlsplit(value if "://" in value else "https://" + value).hostname in _PHOTO_HOSTS
    except ValueError:
        return False


def split_public_text(value):
    """Keep visitor prose separate from explicit or recognizable photo credits."""
    body, credits = [], []
    in_credits = False
    for line in str(value or "").splitlines():
        stripped = line.strip()
        if not stripped:
            body.append("")
            in_credits = False
            continue
        if stripped.casefold().startswith("seed:") or stripped.casefold().rstrip(".") in _EDITOR_MARKERS:
            continue
        urls = list(_WEB_URL.finditer(stripped))
        caption = _WEB_URL.sub("", stripped).strip(" \t·•,.;()[]")
        credit_link = any(_photo_host(_url_and_suffix(match.group())[0]) for match in urls)
        credit_caption = in_credits and stripped.startswith(("·", "•")) and stripped.endswith(":")
        reference = _REFERENCE.match(stripped)
        if (
            _PHOTO_CREDIT.match(stripped)
            or (credit_link and (not caption or caption.endswith(":")))
            or credit_caption
            or (in_credits and reference and urls)
        ):
            credits.append(stripped)
            in_credits = True
            continue
        in_credits = False
        if reference:
            continue
        if urls:
            line = _MARKDOWN_LINK.sub(r"\1", line)
            line = _WEB_URL.sub(lambda match: _url_and_suffix(match.group())[1], line)
            line = re.sub(r"\(\s*\)|\[\s*\]", "", line)
            line = re.sub(r"[ \t]+([.,;!?])", r"\1", line).rstrip()
            if not line.strip(" \t·•,.;:()[]—–-"):
                continue
        body.append(line)
    return "\n".join(body).strip(), "\n".join(credits)


def photo_credit_lines(value):
    """Keep URLs as destinations with short visible labels in the template."""
    from catalog.services.public_presentation import safe_web_url

    lines = []
    for line in value.splitlines():
        parts = []
        end = 0
        for match in _WEB_URL.finditer(line):
            url, suffix = _url_and_suffix(match.group())
            url = safe_web_url(url if "://" in url else "https://" + url)
            parts.append({"text": line[end:match.start()]})
            if url:
                parts.append({
                    "url": url,
                    "is_license": urlsplit(url).hostname in {"creativecommons.org", "www.creativecommons.org"},
                })
            end = match.end() - len(suffix)
        parts.append({"text": line[end:]})
        lines.append(parts)
    return lines
