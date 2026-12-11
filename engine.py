"""Validação de links e fila de downloads em um subprocesso isolado."""

from collections import deque
from dataclasses import dataclass, field
import json
import logging
import os
from pathlib import Path
import re
import signal
import subprocess
import sys
from tempfile import TemporaryFile
from threading import Condition, Thread, Timer, current_thread
from time import monotonic
from urllib.parse import urlsplit, urlunsplit


ENGINE_NAME = "gallery_dl-1.32.21-py3-none-any.whl"
MEGA_ENGINE_NAME = "megatools-1.12.2-system"
BINARY_DIR = Path(__file__).resolve().parent / ".engine"
BUNKR_HOSTS = frozenset({
    "bunkr.ac", "bunkr.ax", "bunkr.black", "bunkr.cat", "bunkr.ci",
    "bunkr.cr", "bunkr.fi", "bunkr.is", "bunkr.la", "bunkr.media",
    "bunkr.ph", "bunkr.pk", "bunkr.ps", "bunkr.red", "bunkr.ru",
    "bunkr.si", "bunkr.site", "bunkr.sk", "bunkr.su", "bunkr.to",
    "bunkr.ws", "bunkrr.ru", "bunkrr.su",
})
COOMER_HOSTS = frozenset({"coomer.st", "coomer.su", "coomer.party", "coomer.cr"})
BUNKR_PATH = re.compile(r"/[afvid]/[^/]+/?")
BUNKR_CDN = re.compile(r"cdn\d*\.bunkr\.ru")
EROME_HOST = re.compile(r"(?:[a-z]{2}\.)?erome\.com")
COOMER_PATH = re.compile(
    r"/(?:[^/]+/user/[^/]+(?:/post/[^/]+(?:/revisions?(?:/\d*)?)?)?"
    r"|posts|artists|(?:account/)?favorites)/?"
)
MEGA_HOSTS = frozenset({"mega.nz", "mega.co.nz", "mega.app"})
MEGA_HANDLE = r"[A-Za-z0-9_-]{8}"
MEGA_FILE_KEY = r"[A-Za-z0-9_=\-]{43}={0,2}"
MEGA_FOLDER_KEY = r"[A-Za-z0-9_-]{22}"
MEGA_LINK = re.compile(
    rf"(?:/file/{MEGA_HANDLE}\#{MEGA_FILE_KEY}"
    rf"|/folder/{MEGA_HANDLE}\#{MEGA_FOLDER_KEY}(?:/(?:file|folder)/{MEGA_HANDLE})?"
    rf"|/\#!{MEGA_HANDLE}!{MEGA_FILE_KEY}"
    rf"|/\#F!{MEGA_HANDLE}!{MEGA_FOLDER_KEY}(?:[!?]{MEGA_HANDLE})?)"
)
LOG_ERROR = re.compile(r"^\[[^\]]+\]\[(?:error|critical)\]\s*(.*)$", re.I)
LOG_WARNING = re.compile(r"^\[[^\]]+\]\[warning\]\s*(.*)$", re.I)
MEGA_PROGRESS = re.compile(r": (\d{1,3}(?:[.,]\d+)?)% - (.+)$")
RETRY_ATTEMPT = re.compile(r"\((\d+)/(\d+)\)$")
HTTP_LIMIT = re.compile(r"^['\"]?429(?:\s|$)")
COOMER_MEDIA_HOST = re.compile(r"\bn\d+\.coomer\.(?:st|su|party|cr)\b", re.I)
COOMER_MEDIA_TIMEOUT = "O servidor de mídia do Coomer não respondeu a tempo."
COOMER_MIRROR_FAILED = "O Coomer falhou e o Coomerfans não forneceu um arquivo com o SHA-256 esperado."
START_EVENT = "BAIXADOR:START"
PROGRESS_EVENT = "BAIXADOR:PROGRESS"
SAVED_EVENT = "BAIXADOR:OK"
EXISTING_EVENT = "BAIXADOR:SKIP"
ALBUM_EVENT = "BAIXADOR:ALBUM"
OUTPUT_MODE = json.dumps({
    "start": START_EVENT + "\n",
    "progress": PROGRESS_EVENT + "|{0}|{1}\n",
    "progress-total": PROGRESS_EVENT + "|{0}|{1}|{2}|{3}\n",
    "success": SAVED_EVENT + "\n",
    "skip": EXISTING_EVENT + "\n",
})


def validate_url(raw: str) -> tuple[str, str]:
    value = raw.strip()
    if not value or any(char.isspace() or not char.isprintable() for char in value):
        raise ValueError("Cole um link válido, sem espaços.")
    if "://" not in value:
        value = "https://" + value
    try:
        parts = urlsplit(value)
        host = parts.hostname or ""
        allowed_port = 443 if parts.scheme == "https" else 80
        if (
            parts.scheme not in {"http", "https"}
            or parts.username is not None
            or parts.port not in {None, allowed_port}
            or "\\" in value
        ):
            raise ValueError
    except ValueError:
        raise ValueError("Cole um endereço HTTP ou HTTPS válido.") from None

    host = host.removeprefix("www.")
    if host in MEGA_HOSTS:
        path = parts.path or "/"
        if not MEGA_LINK.fullmatch(f"{path}#{parts.fragment}"):
            raise ValueError("Cole o link público completo do MEGA, com a chave após #.")
        return urlunsplit(("https", "mega.nz", path, "", parts.fragment)), "MEGA"
    if host.removeprefix("app.") in BUNKR_HOSTS:
        source = "Bunkr"
        if not BUNKR_PATH.fullmatch(parts.path):
            raise ValueError("Cole o link de um álbum ou arquivo do Bunkr.")
    elif BUNKR_CDN.fullmatch(host) and len(parts.path) > 1:
        source = "Bunkr"
    elif EROME_HOST.fullmatch(host):
        source = "EroMe"
        album = re.fullmatch(r"/a/\w+/?", parts.path)
        profile = re.fullmatch(r"/(?!a/|search/)[^/]+/?", parts.path)
        if parts.path.rstrip("/") == "/search":
            profile = parts.query.startswith("q=") and len(parts.query) > 2
        if not (album or profile) or parts.path.rstrip("/") == "/a":
            raise ValueError("Cole o link de um álbum, perfil ou busca do EroMe.")
        if host == "erome.com":
            host = "www.erome.com"
    elif host.removeprefix("beta.") in COOMER_HOSTS:
        source = "Coomer"
        if not COOMER_PATH.fullmatch(parts.path):
            raise ValueError("Cole o link de uma publicação, perfil ou listagem do Coomer.")
    else:
        raise ValueError("Use um link do Bunkr, do EroMe, do Coomer ou do MEGA.")

    return urlunsplit(("https", host, parts.path, parts.query, "")), source


def default_destination() -> Path:
    home = Path.home()
    try:
        downloads = subprocess.check_output(
            ["xdg-user-dir", "DOWNLOAD"], text=True, timeout=1,
            stderr=subprocess.DEVNULL,
        ).strip()
        folder = Path(downloads)
        if folder.is_absolute() and folder != home:
            return folder / "Baixador"
    except (OSError, subprocess.SubprocessError):
        pass
    return home / "Downloads" / "Baixador"


def engine_command(source: str = "") -> list[str]:
    if source == "MEGA":
        binary = BINARY_DIR / MEGA_ENGINE_NAME
        if not os.access(binary, os.X_OK):
            raise FileNotFoundError("Motor do MEGA ausente. Execute ./preparar.sh.")
        return [str(binary)]
    wheel = BINARY_DIR / ENGINE_NAME
    if not wheel.is_file():
        raise FileNotFoundError("Motor ausente. Execute ./preparar.sh no diretório do projeto.")
    addon = {"Bunkr": "bunkr_album", "Coomer": "coomer_original"}.get(source)
    runner = "import runpy, sys; sys.path.insert(0, sys.argv.pop(1)); "
    arguments = [str(wheel)]
    if addon:
        runner += f"sys.path.append(sys.argv.pop(1)); import {addon}; {addon}.install(); "
        arguments.append(str(BINARY_DIR.parent))
    runner += "runpy.run_module('gallery_dl', run_name='__main__')"
    return [
        sys.executable, "-I", "-u", "-c",
        runner, *arguments,
    ]


@dataclass(eq=False)
class Job:
    url: str
    source: str
    destination: Path
    status: str = "queued"
    detail: str = "Aguardando a vez."
    progress: float | None = None
    _cancel_requested: bool = field(default=False, repr=False)


class DownloadQueue:
    """Executa uma tarefa por vez. on_update pode ser chamado na thread da fila."""

    def __init__(self, on_update, command=None):
        self._on_update = on_update
        self._command = command
        self._condition = Condition()
        self._waiting = deque()
        self._active = None
        self._process = None
        self._kill_timer = None
        self._closed = False
        self._worker = Thread(target=self._work, name="baixador", daemon=True)
        self._worker.start()

    def add(self, url: str, source: str, destination: Path) -> Job:
        job = Job(url, source, Path(destination).expanduser().absolute())
        with self._condition:
            if self._closed:
                raise RuntimeError("A fila foi encerrada.")
            self._waiting.append(job)
            self._condition.notify()
        return job

    def cancel(self, job: Job) -> None:
        with self._condition:
            if job in self._waiting:
                self._waiting.remove(job)
                job.status = "canceled"
                job.detail = "Removido da fila."
            elif job is self._active and not job._cancel_requested:
                self._cancel_active()
            else:
                return
        self._notify(job)

    def retry(self, job: Job) -> Job:
        with self._condition:
            if self._closed:
                raise RuntimeError("A fila foi encerrada.")
            if job.status in {"failed", "canceled"}:
                job._cancel_requested = False
                job.status = "queued"
                job.detail = "Aguardando a vez."
                self._waiting.append(job)
                self._condition.notify()
        self._notify(job)
        return job

    def close(self) -> None:
        with self._condition:
            self._closed = True
            for job in self._waiting:
                job.status = "canceled"
                job.detail = "Fila encerrada."
            self._waiting.clear()
            if self._active is not None and not self._active._cancel_requested:
                self._cancel_active()
            self._condition.notify_all()
        if current_thread() is not self._worker:
            self._worker.join(timeout=1.5)

    def _notify(self, job):
        try:
            self._on_update(job)
        except Exception:
            logging.getLogger(__name__).exception("Falha ao atualizar a interface.")

    def _cancel_active(self):
        self._active._cancel_requested = True
        self._active.detail = "Cancelando…"
        self._active.progress = None
        if self._process is not None:
            process = self._process
            self._signal(process, signal.SIGTERM)
            self._kill_timer = Timer(0.75, self._force_stop, args=(process,))
            self._kill_timer.daemon = True
            self._kill_timer.start()

    @staticmethod
    def _signal(process, sig):
        try:
            os.killpg(process.pid, sig)
        except ProcessLookupError:
            pass

    def _force_stop(self, process):
        with self._condition:
            if process is self._process:
                self._signal(process, signal.SIGKILL)

    def _work(self):
        while True:
            with self._condition:
                self._condition.wait_for(lambda: self._closed or self._waiting)
                if self._closed:
                    return
                job = self._active = self._waiting.popleft()
                job.status = "running"
                job.detail = "Baixando arquivos do MEGA…" if job.source == "MEGA" else "Procurando arquivos…"
            self._notify(job)

            try:
                status, detail = self._download(job)
            except OSError as exc:
                status, detail = "failed", _safe_detail(str(exc))

            with self._condition:
                if self._kill_timer is not None:
                    self._kill_timer.cancel()
                    self._kill_timer = None
                self._process = self._active = None
                if job._cancel_requested:
                    status, detail = "canceled", "Download cancelado."
                job.status, job.detail = status, detail
                job.progress = None
            self._notify(job)

    def _download(self, job):
        command = self._command if self._command is not None else engine_command(job.source)
        if job.source == "MEGA":
            return self._download_mega(job, command)

        job.destination.mkdir(parents=True, exist_ok=True)
        media_timeout = 8 if job.source == "Coomer" else 25
        media_retries = 1 if job.source == "Coomer" else 3
        args = [
            *command, "--config-ignore", "--no-input", "--no-colors",
            "--cache-file", ":memory:", "--destination", ".",
            "-o", "extractor.coomer.original=true",
            "-o", "extractor.timeout=15",
            "-o", "extractor.retries=2",
            "-o", f"downloader.http.timeout={media_timeout}",
            "-o", f"downloader.http.retries={media_retries}",
            "-o", "downloader.http.chunk-size=262144",
            "-o", "downloader.http.progress=0.5",
            "-o", "output.shorten=false",
            "-o", f"output.mode={OUTPUT_MODE}",
            "--", job.url,
        ]
        process = self._start(job, args, job.destination, subprocess.STDOUT)
        if process is None:
            return "canceled", "Download cancelado."

        saved = existing = 0
        last_update = 0.0
        last_error = last_message = ""
        coomer_media_timed_out = False
        coomer_mirror_used = False
        album_progress = False
        with process.stdout:
            for output in process.stdout:
                line = output.rstrip("\r\n")
                if line == SAVED_EVENT:
                    saved += 1
                elif line == EXISTING_EVENT:
                    existing += 1
                elif line == START_EVENT:
                    last_update = 0.0
                    coomer_media_timed_out = False
                    self._report(job, "Recebendo arquivo…")
                    continue
                elif line == "BAIXADOR:COOMER-MIRROR":
                    coomer_mirror_used = True
                    self._report(job, "Buscando o original no Coomerfans…")
                    continue
                elif line == "BAIXADOR:COOMER-VERIFIED":
                    coomer_mirror_used = False
                    self._report(job, "Original verificado pelo SHA-256 no Coomerfans.")
                    continue
                elif line.startswith(ALBUM_EVENT + "|"):
                    album_progress = True
                    self._report(job, *_album_progress(line))
                    continue
                elif line.startswith(PROGRESS_EVENT + "|"):
                    now = monotonic()
                    if now - last_update >= 0.5:
                        last_update = now
                        self._report(job, *_gallery_progress(line))
                    continue
                else:
                    if match := LOG_ERROR.match(line):
                        last_error = _safe_detail(match[1])
                        if "Failed to download" in last_error:
                            if coomer_mirror_used:
                                last_error = COOMER_MIRROR_FAILED
                            elif coomer_media_timed_out:
                                last_error = COOMER_MEDIA_TIMEOUT
                            coomer_mirror_used = False
                    elif match := LOG_WARNING.match(line):
                        warning = match[1]
                        if job.source == "Coomer" and COOMER_MEDIA_HOST.search(warning) and "timed out" in warning.lower():
                            coomer_media_timed_out = True
                        if HTTP_LIMIT.match(warning):
                            self._report(job, "Servidor limitou as solicitações. Aguardando nova tentativa…")
                        elif attempt := RETRY_ATTEMPT.search(warning):
                            detail = COOMER_MEDIA_TIMEOUT if coomer_media_timed_out else "Conexão interrompida."
                            if attempt[1] != attempt[2]:
                                detail = f"{detail} Nova tentativa ({attempt[1]}/{attempt[2]})…"
                            self._report(job, detail)
                    if line.strip():
                        last_message = _safe_detail(line)
                    continue

                if not album_progress:
                    self._report(job, _count_detail(saved, existing))

        code = process.wait()
        if code or last_error:
            message = last_error or last_message or f"Erro do motor de download ({code})."
            if saved or existing:
                message = f"{_count_detail(saved, existing)}. {message}"
            return "failed", message
        if not (saved or existing):
            return "failed", "Nenhum arquivo disponível nesse link."
        return "done", _count_detail(saved, existing)

    def _download_mega(self, job, command):
        parts = urlsplit(job.url)
        handle = parts.path.rsplit("/", 1)[-1] if parts.path != "/" else parts.fragment.split("!")[1]
        destination = job.destination / "MEGA" / handle
        destination.mkdir(parents=True, exist_ok=True)
        args = [*command, "dl", "--ignore-config-file", "--print-names",
                "--path", ".", "--", job.url]
        saved = existing = 0
        last_error = ""
        with TemporaryFile(mode="w+t", encoding="utf-8", errors="replace") as errors:
            process = self._start(job, args, destination, errors)
            if process is None:
                return "canceled", "Download cancelado."
            with process.stdout:
                for output in process.stdout:
                    line = output.rstrip("\r\n")
                    if _mega_saved_file(destination, line):
                        saved += 1
                        self._report(job, _count_detail(saved, existing))
                    elif match := MEGA_PROGRESS.search(line):
                        percent = float(match[1].replace(",", "."))
                        detail = match[2].replace(" of ", " de ").removeprefix("done ").replace("avg. ", "média ")
                        detail = f"{match[1]}% · {detail}"
                        self._report(job, _safe_detail(detail), min(percent, 100) / 100)
            code = process.wait()
            errors.seek(0)
            for line in errors:
                if line.startswith("ERROR: File already exists at ") or ": Local file already exists: " in line:
                    existing += 1
                elif line.startswith("ERROR:"):
                    last_error = _safe_detail(line.partition(":")[2].replace(parts.fragment, "…"))

        if last_error or (code and not existing):
            message = last_error or f"Erro do motor do MEGA ({code})."
            if saved or existing:
                message = f"{_count_detail(saved, existing)}. {message}"
            return "failed", message
        if not (saved or existing):
            return "done", "Nenhum arquivo na pasta compartilhada."
        return "done", _count_detail(saved, existing)

    def _report(self, job, detail, progress=None):
        with self._condition:
            if job._cancel_requested:
                return
            job.detail = detail
            job.progress = progress
        self._notify(job)

    def _start(self, job, args, destination, stderr):
        with self._condition:
            if job._cancel_requested:
                return None
            self._process = subprocess.Popen(
                args, cwd=destination, stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE, stderr=stderr,
                text=True, encoding="utf-8", errors="replace",
                start_new_session=True,
            )
            return self._process


def _gallery_progress(line):
    fields = line.split("|")
    size = f"{fields[1]}B"
    rate = f"{fields[2]}B/s"
    if len(fields) == 5 and fields[4].isdigit():
        percent = min(int(fields[4]), 100)
        return f"{percent}% · {size} de {fields[3]}B · {rate}", percent / 100
    return f"{size} recebidos · {rate}", None


def _album_progress(line):
    _, completed, total, active, rate, fraction = line.split("|")
    detail = f"{completed}/{total} arquivos" if total != "0" else f"{completed} concluídos"
    if active != "0":
        detail += f" · {active} em andamento"
    if rate != "0":
        detail += f" · {int(rate) / 1e6:.2f}MB/s"
    return detail, float(fraction) if total != "0" else None


def _mega_saved_file(destination, name):
    if not name or "\0" in name:
        return False
    try:
        file = (destination / name).resolve()
        return file.is_relative_to(destination.resolve()) and file.is_file()
    except (OSError, RuntimeError):
        return False


def _count_detail(saved, existing):
    new = "arquivo baixado" if saved == 1 else "arquivos baixados"
    old = "já existia" if existing == 1 else "já existiam"
    if not existing:
        return f"{saved} {new}"
    if not saved:
        noun = "arquivo" if existing == 1 else "arquivos"
        return f"{existing} {noun} {old} na pasta"
    return f"{saved} {new} · {existing} {old} na pasta"


def _safe_detail(message):
    return "".join(char for char in message if char.isprintable()).strip()[:400]
