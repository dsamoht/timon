"""A fresh start: everything timon set going in this workspace, stopped.

For when something has gone wrong and the quickest way out is to begin
again — a run that will not stop, a console that lost its place, a page
that disagrees with the machine. It stops what belongs to this workspace
and to this timon, and nothing else:

- every run and quick test writing into the output folder, whoever started
  it — the same machine-wide question the run button asks (``live.running``);
- the containers still working in its work folder, which a nextflow killed
  outright leaves behind holding the machine;
- this timon's own folder-check and database-build containers, and its
  downloads;
- what this process remembers about the engines, so they are asked again;
- the configuration, back to an empty form.

The timon process itself keeps serving, so the page that asked can simply
reload. Runs in *other* workspaces are not touched: a fresh start here is no
reason to end hours of someone else's compute.
"""

from __future__ import annotations

import os
import shutil
import signal
import subprocess
from dataclasses import dataclass, field
from typing import Callable, Optional

from . import downloads, live, nextflow

# Shorter than the stop button's: nextflow is still asked first, so a
# healthy one takes its tasks down, but a fresh start is usually for one
# that is not healthy, and the containers are swept up afterwards anyway.
FRESH_SIGNALS = ((signal.SIGINT, 10.0), (signal.SIGTERM, 5.0), (signal.SIGKILL, 5.0))

DOCKER_TIMEOUT = 30


@dataclass
class Report:
    runs: list[str] = field(default_factory=list)        # exp ids stopped
    stuck: list[str] = field(default_factory=list)       # exp ids still alive
    containers: int = 0
    downloads: bool = False


def _under(path: str, root: str) -> bool:
    path = os.path.realpath(path)
    return path == root or path.startswith(root + os.sep)


def _docker(*args: str) -> str | None:
    exe = shutil.which("docker")
    if not exe:
        return None
    try:
        proc = subprocess.run([exe, *args], capture_output=True, text=True,
                              timeout=DOCKER_TIMEOUT)
    except (OSError, subprocess.SubprocessError):
        return None
    return proc.stdout if proc.returncode == 0 else None


def leftover_containers(work_dir: str) -> list[str]:
    """Containers still bound to this workspace's work folder, or timon's own.

    Chosen by what they mount rather than by name: a task's container is the
    one with its work folder in it, whatever nextflow called it, and a
    container of the user's that mounts something else is never one of them.
    """
    listed = _docker("ps", "-aq", "--no-trunc")
    if not listed:
        return []
    ids = listed.split()
    described = _docker("inspect", "--format",
                        "{{.Id}} {{.Name}}{{range .Mounts}}\t{{.Source}}{{end}}", *ids)
    if not described:
        return []
    root = os.path.realpath(work_dir)
    found = []
    for line in described.splitlines():
        head, *sources = line.split("\t")
        cid, _, name = head.partition(" ")
        if name.lstrip("/").startswith(("timon-mount-check-", downloads.BUILD_PREFIX)) or any(
                _under(source, root) for source in sources if source):
            found.append(cid)
    return found


def fresh_start(experiment,
                say: Callable[[str, Optional[object]], None] = lambda *_: None) -> Report:
    """Stop everything of this workspace's, then put the configuration back.

    Blocking — up to twenty seconds a run that will not stop — so it is run
    off the request. ``say`` is told each step as it begins — a key and what
    it is about (``"run"`` and the run, ``"containers"`` and how many,
    ``"downloads"``) — which the view words for the console.
    """
    report = Report()
    mine = nextflow.RUN.entry
    for entry in live.running(experiment.output_folder):
        say("run", entry)
        if mine is not None and mine.out_dir == entry.out_dir:
            nextflow.RUN.cancel(FRESH_SIGNALS)
        else:
            nextflow.stop(entry, FRESH_SIGNALS)
        (report.stuck if live.alive(entry) else report.runs).append(entry.exp_id)

    containers = leftover_containers(nextflow.work_dir(
        {"output_folder": experiment.output_folder}))
    if containers:
        say("containers", len(containers))
        _docker("rm", "-f", *containers)
        report.containers = len(containers)

    if downloads.busy():
        say("downloads", None)
        report.downloads = downloads.cancel()

    # Asked again from nothing: a daemon restarted, a permission given.
    nextflow._daemon_answers.clear()
    nextflow._mount_answers.clear()
    nextflow._container_version.cache_clear()

    experiment.reset()
    return report
