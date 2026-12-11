"""Discover a public Coomerfans post corresponding to a Coomer publication."""

from datetime import datetime
from html import unescape
from itertools import islice
import re
from time import monotonic
from urllib.parse import urlsplit

import requests


ROOT = "https://coomerfans.com"
USER_AGENT = "Mozilla/5.0"
PROFILE = re.compile(r'href="(/u/(\w+)/(\d+)/([\w.-]+))"')
POST = re.compile(
    r'<h3><a href="(/p/\d+/\d+/\w+)">(?:(?!<h3>).)*?'
    r'<span[^>]*>(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}) (?:&#43;|\+)0000 UTC</span>',
    re.DOTALL,
)
MEDIA = re.compile(r'<(?:img|source) src="([^"]+)"')
MEDIA_HOST = re.compile(r"img\d+\.coomerfans\.com")
USERNAME = re.compile(r"[a-zA-Z0-9_.-]{1,96}")
MAX_HTML = 2 * 1024 * 1024


def _page(session, path, deadline, params=None):
    remaining = deadline - monotonic()
    if remaining <= 0:
        raise requests.Timeout("Coomerfans discovery timed out")
    timeout = (min(4, remaining), min(5, remaining))
    with session.get(ROOT + path, params=params, timeout=timeout, stream=True) as response:
        if response.status_code == 429 or response.status_code >= 500:
            response.raise_for_status()
        if response.status_code != 200:
            return ""
        data = bytearray()
        for chunk in response.iter_content(65536):
            data.extend(chunk)
            if monotonic() >= deadline:
                raise requests.Timeout("Coomerfans discovery timed out")
            if len(data) > MAX_HTML:
                return ""
        return data.decode("utf-8", errors="replace")


def _media_url(raw):
    url = unescape(raw)
    if "\\" in url or any(char.isspace() or not char.isprintable() for char in url):
        return None
    try:
        parsed = urlsplit(url)
        if (
            parsed.scheme == "https"
            and MEDIA_HOST.fullmatch(parsed.hostname or "")
            and parsed.username is None
            and parsed.port in {None, 443}
            and not parsed.fragment
        ):
            return url
    except ValueError:
        return None
    return None


def discover(session, service, username, published):
    """Return vetted media URLs and their post referer, with bounded discovery."""
    if not isinstance(service, str) or not isinstance(username, str) or not USERNAME.fullmatch(username):
        return ()
    if not isinstance(published, datetime):
        return ()
    target = published.strftime("%Y-%m-%d %H:%M:%S")
    deadline = monotonic() + 20
    session.headers["User-Agent"] = USER_AGENT
    search = _page(session, "/", deadline, {"q": username})
    profiles = {
        (route, creator_id)
        for route, source, creator_id, name in PROFILE.findall(search)
        if source == service and name.casefold() == username.casefold()
    }
    if len(profiles) != 1:
        return ()
    profile, creator_id = profiles.pop()
    suffix = f"/{creator_id}/{service}"
    for page_number in range(1, 6):
        page = _page(session, profile, deadline, {"page": page_number})
        for candidate, date in POST.findall(page):
            if date == target and candidate.endswith(suffix):
                post = _page(session, candidate, deadline)
                body = post.partition('class="post-body"')[2].partition("\n                </div>")[0]
                urls = dict.fromkeys(url for raw in MEDIA.findall(body) if (url := _media_url(raw)))
                return tuple((url, ROOT + candidate) for url in islice(urls, 24))
        if ">Next</a>" not in page:
            break
    return ()
