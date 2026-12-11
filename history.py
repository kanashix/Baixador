"""Read and persist the most recent completed download links."""

import json
from pathlib import Path
from tempfile import NamedTemporaryFile

from engine import validate_url


HISTORY_LIMIT = 20


def load_history(path: Path) -> list[tuple[str, str]]:
    try:
        with path.open(encoding="utf-8") as stream:
            links = json.load(stream)
    except FileNotFoundError:
        return []
    if not isinstance(links, list):
        raise ValueError("The history must contain a list of links")

    recent = {}
    for link in links:
        if not isinstance(link, str):
            continue
        try:
            url, source = validate_url(link)
        except ValueError:
            continue
        recent.setdefault(url, source)
        if len(recent) == HISTORY_LIMIT:
            break
    return list(recent.items())


def save_history(path: Path, recent: list[tuple[str, str]]) -> None:
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as stream:
        temporary = Path(stream.name)
        try:
            json.dump([url for url, _ in recent], stream, ensure_ascii=False)
            stream.close()
            temporary.replace(path)
        finally:
            temporary.unlink(missing_ok=True)
