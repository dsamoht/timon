"""Command line entry point: start the local server and open a browser at it."""

import argparse
import os
import secrets
import shutil
import sys
import socket
import subprocess
import threading
import time
import webbrowser

from timon import __version__


def _free_port(host: str) -> int:
    with socket.socket() as sock:
        sock.bind((host, 0))
        return sock.getsockname()[1]


def _is_wsl() -> bool:
    """Running inside Windows Subsystem for Linux."""
    if os.environ.get("WSL_DISTRO_NAME"):
        return True
    try:
        with open("/proc/sys/kernel/osrelease") as handle:
            return "microsoft" in handle.read().lower()
    except OSError:
        return False


def _wsl_browser_command(url: str) -> list[str] | None:
    """How to open a URL in the Windows browser from inside WSL, if there is a way.

    Python's webbrowser finds no browser in WSL — there is none on the Linux
    side — and fails without a word. The one worth opening is Windows' own,
    and WSL2 forwards loopback to it, so the URL works there as it is.
    wslview (wslu) is the proper way when installed; cmd.exe is always there
    through interop. The empty argument is start's window title: without it,
    a quoted URL would be taken for one.
    """
    if shutil.which("wslview"):
        return ["wslview", url]
    if shutil.which("cmd.exe"):
        return ["cmd.exe", "/c", "start", "", url]
    return None


def _open_browser(url: str) -> None:
    # A BROWSER the user set is their answer, and webbrowser honours it.
    if _is_wsl() and not os.environ.get("BROWSER"):
        command = _wsl_browser_command(url)
        if command:
            try:
                # cmd.exe started from a Linux directory complains about UNC
                # paths on stderr; the browser opens regardless. Run from
                # a Windows-side folder when there is one to keep it quiet.
                subprocess.Popen(command, stdin=subprocess.DEVNULL,
                                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                 cwd="/mnt/c" if os.path.isdir("/mnt/c") else None)
                return
            except OSError:
                pass
    webbrowser.open(url)


# Seconds the server waits, once the last page has gone, before it exits —
# long enough for a reload, a restarted browser or a tab the OS put to sleep.
AUTO_QUIT_AFTER = 30.0


def _open_when_ready(host: str, port: int, url: str, timeout: float = 20.0) -> None:
    """Open the browser only once the server actually accepts connections."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        with socket.socket() as sock:
            sock.settimeout(0.25)
            if sock.connect_ex((host, port)) == 0:
                _open_browser(url)
                return
        time.sleep(0.1)


def _url(host: str, port: int, token: str) -> str:
    """The address the page is opened at, token and all (see app/gate.py)."""
    shown = f"[{host}]" if ":" in host else host
    return f"http://{shown}:{port}/?token={token}"


def _warn_exposed(host: str) -> None:
    print(f"timon: WARNING — listening on {host}, not on loopback.\n"
          "       Anyone who can reach this address and has the link below can\n"
          "       browse this machine's folders and launch workflows as you.\n"
          "       For a remote machine, prefer the default and an SSH tunnel:\n"
          "         ssh -L 8888:127.0.0.1:<port> <server>", file=sys.stderr)


def main() -> None:
    parser = argparse.ArgumentParser(
        prog="timon",
        description="Toolkit of Integrated MicrobiOme analysis "
                    "with support for Nanopore data",
    )
    parser.add_argument("--host", default="127.0.0.1",
                        help="interface to bind (default: loopback only)")
    parser.add_argument("--port", type=int,
                        help="port to bind (default: pick a free one)")
    parser.add_argument("--no-browser", action="store_true",
                        help="do not open a browser — use behind an SSH tunnel")
    parser.add_argument("--version", action="version",
                        version=f"timon {__version__}")
    args = parser.parse_args()

    # Imported here so --help and --version do not pay for the Flask import.
    from timon.app import create_app, socketio
    from timon.app.gate import is_loopback

    port = args.port or _free_port(args.host)
    token = secrets.token_urlsafe(32)
    url = _url(args.host, port, token)
    local = is_loopback(args.host)
    # Quitting when the last page closes is what makes timon feel like an
    # app on a laptop. Through a tunnel or over the network a page going away
    # is often the connection, not the user, so there it stays up.
    auto_quit = AUTO_QUIT_AFTER if local and not args.no_browser else 0

    if not local:
        _warn_exposed(args.host)
    if not args.no_browser:
        threading.Thread(target=_open_when_ready, args=(args.host, port, url),
                         daemon=True).start()

    print(f"timon {__version__} → {url}   (Ctrl-C to quit)")
    # Beside the server rather than before it: asking nextflow its version
    # starts a JVM, and the link above should not wait on that.
    threading.Thread(target=_report_setup, daemon=True).start()
    try:
        socketio.run(create_app(token=token, host=args.host, port=port,
                                auto_quit=auto_quit),
                     host=args.host, port=port, allow_unsafe_werkzeug=True)
    except KeyboardInterrupt:
        pass
    _report_running()


def _report_setup() -> None:
    """Say what this machine is missing before a run can start.

    The page says it too, but someone using --no-browser over SSH reads the
    terminal first, and the fix is a command typed there anyway.
    """
    from timon.app import model, presenters

    engine_tile = presenters.engine_view(model.engine())
    container = model.container()
    _print_setup(presenters.setup_steps(engine_tile, presenters.container_view(container)))
    # Asked here as well as by the page: it is what puts macOS's question
    # about the folder on screen while someone is still at the terminal.
    if container.mounts_unchecked:
        tile = presenters.container_view(model.check_mounts())
        _print_setup([{"label": tile["label"], "fix": tile["fix"]}] if tile["fix"] else [])


def _print_setup(setup: list[dict]) -> None:
    for item in setup:
        print(f"timon: {item['label']} — runs are disabled until it is fixed", file=sys.stderr)
        for step in item["fix"]:
            line = " ".join(part for part in (step["text"], step["href"]) if part)
            print(f"       {line}", file=sys.stderr)
            if step["code"]:
                print(f"         {step['code']}", file=sys.stderr)


def _report_running() -> None:
    """Say what is still going, now that quitting no longer stops it.

    A run is launched in a session of its own and writes to a file, so
    Ctrl-C here ends the page and not the workflow — which is the point,
    since a run is hours of compute. That is worth saying out loud, along
    with where to look: any timon on this machine finds a run that is still
    going, whichever folder it was started in.
    """
    from timon.app import model

    going = model.live.running()
    if not going:
        return
    print()
    for entry in going:
        print(f"timon: {entry.exp_id} is still running (process {entry.pid})")
        print(f"       output   {entry.out_dir}")
        print(f"       log      {entry.log}")
    print("       start timon again to watch it, or to stop it")
