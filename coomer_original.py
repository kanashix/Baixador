"""Public original-file routes reported by the pinned Coomer extractor."""

import hashlib
from functools import lru_cache
import mimetypes
from pathlib import Path
import re
from urllib.parse import urlsplit, urlunsplit

import requests

from coomer_mirror import USER_AGENT, discover


_ORIGINAL_PATH = re.compile(r"/([0-9a-f]{2})/([0-9a-f]{2})/([0-9a-f]{64})\.[a-zA-Z0-9]{1,12}")
_MEDIA_HOST = re.compile(r"n\d+\.coomer\.(?:st|su|party|cr)")
_ROUTES = "_baixador_original_routes"
_TIMEOUT = (3, 3)
_MISSING = object()


class _PublicSession(requests.Session):
    def __init__(self):
        super().__init__()
        self.trust_env = False

    def request(self, method, url, **kwargs):
        kwargs["allow_redirects"] = False
        return super().request(method, url, **kwargs)


def _original_path(path):
    match = _ORIGINAL_PATH.fullmatch(path) if isinstance(path, str) else None
    return bool(match and match[3].startswith(match[1] + match[2]))


def _published_url(server, path):
    if not isinstance(server, str) or not _original_path(path):
        return None
    if any(char.isspace() or not char.isprintable() for char in server):
        return None
    try:
        route = urlsplit(server)
        if (
            route.scheme != "https"
            or not _MEDIA_HOST.fullmatch(route.hostname or "")
            or route.username is not None
            or route.port not in {None, 443}
            or route.path not in {"", "/", "/data" + path}
            or route.query
            or route.fragment
        ):
            return None
    except ValueError:
        return None
    return urlunsplit(("https", route.hostname, "/data" + path, "", ""))


def _routes(detail, post):
    def listed(item, key):
        value = item.get(key)
        return value if isinstance(value, (list, tuple)) else ()

    originals = (post.get("file"), *listed(post, "attachments"))
    paths = {
        item["path"]: item.get("size")
        for item in originals
        if isinstance(item, dict) and _original_path(item.get("path"))
    }
    routes = {}
    published_originals = (*originals, *listed(detail, "attachments"), *listed(detail, "videos"))
    for records, is_preview_field in ((published_originals, False), (listed(detail, "previews"), True)):
        for item in records:
            if not isinstance(item, dict):
                continue
            path = item.get("path")
            url = _published_url(item.get("server"), path)
            if url is not None and path in paths:
                # A preview record can identify the CDN for an already
                # declared original. Its own URL and size are never reused.
                size = paths[path] or (None if is_preview_field else item.get("size"))
                by_url = routes.setdefault(path, {})
                by_url[url] = by_url.get(url) or size
    return routes


def _public_original(url, size):
    expected_type = mimetypes.guess_type(url)[0]
    try:
        with _PublicSession() as session:
            with session.head(url, timeout=_TIMEOUT, allow_redirects=False) as response:
                received_type = response.headers.get("Content-Type", "").partition(";")[0].strip().lower()
                received_size = int(response.headers.get("Content-Length", "0"))
                return (
                    response.status_code == 200
                    and received_size > 0
                    and (type(size) is not int or size <= 0 or size == received_size)
                    and received_type in {"application/octet-stream", expected_type}
                )
    except (requests.RequestException, ValueError):
        return False


def _matches_original(path, expected_hash):
    digest = hashlib.sha256()
    with path.open("rb") as file:
        for block in iter(lambda: file.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest() == expected_hash


def _download_alternate(job, native_download, url, expected_hash, referer=None):
    pathfmt = job.pathfmt
    downloader = job.get_downloader("https")
    if not downloader or not downloader.part or downloader.partdir:
        return False

    # The ordinary .part can always be resumed through the canonical route.
    # Give alternate bytes their own staging name until their hash matches.
    original_temp = pathfmt.temppath
    original_part = pathfmt.part
    stage_id = expected_hash[:16]
    if referer:
        stage_id += "-" + hashlib.sha256(urlsplit(url).path.encode()).hexdigest()[:16]
    staged = Path(pathfmt.realpath + ".coomer-" + stage_id + ".part")
    if staged.is_symlink():
        return False
    pathfmt.temppath = str(staged)
    pathfmt.part = True
    original_session = downloader.session
    metadata = pathfmt.kwdict
    adjust_extension = metadata.get("_http_adjust_extension", _MISSING)
    original_headers = metadata.get("_http_headers", _MISSING)
    metadata["_http_adjust_extension"] = False
    if referer:
        metadata["_http_headers"] = {"Referer": referer, "User-Agent": USER_AGENT}
    verified = False
    try:
        with _PublicSession() as session:
            downloader.session = session
            if native_download(job, url) and staged.is_file():
                verified = _matches_original(staged, expected_hash)
                if not verified:
                    staged.unlink()
                    job.log.warning("O arquivo alternativo do Coomer diverge do original publicado.")
            return verified
    finally:
        downloader.session = original_session
        if adjust_extension is _MISSING:
            metadata.pop("_http_adjust_extension", None)
        else:
            metadata["_http_adjust_extension"] = adjust_extension
        if referer:
            if original_headers is _MISSING:
                metadata.pop("_http_headers", None)
            else:
                metadata["_http_headers"] = original_headers
        if not verified:
            pathfmt.temppath = original_temp
            pathfmt.part = original_part


@lru_cache(maxsize=32)
def _mirror_candidates(service, username, published):
    with _PublicSession() as session:
        return discover(session, service, username, published)


def _mirror_download(job, native_download, expected_hash, path):
    metadata = job.pathfmt.kwdict
    published = metadata.get("date") if metadata.get("published") else None
    service = metadata.get("service")
    username = metadata.get("username") or metadata.get("user")
    if not isinstance(service, str) or not isinstance(username, str) or published is None:
        return False
    print("BAIXADOR:COOMER-MIRROR", flush=True)
    try:
        candidates = _mirror_candidates(service, username, published)
    except requests.RequestException as exc:
        job.log.warning("Falha ao buscar a publicação no Coomerfans (%s).", type(exc).__name__)
        return False
    index = metadata.get("num")
    if type(index) is int and 1 <= index <= len(candidates):
        candidates = (candidates[index - 1], *candidates[:index - 1], *candidates[index:])
    extension = Path(path).suffix.lower().replace(".jpeg", ".jpg")
    attempts = 0
    for candidate, referer in candidates:
        candidate_extension = Path(urlsplit(candidate).path).suffix.lower().replace(".jpeg", ".jpg")
        if candidate_extension != extension:
            continue
        if _download_alternate(job, native_download, candidate, expected_hash, referer):
            print("BAIXADOR:COOMER-VERIFIED", flush=True)
            return True
        attempts += 1
        if attempts >= 4:
            break
    return False


def install():
    """Apply the original-route selector inside an isolated gallery-dl process."""
    from gallery_dl.extractor.kemono import KemonoAPI
    from gallery_dl.job import DownloadJob

    creator_post = KemonoAPI.creator_post
    native_download = DownloadJob.download
    if getattr(native_download, "_baixador_coomer_original", False):
        return

    def creator_post_with_routes(self, service, creator_id, post_id):
        detail = creator_post(self, service, creator_id, post_id)
        if self.extractor.category != "coomer" or not isinstance(detail, dict):
            return detail
        post = detail.get("post", detail)
        if isinstance(post, dict):
            post[_ROUTES] = _routes(detail, post)
        return detail

    def download_with_original_route(self, url):
        if self.extractor.category == "coomer":
            pathfmt = self.pathfmt
            metadata = pathfmt.kwdict
            path = metadata.get("path")
            published = metadata.get(_ROUTES)
            if (
                metadata.get("original")
                and metadata.get("type") in {"file", "attachment", "archive"}
                and _original_path(path)
                and urlsplit(url).path == "/data" + path
                and pathfmt.realpath
            ):
                expected_hash = _ORIGINAL_PATH.fullmatch(path)[3]
                routes = published.get(path) if isinstance(published, dict) else None
                if routes and not pathfmt.part and not Path(pathfmt.realpath + ".part").exists():
                    for candidate, size in routes.items():
                        if candidate != url and _published_url(candidate, path) == candidate and _public_original(candidate, size):
                            if _download_alternate(self, native_download, candidate, expected_hash):
                                self.log.info("Verificado o SHA-256 do original na rota publicada pelo Coomer.")
                                return True
                if native_download(self, url):
                    return True
                return _mirror_download(self, native_download, expected_hash, path)
        return native_download(self, url)

    download_with_original_route._baixador_coomer_original = True
    KemonoAPI.creator_post = creator_post_with_routes
    DownloadJob.download = download_with_original_route
