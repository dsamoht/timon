"""Who this timon answers: the browser it was opened in, and nothing else.

timon can list the machine's folders and launch workflows whose parameters
reach a shell, and it does that for whoever sends the request. Binding to
loopback keeps other machines out but not other *pages*: any site open in the
same browser can send a form to ``127.0.0.1:<port>``, and one that rebinds
its own hostname to 127.0.0.1 can read the answers too. So the server needs
to know the request came from its own page, the way Jupyter does:

- a token is made at launch and is part of the URL timon opens (and prints).
  The first request carrying it is answered with a cookie and sent back to
  the same address without it, so it does not linger in the address bar.
- every request after that, HTTP and Socket.IO alike, has to carry the
  cookie. It is ``SameSite=Strict``, so a form posted from another site
  arrives without it, and it belongs to the host it was set on, so a
  rebound hostname never has it.
- on loopback, a request naming any other host is refused before the
  cookie is looked at — a rebinding attack cannot also forge the Host
  header its own browser sends.

One part of the page cannot carry a cookie: a pipeline's report is shown
sandboxed, with an origin of its own, and a browser treats what such a
document fetches — the stylesheet beside it, its scripts — as cross-site.
So the bytes of a result are served under ``/results/raw/<key>/``, a key
derived from the token that opens nothing but that route. A report's
relative links resolve under the same key on their own, and a report that
reads its own address and sends it somewhere has given away the results it
is part of and nothing else — the folders, the runs and the run button stay
behind the cookie.

The token lives in this process only. Restarting timon makes a new one,
which is what turns an old tab into a page that says where to look.
"""

from __future__ import annotations

import hashlib
import hmac
import ipaddress
from urllib.parse import urlencode

from flask import Flask, Request, Response, redirect, request

PARAM = "token"

LOOPBACK_NAMES = {"localhost"}

REFUSED_PAGE = """<!doctype html>
<meta charset="utf-8"><title>timon</title>
<body style="font-family: system-ui, sans-serif; max-width: 34rem; margin: 4rem auto;
             padding: 0 1rem; line-height: 1.5">
<h1 style="font-size: 1.2rem">This page is not connected to timon</h1>
<p>timon only answers the browser it was opened in. Open the link it printed
in the terminal, the one ending in <code>?token=…</code>.
If timon has been restarted since this page was opened, that link is new.</p>
"""

WRONG_HOST = ("timon only answers to localhost. Open the link it printed in "
              "the terminal.\n")


def is_loopback(host: str) -> bool:
    """Whether a bind address or a hostname is this machine and nothing more."""
    host = host.strip("[]").lower()
    if host in LOOPBACK_NAMES:
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def _hostname(host_header: str) -> str:
    """The name in a Host header, without its port. IPv6 comes bracketed."""
    if host_header.startswith("["):
        return host_header[1:].split("]", 1)[0]
    name, _, port = host_header.rpartition(":")
    return name if name and port.isdigit() else host_header


def cookie_name(app: Flask) -> str:
    """Per port: cookies are not, so two timons would overwrite each other's."""
    port = app.config.get("TIMON_PORT")
    return f"timon_{port}" if port else "timon"


def same(given: str, token: str) -> bool:
    # Bytes, because compare_digest refuses a str that is not ASCII, and a
    # cookie is whatever the client chose to send.
    return hmac.compare_digest(given.encode(), token.encode())


def raw_key(app: Flask) -> str:
    """The key results are read under: the token's, but no use as the token."""
    token = app.config.get("TIMON_TOKEN") or ""
    return hmac.new(token.encode(), b"results/raw", hashlib.sha256).hexdigest()[:32]


def raw_prefix(app: Flask) -> str:
    return f"/results/raw/{raw_key(app)}/"


def refusal(app: Flask, req: Request) -> str:
    """Why ``req`` is not answered — "host", "token" — or "" if it is.

    The one rule, read by the HTTP guard below and by the Socket.IO connect
    handler, which Flask's before_request never sees.
    """
    token = app.config.get("TIMON_TOKEN")
    if not token:
        return ""
    bound = app.config.get("TIMON_HOST") or "127.0.0.1"
    # Only on loopback: bound to an interface, timon is reached by whatever
    # name or address the network gives it, and the token is the guard.
    if is_loopback(bound) and not is_loopback(_hostname(req.host)):
        return "host"
    if req.method in ("GET", "HEAD") and req.path.startswith(raw_prefix(app)):
        return ""      # the route checks the key; see the module docstring
    if same(req.cookies.get(cookie_name(app), ""), token):
        return ""
    return "token"


def install(app: Flask) -> None:
    @app.before_request
    def _guard():
        why = refusal(app, request)
        if not why:
            return None
        if why == "host":
            return Response(WRONG_HOST, 403, mimetype="text/plain")
        given = request.args.get(PARAM, "")
        if request.method == "GET" and given and same(given, app.config["TIMON_TOKEN"]):
            rest = [(k, v) for k, v in request.args.items(multi=True) if k != PARAM]
            response = redirect(request.path + (f"?{urlencode(rest)}" if rest else ""))
            response.set_cookie(cookie_name(app), app.config["TIMON_TOKEN"],
                                httponly=True, samesite="Strict", path="/")
            return response
        return Response(REFUSED_PAGE, 403, mimetype="text/html")
