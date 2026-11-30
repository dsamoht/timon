"""Reads that live on a web server rather than on this machine.

Nextflow stages an ``http``, ``https`` or ``ftp`` path into a task by
itself, so a sample sheet may name one where it would name a file. What
timon cannot do is look at it the way it looks at a local file — open it,
see whether it holds reads — without downloading it. So the one thing asked
of a web address before a run is that it **answers**: a server that says 404,
or no server at all, is a run that dies in its first task, hours after the
sheet was saved.

Nothing is downloaded. A HEAD request is asked first; a server that refuses
HEAD (many object stores sign a URL for GET only) is asked for its first byte.
"""

from __future__ import annotations

import re
import socket
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import unquote, urlsplit

# The schemes nextflow's file() turns into a path it can stage.
URL_RE = re.compile(r"^(https?|ftp)://[^\s/?#]+", re.IGNORECASE)

# A sheet is saved while someone waits on the button, so a server is given
# this long to answer — per address, and the addresses are asked together.
TIMEOUT = 10
WORKERS = 8

# A server that will not say HEAD answers one of these to it; the same
# question asked with GET is the fair second try.
_NO_HEAD = {400, 403, 405, 501}


def is_url(value: str) -> bool:
    return bool(URL_RE.match(value.strip()))


def basename(url: str) -> str:
    """The file a URL names: its path's last part, without query or fragment."""
    return unquote(urlsplit(url).path.rstrip("/").rsplit("/", 1)[-1])


def _request(url: str, method: str) -> urllib.request.Request:
    request = urllib.request.Request(url, method=method,
                                     headers={"User-Agent": "timon"})
    if method == "GET":
        request.add_header("Range", "bytes=0-0")
    return request


def _size(response) -> int | None:
    """What the server says the file holds, where it says it at all."""
    total = (response.headers.get("Content-Range") or "").rpartition("/")[2]
    if total.isdigit():
        return int(total)
    length = response.headers.get("Content-Length")
    if getattr(response, "status", None) != 206 and length and length.isdigit():
        return int(length)
    return None


def probe(url: str, timeout: float = TIMEOUT) -> tuple[str | None, int | None]:
    """Whether a URL can be fetched: (the reason it cannot, its size).

    The reason is None when it answered; the size is None when the server
    did not say. Never raises — an unreachable address is an answer.
    """
    methods = ("GET",) if url.lower().startswith("ftp") else ("HEAD", "GET")
    for method in methods:
        try:
            with urllib.request.urlopen(_request(url, method), timeout=timeout) as response:
                if method == "GET":
                    response.read(1)
                return None, _size(response)
        except urllib.error.HTTPError as exc:
            if method == "HEAD" and exc.code in _NO_HEAD:
                continue
            if exc.code == 404:
                return "is not on the server (HTTP 404)", None
            return f"was refused by the server (HTTP {exc.code})", None
        except (TimeoutError, socket.timeout):
            return f"did not answer within {timeout:g} s", None
        except urllib.error.URLError as exc:
            reason = exc.reason
            if isinstance(reason, (TimeoutError, socket.timeout)):
                return f"did not answer within {timeout:g} s", None
            return f"cannot be reached — {getattr(reason, 'strerror', None) or reason}", None
        except (OSError, ValueError) as exc:
            return f"cannot be reached — {exc}", None
    return "cannot be reached", None


def probe_all(urls) -> dict[str, tuple[str | None, int | None]]:
    """Every address asked at once: a sheet of forty is not forty timeouts."""
    unique = list(dict.fromkeys(urls))
    if not unique:
        return {}
    with ThreadPoolExecutor(max_workers=min(WORKERS, len(unique))) as pool:
        return dict(zip(unique, pool.map(probe, unique)))
