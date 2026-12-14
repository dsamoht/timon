"""Fetching a reference database onto this machine.

A database timon cannot find is the commonest thing standing between a fresh
install and a first run, and every user fixes it the same way: read the
publisher's page, copy a URL, wait for some gigabytes, unpack them, and point
timon at what came out. This module does that act instead, from the sources
declared in ``config.DB_SOURCES`` — which is the only place a URL is written
down, so the page offers exactly what timon knows how to fetch.

It is handed databases and either refuses up front (nothing declared to fetch
it from, one already going, something already there, a variable pointing
timon somewhere a download would not land) or gets on with it. It lands each
one under the name ``timon.paths`` looks for, which is the whole of how a
pipeline comes to be pointed at it: nothing has to be told where it went.
Which databases a run is missing is the experiment's answer, and how a
half-finished download is worded is the presenter's.

**A download outlives the timon that started it.** Each one is a process of
its own (``_main``, see ``WORKER``), launched in a session of its
own as nextflow is, because a database is gigabytes and the page that asked
for it is not worth losing them for. What it is doing is a record under
``paths.state_root()/downloads``, which the worker rewrites as it goes and any
timon reads — so a timon started later, or in another folder, shows the same
download arriving rather than offering to start it again. Whether the worker
is really still there is asked of the operating system the way ``live`` asks
about a run (its pid *and* when it started), and a record left by one that
died is closed off as failed the first time it is read.

Nothing is written where timon looks until the whole file is there and, if it
is an archive, has been unpacked: bytes go to a ``.part`` file and the rename
into ``db_root()`` is the last thing that happens. So a database that exists is
a database that is complete, and recognising one needs nothing from the
download — the timon that sees it is whichever one looks next.
"""

from __future__ import annotations

import dataclasses
import hashlib
import json
import os
import shlex
import shutil
import subprocess
import sys
import tarfile
import threading
import time
import urllib.request
from dataclasses import dataclass
from pathlib import Path

from ...paths import REFERENCE_DATA, db_root, state_root
from ..config import DATABASE_BUNDLE, DB_SOURCES
from . import live

# Big enough that the loop is not the bottleneck on a fast link, small enough
# that a cancel is acted on promptly: the flag is only read between chunks.
CHUNK = 1 << 20
# Applies to making the connection and to each read, not to the download as a
# whole — a 100 GB package is hours, and hours is not a fault.
TIMEOUT = 60

DOWNLOADING = "downloading"
UNPACKING   = "unpacking"
DONE        = "done"
FAILED      = "failed"
CANCELLED   = "cancelled"

LIVE_STATES = (DOWNLOADING, UNPACKING)

# A database built by its own tool in a container (``image`` in DB_SOURCES)
# is built into a folder of this name inside the staging directory, which is
# the only thing bound into the container. Named so the worker can take the
# container down by name when it is stopped.
BUILD_PREFIX = "timon-db-"
BUILD_MOUNT  = "/timon-db"
# How often a build's staging folder is measured for the page's byte count,
# and how often a cancel is looked for.
BUILD_POLL = 2.0
# The engines a build can be run with, as nextflow profiles: what runs
# containers locally and takes a docker image.
BUILD_ENGINES = ("docker", "singularity", "apptainer")
# How often the worker rewrites its record while bytes arrive: often enough
# for a progress bar the page polls each second, rarely enough that writing
# it costs nothing beside the download.
PUBLISH_EVERY = 0.5


class DownloadError(Exception):
    """A download that was refused before anything was fetched."""


class Damaged(Exception):
    """What arrived is not the file that was published: short, or not it."""


@dataclass(frozen=True)
class Source:
    """One declared way to get one database, from config.DB_SOURCES.

    One per build where a database is published in more than one — the two
    caps of the Kraken2 index — and exactly one otherwise, which is what lets
    everything past here treat both declarations the same way.
    """

    db: str
    variant: str          # "" for a database published only one way
    label: str
    size: str
    url: str
    archive: bool
    install_as: str
    description: str
    note: str             # what sets this build apart from its siblings
    md5: str | None = None  # None where the publisher gives nothing to check
    # A database nobody publishes as a file is built instead: ``command``
    # run in ``image``, with "{out}" standing for the folder to build into.
    image: str = ""
    command: tuple[str, ...] = ()

    def destination(self) -> Path:
        """Where it lands. Resolved on each ask, as TIMON_DB_DIR is."""
        return db_root() / self.install_as


def variants(db: str) -> list[Source]:
    """Every build this database is published in, the default one first.

    A database declared without variants *is* its one variant: the entry is
    read as the build, so a caller never has to ask which shape it was
    written in. Empty for a database nothing is published for.
    """
    entry = DB_SOURCES.get(db)
    if entry is None:
        return []

    shared = {key: value for key, value in entry.items()
              if key not in ("variants", "default")}
    declared = entry.get("variants") or [{"id": ""}]
    built = [_source(db, {**shared, **one}) for one in declared]
    # The default first, so a caller that wants "the build to fetch" can take
    # the head of the list and the page can offer them in a settled order.
    wanted = entry.get("default")
    built.sort(key=lambda src: src.variant != wanted)
    return built


def _source(db: str, entry: dict) -> Source:
    return Source(db=db, variant=entry.get("id", ""), label=entry["label"],
                  size=entry.get("size", ""), url=entry.get("url", ""),
                  image=entry.get("image", ""), command=tuple(entry.get("command", ())),
                  archive=bool(entry.get("archive")),
                  install_as=entry["install_as"],
                  description=entry.get("description", ""),
                  note=entry.get("note", ""),
                  md5=(entry.get("md5") or "").lower() or None)


def source(db: str, variant: str | None = None) -> Source | None:
    """Where one database can be fetched from, or None.

    None for a database nothing is published for, and for a build that is not
    declared — both are normal answers and not failures: the page says what is
    missing either way, and only offers to fetch what it can. No variant asked
    for is the declared default, which is what the install button fetches.
    """
    built = variants(db)
    if not built:
        return None
    if not variant:
        return built[0]
    return next((src for src in built if src.variant == variant), None)


def refusal(db: str, variant: str | None = None) -> str:
    """Why this database cannot be fetched right now, or "" if it can.

    The one rule for "can the button do anything about it", asked by
    ``start`` before it starts and by the page before it offers. Worded
    because it goes back to the user as it is; the facts behind it are all
    plain, and there is only one way to say each.
    """
    reference = REFERENCE_DATA.get(db)
    if reference is None:
        return f"timon knows of no database called {db!r}"
    if not variants(db):
        return f"there is nowhere declared to download the {reference.label} from"
    src = source(db, variant)
    if src is None:
        return f"there is no {reference.label} build called {variant!r}"
    going = current(db)
    if going is not None and going.running:
        return f"{going.label} is already downloading"
    # Asked of the database and not of this build: any build of it is the
    # database, and a second one would be gigabytes for a file timon would
    # not even look at (paths.py takes the first that is there).
    if reference.present():
        return f"{reference.label} is already installed"
    if not reference.installed_here():
        # A download goes to db_root(), and timon is looking elsewhere: it
        # would arrive and still be reported missing.
        return f"{reference.env} points at {reference.locate()}, which is not there"
    if src.destination().exists():
        return f"{src.label} is already there"
    if src.image:
        return _build_refusal(src)
    return ""


def _engine():
    """The container engine runs use, which is the one a build uses too.

    Asked through the package, as every caller asks it, so the suite's
    stand-in engine (conftest.installed_engines) is the one asked here too.
    """
    from .. import model
    return model.container()


def _build_refusal(src: Source) -> str:
    """Why a database built in a container cannot be built right now."""
    engine = _engine()
    if engine.profile not in BUILD_ENGINES:
        return (f"the {src.label} are built in a container, and timon runs "
                f"with {engine.profile!r}, which has none")
    if not engine.found:
        return f"{engine.binary} is not installed, and the {src.label} are built with it"
    if engine.daemon is False:
        return f"{engine.binary} is not running, and the {src.label} are built with it"
    return ""


class Download:
    """One database being fetched, and what can be said about it while it is.

    The thread owns the files; everything else only ever reads the counters,
    which is why they are plain attributes and not a lock-guarded structure —
    an integer that is one chunk out of date is a progress bar one chunk out
    of date.
    """

    def __init__(self, src: Source, engine: dict | None = None,
                 record: Path | None = None):
        self.source = src
        self.state  = DOWNLOADING
        self.done   = 0
        # 0 when the server sends no Content-Length, which is the difference
        # between a progress bar and a byte count; the page decides which.
        self.total  = 0
        self.error  = ""
        self.path   = ""
        # The engine a build runs in, as plain facts: decided by the timon
        # that launched it, since the worker is a process with no page and
        # nothing to ask (see _spec).
        if engine is None and src.image:
            found = _engine()
            engine = {"profile": found.profile, "path": found.path}
        self.engine = engine or {}
        # Where this download says what it is doing, for every timon to read.
        # None for one run inside the asking process (the suite's).
        self.record = record
        # When the worker started, as ps says it: what tells this process
        # from a later one handed the same pid (live.alive). Set by _work.
        self.proc_start = ""
        self._published = 0.0
        self._cancel = threading.Event()
        self._thread: threading.Thread | None = None

    # ── what it is doing ────────────────────────────────────────────────────

    @property
    def running(self) -> bool:
        return self.state in LIVE_STATES

    def snapshot(self) -> dict:
        """The facts, with nothing worded — presenters.database_view words them."""
        return {
            "db":          self.source.db,
            # Which build is arriving, so the card can say so while it does:
            # the row names the database, and two of them are the same size
            # of nothing until this says which was picked.
            "variant":     self.source.variant,
            "label":       self.source.label,
            "url":         self.source.url,
            "state":       self.state,
            "running":     self.running,
            "done":        self.done,
            "total":       self.total,
            "path":        self.path,
            "error":       self.error,
        }

    def cancel(self) -> None:
        """Ask it to stop. Read between chunks, so it takes effect at once."""
        self._cancel.set()

    def _cancelled(self) -> bool:
        """Asked to stop, here or by another timon through the flag file.

        A file and not a signal: a flag can be left before the worker has
        even started listening, and is read the next time it looks.
        """
        if self._cancel.is_set():
            return True
        if self.record is not None and _flag(self.source.db).exists():
            self._cancel.set()
        return self._cancel.is_set()

    def _publish(self, force: bool = False) -> None:
        """Rewrite the record, at most every PUBLISH_EVERY unless it matters."""
        if self.record is None:
            return
        now = time.monotonic()
        if not force and now - self._published < PUBLISH_EVERY:
            return
        self._published = now
        _write(self.record, {**self.snapshot(), "pid": os.getpid(),
                             "proc_start": self.proc_start})

    def wait(self, timeout: float | None = None) -> None:
        """Block until it is over — for the tests, and for nothing else."""
        if self._thread is not None:
            self._thread.join(timeout)

    # ── doing it ────────────────────────────────────────────────────────────

    def start(self) -> None:
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def _run(self) -> None:
        try:
            self._work()
        finally:
            # The last word is always written, whatever ended it: a record
            # left saying "downloading" is read as a worker that died.
            self._publish(force=True)

    def _work(self) -> None:
        dest    = self.source.destination()
        part    = dest.with_name(dest.name + ".part")
        staging = dest.with_name("." + dest.name + ".unpack")
        try:
            dest.parent.mkdir(parents=True, exist_ok=True)
            if self.source.image:
                self._build(dest, staging)
            else:
                self._fetch(part)
            if self._cancelled():
                self._clean(part, staging)
                self.state = CANCELLED
                return
            if not self.source.image:
                self._install(part, dest, staging)
        except Exception as exc:                       # noqa: BLE001
            # Anything at all: a name that does not resolve, a 404, a full
            # disk, a tarball that is not one. None of them is timon's fault
            # to hide, and all of them read the same way to the user — it did
            # not arrive, and here is what the machine said.
            self._clean(part, staging)
            self.error = f"{type(exc).__name__}: {exc}"
            self.state = FAILED
        else:
            self.path  = str(dest)
            self.state = DONE

    def _fetch(self, part: Path) -> None:
        """Stream the URL into ``part``, a chunk at a time.

        Never into the destination itself: a file under db_root() is a
        database timon will offer to a run, and a half-downloaded one would
        be offered exactly the same way.
        """
        # Hashed on the way through rather than read again afterwards: a
        # second pass over 11 GB is minutes nobody should wait. Not used as
        # a security primitive, which is what lets a FIPS-mode Python allow it.
        digest = hashlib.md5(usedforsecurity=False) if self.source.md5 else None
        with urllib.request.urlopen(self.source.url, timeout=TIMEOUT) as response:
            self.total = int(response.headers.get("Content-Length") or 0)
            with open(part, "wb") as out:
                while not self._cancelled():
                    chunk = response.read(CHUNK)
                    if not chunk:
                        break
                    out.write(chunk)
                    if digest is not None:
                        digest.update(chunk)
                    self.done += len(chunk)
                    self._publish()
        if self._cancelled():
            return
        # A connection that closes early ends the loop exactly as the end of
        # the file does; only the count can tell the two apart.
        if self.total and self.done != self.total:
            raise Damaged(f"the connection closed after {self.done} of "
                          f"{self.total} bytes")
        if digest is not None and digest.hexdigest() != self.source.md5:
            raise Damaged(f"its MD5 is {digest.hexdigest()}, and the publisher's "
                          f"is {self.source.md5} — it was not installed")

    def _build_command(self, staging: Path, name: str) -> list[str]:
        """The engine's command line that builds the database into ``staging``.

        Only the staging folder is bound in. HOME is pointed inside the
        container, since a tool that writes a cache there would otherwise
        fail on an image that does not run as root. Under docker the build
        runs as the user, so what lands under db_root() is theirs to delete.
        """
        out = f"{BUILD_MOUNT}/out"
        script = "export HOME=/tmp MPLCONFIGDIR=/tmp/.mplconfig; mkdir -p {out}; {cmd}".format(
            out=shlex.quote(out),
            cmd=" ".join(shlex.quote(part.replace("{out}", out))
                         for part in self.source.command))
        engine = self.engine
        if engine["profile"] == "docker":
            return [engine["path"], "run", "--rm", "--name", name,
                    "--user", f"{os.getuid()}:{os.getgid()}",
                    "-v", f"{staging}:{BUILD_MOUNT}",
                    self.source.image, "sh", "-c", script]
        return [engine["path"], "exec", "--cleanenv", "-B", f"{staging}:{BUILD_MOUNT}",
                f"docker://{self.source.image}", "sh", "-c", script]

    def _build(self, dest: Path, staging: Path) -> None:
        """Run the database's own installer in its image, then move what it
        built into place in one rename, as a downloaded archive is.

        The byte count is the staging folder measured as it fills, which is
        the most the page can be told: the tool says nothing it could parse.
        What the engine and the tool printed goes to a log beside it, and its
        last line is the error if the build fails.
        """
        if staging.exists():
            shutil.rmtree(staging)
        staging.mkdir(parents=True)
        log = staging / ".build.log"
        name = f"{BUILD_PREFIX}{self.source.db}-{os.getpid()}"
        with open(log, "wb") as handle:
            proc = subprocess.Popen(self._build_command(staging, name), stdin=subprocess.DEVNULL,
                                    stdout=handle, stderr=subprocess.STDOUT)
            while proc.poll() is None:
                if self._cancelled():
                    self._stop_build(proc, name)
                    return
                self.done = _size_of(staging / "out")
                self._publish()
                time.sleep(BUILD_POLL)
        if proc.returncode != 0:
            said = [line for line in log.read_text(errors="replace").splitlines() if line.strip()]
            raise DownloadError(f"the build exited with {proc.returncode}"
                                + (f": {said[-1].strip()}" if said else ""))
        built = staging / "out"
        if not built.is_dir() or not any(built.iterdir()):
            raise DownloadError("the build finished without writing anything")
        self.done = _size_of(built)
        built.replace(dest)
        shutil.rmtree(staging, ignore_errors=True)

    def _stop_build(self, proc: subprocess.Popen, name: str) -> None:
        """Take the container down with the client: killing docker's client
        alone leaves the container running."""
        if self.engine["profile"] == "docker":
            subprocess.run([self.engine["path"], "rm", "-f", name], capture_output=True,
                           timeout=60, check=False)
        proc.terminate()
        try:
            proc.wait(timeout=30)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()

    def _install(self, part: Path, dest: Path, staging: Path) -> None:
        """Put what arrived where timon looks, in one move.

        The rename is the last thing that happens, so the destination appears
        complete or not at all — which is what lets ``present()`` stay the
        simple existence check it is everywhere else in timon.
        """
        if not self.source.archive:
            part.replace(dest)
            return

        self.state = UNPACKING
        self._publish(force=True)
        if staging.exists():
            shutil.rmtree(staging)
        staging.mkdir(parents=True)
        with tarfile.open(part) as tar:
            # A tarball from the network may name ../.. or an absolute path,
            # and extractall would follow it. The data filter refuses that;
            # it is the default from python 3.14 and available from 3.12, so
            # on an older interpreter this asks for it by name.
            if hasattr(tarfile, "data_filter"):
                tar.extractall(staging, filter="data")
            else:
                # A 3.10 older than 3.10.12 has no filter to ask for, so the
                # same rule is applied by hand rather than skipped.
                root = staging.resolve()
                for member in tar.getmembers():
                    # A link is how a member reaches outside without naming
                    # ../ itself, and no database here is published with one.
                    if not (member.isfile() or member.isdir()):
                        raise tarfile.TarError(
                            f"{member.name!r} is a link or a device, which a "
                            "database has no reason to hold")
                    target = (root / member.name).resolve()
                    if target != root and root not in target.parents:
                        raise tarfile.TarError(
                            f"{member.name!r} unpacks outside the archive")
                tar.extractall(staging)                # noqa: S202
        part.unlink()

        # Most packages are one directory with everything inside it (GTDB-Tk's
        # is a release folder), and a few are loose files (a Kraken2 index is).
        # Unwrapping the first kind is what makes the installed path the one a
        # pipeline is given rather than its parent.
        entries = list(staging.iterdir())
        if len(entries) == 1 and entries[0].is_dir():
            entries[0].replace(dest)
            shutil.rmtree(staging, ignore_errors=True)
        else:
            staging.replace(dest)

    def _clean(self, *paths: Path) -> None:
        """Leave nothing behind that a later attempt would have to reason about."""
        for path in paths:
            try:
                if path.is_dir():
                    shutil.rmtree(path, ignore_errors=True)
                elif path.exists():
                    path.unlink()
            except OSError:
                pass


def _size_of(folder: Path) -> int:
    """Bytes under a folder that is being written to as it is walked."""
    total = 0
    for root, _dirs, files in os.walk(folder):
        for name in files:
            try:
                total += os.lstat(os.path.join(root, name)).st_size
            except OSError:
                pass
    return total


# ── records: what any timon can see of a download ───────────────────────────
#
# One file per database, rewritten whole by the worker as it goes, so reading
# one never sees half of it. The last download of a database stays until the
# next replaces it: that is how a page notices one ended (dbSettled), and one
# file per database is all it ever holds.

def records() -> Path:
    return state_root() / "downloads"


def _record(db: str) -> Path:
    return records() / f"{db}.json"


def _flag(db: str) -> Path:
    """Left by whoever presses stop; read by the worker between chunks."""
    return records() / f"{db}.cancel"


def _log(db: str) -> Path:
    """What the worker printed — a traceback, if it died of one."""
    return records() / f"{db}.log"


def _write(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    tmp.write_text(json.dumps(data))
    tmp.replace(path)


class Tracked:
    """A download as a record says it is: in this process or any other.

    What everything outside the worker holds. The same facts as a
    ``Download`` and the same ``snapshot``, so the presenter cannot tell
    whose it is — which is the point.
    """

    def __init__(self, data: dict):
        self.data = data
        self.db = data.get("db", "")
        self.state = data.get("state", FAILED)
        self.done = data.get("done", 0)
        self.total = data.get("total", 0)
        self.error = data.get("error", "")
        self.path = data.get("path", "")
        self.label = data.get("label", "")
        self.variant = data.get("variant", "")

    @property
    def running(self) -> bool:
        return self.state in LIVE_STATES

    def snapshot(self) -> dict:
        return {key: self.data.get(key) for key in
                ("db", "variant", "label", "url", "done", "total", "path", "error")} \
            | {"state": self.state, "running": self.running}

    def cancel(self) -> bool:
        """Leave the flag. Only while bytes arrive: unpacking is one call
        into tarfile with no way in, and the short half of a long job."""
        if self.state != DOWNLOADING:
            return False
        flag = _flag(self.db)
        flag.parent.mkdir(parents=True, exist_ok=True)
        flag.touch()
        return True

    def wait(self, timeout: float | None = None, poll: float = 0.05) -> Tracked:
        """Until it is over — for the tests, and for nothing else."""
        deadline = None if timeout is None else time.monotonic() + timeout
        now = self
        while now.running and (deadline is None or time.monotonic() < deadline):
            time.sleep(poll)
            now = current(self.db) or now
            self.__init__(now.data)
        return self


def _worker_gone(data: dict) -> bool:
    """Whether the process the record names is no longer the one that wrote it."""
    if not data.get("pid"):
        return False
    entry = live.Live(exp_id="", pid=data["pid"], out_dir="",
                      proc_start=data.get("proc_start", ""))
    return not live.alive(entry)


def current(db: str) -> Tracked | None:
    """The last download of this database on this machine, going or over.

    A record still saying it is arriving whose worker is gone was not
    finished by anyone, so it is closed off here, once, the first time
    anything looks: stopped if someone asked it to stop, failed otherwise,
    with the last thing the worker printed.
    """
    try:
        data = json.loads(_record(db).read_text())
    except (OSError, ValueError):
        return None
    if data.get("state") in LIVE_STATES and _worker_gone(data):
        if _flag(db).exists():
            data.update(state=CANCELLED)
        else:
            said = ""
            try:
                lines = [ln for ln in _log(db).read_text(errors="replace").splitlines()
                         if ln.strip()]
                said = lines[-1].strip() if lines else ""
            except OSError:
                pass
            data.update(state=FAILED,
                        error="the download stopped before it finished"
                              + (f": {said}" if said else ""))
        _write(_record(db), data)
    return Tracked(data)


# ── starting one ─────────────────────────────────────────────────────────────

_LOCK = threading.Lock()

# Imported by name rather than run with -m: the package imports this module
# first, and runpy would warn about the second copy into the worker's log.
WORKER = ("import sys; from timon.app.model.downloads import _main; "
          "sys.exit(_main(sys.argv[1:]))")


def _spec(src: Source, engine: dict) -> str:
    """Everything the worker needs, decided here: which build, from where,
    and in which engine. The worker reads no configuration of its own, so it
    does exactly what the timon that launched it checked it could do."""
    return json.dumps({"source": dataclasses.asdict(src), "engine": engine,
                       "poll": BUILD_POLL})


def start(db: str, variant: str | None = None) -> Tracked:
    """Begin fetching one database in a process of its own, or say why not.

    One at a time per database, and never over something already installed:
    the second is the important one, because the thing being replaced may be
    a hundred gigabytes the user downloaded last month. ``variant`` is which
    build, for a database published in more than one; without it, the
    declared default.
    """
    with _LOCK:
        reason = refusal(db, variant)
        if reason:
            raise DownloadError(reason)
        src = source(db, variant)
        download = Download(src)
        records().mkdir(parents=True, exist_ok=True)
        _flag(db).unlink(missing_ok=True)
        _record(db).unlink(missing_ok=True)
        with open(_log(db), "wb") as log:
            # A session of its own, as nextflow gets: neither Ctrl-C in the
            # terminal nor the server exiting reaches it.
            proc = subprocess.Popen(
                [sys.executable, "-c", WORKER, _spec(src, download.engine)],
                stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT,
                start_new_session=True)
        first = {**download.snapshot(), "pid": proc.pid,
                 "proc_start": live.process_start(proc.pid)}
        # Created only if the worker has not written its own already: a
        # small file can be fetched before this line is reached, and its
        # "done" must not be overwritten with a "downloading" nobody ends.
        try:
            fd = os.open(_record(db), os.O_WRONLY | os.O_CREAT | os.O_EXCL)
        except FileExistsError:
            pass
        else:
            with os.fdopen(fd, "w") as out:
                out.write(json.dumps(first))
    return current(db) or Tracked(first)


def install(dbs: list[str] | None = None,
            choices: dict[str, str] | None = None) -> list[Tracked]:
    """Fetch every one of ``dbs`` that is missing and can be fetched.

    The bundle (``config.DATABASE_BUNDLE``) when none are named. Ones
    already there, or already arriving, are passed over rather than refused.
    Refused only when there was nothing at all it could start, with the
    reason for each.

    ``choices`` is which build to take for a database published in more than
    one, by database. A database missing from it takes the declared default.
    """
    wanted = DATABASE_BUNDLE if dbs is None else dbs
    choices = choices or {}
    started, reasons = [], []
    for db in wanted:
        reference = REFERENCE_DATA.get(db)
        going = current(db)
        if (reference is not None and reference.present()) or (going and going.running):
            continue
        try:
            started.append(start(db, choices.get(db)))
        except DownloadError as exc:
            reasons.append(str(exc))
    if not started and reasons:
        raise DownloadError("; ".join(reasons))
    return started


def bundle_missing() -> list[str]:
    """The databases of the bundle that are not on this machine.

    Machine-wide rather than per run: the bundle is installed once, for every
    run after, whichever pipeline is picked.
    """
    return [db for db in DATABASE_BUNDLE if not REFERENCE_DATA[db].present()]


def _all() -> list[Tracked]:
    if not records().is_dir():
        return []
    found = (current(path.stem) for path in sorted(records().glob("*.json")))
    return [one for one in found if one is not None]


def cancel(db: str | None = None) -> bool:
    """Stop the download of one database, or of every one. False if nothing was.

    Whoever started it: the flag is read by the worker, not by a timon.
    """
    stopped = False
    for download in _all():
        if db is not None and download.db != db:
            continue
        stopped = download.cancel() or stopped
    return stopped


def busy() -> bool:
    """Whether anything is being fetched — what tells the page to keep asking."""
    return any(download.running for download in _all())


# ── the worker ───────────────────────────────────────────────────────────────

def _main(argv: list[str]) -> int:
    """What ``start`` launches: one download, its record kept as it goes."""
    global BUILD_POLL
    spec = json.loads(argv[0])
    src = Source(**{**spec["source"], "command": tuple(spec["source"]["command"])})
    BUILD_POLL = spec.get("poll", BUILD_POLL)
    download = Download(src, engine=spec.get("engine") or {}, record=_record(src.db))
    download.proc_start = live.process_start(os.getpid())
    download._publish(force=True)
    download._run()
    return 0 if download.state == DONE else 1

