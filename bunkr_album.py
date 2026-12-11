"""Run a Bunkr album through two independent gallery-dl file downloaders."""

from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
import logging
from pathlib import Path
import re
from threading import Event, Lock
from time import monotonic

from gallery_dl import job

HTTP_LIMIT = re.compile(r"(?:^|['\"])429(?:\s|$)")


class AlbumProgress:
    def __init__(self):
        self.count = 0
        self.completed = 0
        self.active = {}
        self.last_update = 0.0
        self.lock = Lock()

    def begin(self, key):
        with self.lock:
            self.active[key] = (0.0, 0)
            self._emit()

    def transfer(self, key, total, received, rate):
        with self.lock:
            fraction = min(1.0, received / total) if total else 0.0
            self.active[key] = (fraction, rate)
            if monotonic() - self.last_update >= 0.5:
                self._emit()

    def mark(self, key, event):
        with self.lock:
            self.active.pop(key, None)
            self.completed += 1
            print(event, flush=True)
            self._emit()

    def finish(self, key):
        with self.lock:
            if self.active.pop(key, None) is not None:
                self._emit()

    def _emit(self):
        self.last_update = monotonic()
        received = self.completed + sum(part for part, _ in self.active.values())
        rate = sum(rate for _, rate in self.active.values())
        fraction = min(1.0, received / self.count) if self.count else 0.0
        print(
            f"BAIXADOR:ALBUM|{self.completed}|{self.count}|{len(self.active)}|"
            f"{rate}|{fraction:.6f}",
            flush=True,
        )


class FileOutput:
    def __init__(self, progress, key):
        self.album = progress
        self.key = key

    def start(self, _path):
        self.album.begin(self.key)

    def progress(self, total, received, rate):
        self.album.transfer(self.key, total, received, rate)

    def success(self, _path):
        self.album.mark(self.key, "BAIXADOR:OK")

    def skip(self, _path):
        self.album.mark(self.key, "BAIXADOR:SKIP")


class RateLimitFilter(logging.Filter):
    def __init__(self, limited):
        super().__init__()
        self.limited = limited

    def filter(self, record):
        if record.levelno >= logging.WARNING and HTTP_LIMIT.search(record.getMessage()):
            self.limited.set()
        return True


def install():
    base_job = job.DownloadJob

    class BunkrAlbumJob(base_job):
        def __init__(self, url, parent=None):
            super().__init__(url, parent)
            self.parallel = self.extractor.category == "bunkr" and self.extractor.subcategory == "album"

        def run(self):
            if not self.parallel:
                return super().run()

            self.progress = AlbumProgress()
            self.limited = Event()
            self.pending = {}
            loggers = [logging.getLogger(name) for name in ("bunkr", "downloader.http")]
            rate_filter = RateLimitFilter(self.limited)
            for logger in loggers:
                logger.addFilter(rate_filter)
            try:
                with ThreadPoolExecutor(max_workers=2) as self.pool:
                    result = super().run()
                    while self.pending:
                        self._reap()
                return result | self.status
            finally:
                for logger in loggers:
                    logger.removeFilter(rate_filter)

        def handle_directory(self, kwdict):
            super().handle_directory(kwdict)
            if self.parallel:
                # The native downloader creates missing directories without
                # exist_ok. Prepare the destination before starting workers.
                Path(self.pathfmt.realdirectory).mkdir(parents=True, exist_ok=True)
                self.directory = kwdict.copy()
                self.progress.count = int(kwdict.get("count") or 0)

        def handle_url(self, url, kwdict):
            if not self.parallel:
                return super().handle_url(url, kwdict)

            self.pathfmt.set_filename(kwdict)
            filename = self.pathfmt.build_filename(kwdict)
            # gallery-dl may correct the extension after inspecting the file.
            key = self.pathfmt.directory + Path(filename).stem.casefold()
            while key in self.pending or len(self.pending) >= (1 if self.limited.is_set() else 2):
                self._reap()
            self.pending[key] = self.pool.submit(self._transfer, key, url, kwdict.copy(), self.directory)

        def _reap(self):
            done, _ = wait(tuple(self.pending.values()), return_when=FIRST_COMPLETED)
            for key, future in list(self.pending.items()):
                if future in done:
                    del self.pending[key]
                    try:
                        self.status |= future.result()
                    except Exception as error:
                        self.status |= 4
                        self.log.error("Falha ao baixar arquivo: %s", error)

        def _transfer(self, key, url, kwdict, directory):
            extractor = self.extractor.__class__.from_url(self.extractor.url)
            worker = base_job(extractor)
            extractor.initialize()
            worker.handle_directory(directory)
            worker.out = FileOutput(self.progress, key)
            try:
                worker.handle_url(url, kwdict)
                return worker.status
            finally:
                self.progress.finish(key)
                # gallery-dl caches its HTTP adapter across extractor sessions.
                # Leave the shared connection pool open for the other worker.
                extractor.session.adapters.clear()
                extractor.session.close()

    job.DownloadJob = BunkrAlbumJob
