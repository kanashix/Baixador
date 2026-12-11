import json
import sys
import unittest
from datetime import datetime
from hashlib import sha256
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event, Thread
from urllib.parse import parse_qs, urlsplit
from unittest.mock import patch

import requests


sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from engine import DownloadQueue, engine_command, validate_url
from coomer_original import _mirror_candidates


ORIGINAL = b"verified synthetic original"
DIGEST = sha256(ORIGINAL).hexdigest()
PATH = f"/{DIGEST[:2]}/{DIGEST[2:4]}/{DIGEST}.txt"
COOMER_MEDIA = "/coomer.st/data" + PATH
COOMER_POST = "/coomer.st/api/v1/onlyfans/user/example/post/73"
MIRROR_POST = "/p/434/9/onlyfans"
MIRROR_PROFILE = "/u/onlyfans/9/example"
MIRROR_MEDIA = "/img1.coomerfans.com/sample.txt"
LOGICAL_URL = "https://coomer.st/onlyfans/user/example/post/73"


class Fixture(BaseHTTPRequestHandler):
    def do_GET(self):
        request = urlsplit(self.path)
        route = request.path
        self.server.seen.append(route)
        if route == COOMER_POST:
            return self.send_document(json.dumps({"post": {
                "service": "onlyfans", "user": "example", "id": "73", "title": "Sample",
                "published": "2025-07-05T19:53:51",
                "file": {"path": PATH, "name": "original.txt"}, "attachments": [],
            }}))
        if route == "/coomer.st/api/v1/onlyfans/user/example/profile":
            return self.send_document('{"name":"example"}')
        if route == COOMER_MEDIA and self.server.mode == "canonical":
            return self.send_document(ORIGINAL)
        if route == "/coomerfans.com/" and parse_qs(request.query) == {"q": ["example"]}:
            return self.send_document(f'<a href="{MIRROR_PROFILE}">Example</a>')
        if route == "/coomerfans.com" + MIRROR_PROFILE:
            return self.send_document(
                '<h3><a href="/p/415/9/onlyfans">Another post</a></h3>'
                '<span>2025-07-05 19:53:50 &#43;0000 UTC</span>'
                f'<h3><a href="{MIRROR_POST}">Sample</a></h3>'
                '<span>2025-07-05 19:53:51 &#43;0000 UTC</span>'
            )
        if route == "/coomerfans.com" + MIRROR_POST:
            return self.send_document(
                '<div class="post-body"><img src="https://other.example/sample.txt">'
                '<source src="https://img1.coomerfans.com/sample.txt">\n                </div>'
            )
        if (
            route == MIRROR_MEDIA
            and self.headers.get("Referer") == "https://coomerfans.com" + MIRROR_POST
            and self.headers.get("User-Agent") == "Mozilla/5.0"
        ):
            if self.server.mode == "redirect":
                self.send_response(302)
                self.send_header("Location", "https://other.example/sample.txt")
                return self.end_headers()
            data = b"!" * len(ORIGINAL) if self.server.mode == "mismatch" else ORIGINAL
            return self.send_document(data)
        self.send_error(404)

    def send_document(self, document):
        if isinstance(document, str):
            document = document.encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/plain")
        self.send_header("Content-Length", str(len(document)))
        self.end_headers()
        self.wfile.write(document)

    def log_message(self, *_):
        pass


class CoomerMirrorTest(unittest.TestCase):
    def test_transient_failure_is_not_cached_for_the_next_file(self):
        candidates = (("https://img1.coomerfans.com/sample.txt", "https://coomerfans.com" + MIRROR_POST),)
        post = ("onlyfans", "example", datetime(2025, 7, 5, 19, 53, 51))
        try:
            with patch("coomer_original.discover", side_effect=[requests.Timeout(), candidates]) as discover:
                with self.assertRaises(requests.Timeout):
                    _mirror_candidates(*post)
                self.assertEqual(_mirror_candidates(*post), candidates)
                self.assertEqual(_mirror_candidates(*post), candidates)
                self.assertEqual(discover.call_count, 2)
        finally:
            _mirror_candidates.cache_clear()

    def test_queue_falls_back_only_to_verified_matching_post(self):
        with ThreadingHTTPServer(("127.0.0.1", 0), Fixture) as server, TemporaryDirectory() as folder:
            worker = Thread(target=server.serve_forever, daemon=True)
            worker.start()
            self.addCleanup(worker.join, 2)
            command = engine_command("Coomer")
            command[4] = f"""from urllib.parse import urlsplit, urlunsplit
import requests
original_send = requests.adapters.HTTPAdapter.send
def send(self, request, **kwargs):
    parts = urlsplit(request.url)
    request.url = urlunsplit(('http', '127.0.0.1:{server.server_port}',
                             '/' + parts.netloc + parts.path, parts.query, ''))
    kwargs['proxies'] = {{}}
    return original_send(self, request, **kwargs)
requests.adapters.HTTPAdapter.send = send
{command[4]}"""
            done = Event()
            messages = []

            def update(job):
                messages.append(job.detail)
                if job.status in {"done", "failed", "canceled"}:
                    done.set()

            queue = DownloadQueue(update, command)
            try:
                for mode in ("canonical", "verified", "mismatch", "redirect"):
                    with self.subTest(mode=mode):
                        server.mode, server.seen = mode, []
                        url, source = validate_url(LOGICAL_URL)
                        done.clear()
                        messages.clear()
                        job = queue.add(url, source, Path(folder) / mode)
                        self.assertTrue(done.wait(15), messages)
                        files = [p for p in job.destination.rglob("*") if p.is_file()]
                        mirror_was_used = MIRROR_MEDIA in server.seen
                        self.assertEqual(mirror_was_used, mode != "canonical")
                        self.assertFalse(any(path.startswith("/other.example/") for path in server.seen))
                        if mirror_was_used:
                            self.assertLess(server.seen.index(COOMER_MEDIA), server.seen.index(MIRROR_MEDIA))
                            self.assertIn("Buscando o original no Coomerfans…", messages)
                        if mode in {"verified", "canonical"}:
                            self.assertEqual(job.status, "done", messages)
                            self.assertEqual([p.read_bytes() for p in files], [ORIGINAL])
                            if mode == "verified":
                                self.assertIn("Original verificado pelo SHA-256 no Coomerfans.", messages)
                        else:
                            self.assertEqual(job.status, "failed", messages)
                            self.assertIn("Coomerfans", job.detail)
                            self.assertEqual(files, [])
            finally:
                queue.close()
                server.shutdown()


if __name__ == "__main__":
    unittest.main()
