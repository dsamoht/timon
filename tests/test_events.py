"""The console, over a real Socket.IO client.

What is tested here is the one thing the socket adds over the model: a page
is never streaming a run, it is told what is running and then sent that run's
log. Which makes closing the browser mid-run — and opening it again, and
opening a second one beside it — something the page can be put through rather
than argued about.

Nothing installs nextflow. A short python program stands in for it, which is
all a pid and a log need to be real.
"""

import sys
import time
from pathlib import Path

import pytest

from timon.app import model, socketio as sio
from timon.app.model import nextflow
from timon.app.model.experiment import Experiment

# Long enough to still be going while the page is closed and reopened, short
# enough that a test which loses control of it is not a nuisance.
STAND_IN = ("import sys, time\n"
            "print('N E X T F L O W', flush=True)\n"
            "for i in range(60):\n"
            "    print('[%02d/abc] process > DEMO' % i, flush=True)\n"
            "    time.sleep(0.2)\n")


@pytest.fixture
def console(app, workspace, configured, monkeypatch):
    """A configured run over a stand-in nextflow, and a page watching it.

    Filled in through the same Experiment methods the form posts to, which is
    the shortest honest way to a run that is ready to start.
    """
    experiment = Experiment()
    monkeypatch.setattr(model, "EXPERIMENT", experiment)
    monkeypatch.setattr(model, "RUN", nextflow.WorkflowRun())

    script = workspace / "stand_in.py"
    script.write_text(STAND_IN)
    monkeypatch.setattr(nextflow, "build_command",
                        lambda _: [sys.executable, str(script)])
    monkeypatch.setattr(nextflow, "build_test_command",
                        lambda _: [sys.executable, str(script)])

    configured(experiment)
    assert experiment.is_ready()

    clients = []

    def open_page():
        client = sio.test_client(app)
        clients.append(client)
        client.get_received()      # the state sent on connect
        return client

    yield open_page, experiment

    model.RUN.cancel()
    model.RUN.outcome()
    for client in clients:
        BACKLOG.pop(id(client), None)
        if client.is_connected():
            client.disconnect()


# What a page was sent and a helper read past without wanting. On a slow
# runner the first lines of a run arrive in the same batch as the state that
# announced it, and dropping them there is the test losing output the server
# did send.
BACKLOG: dict[int, list] = {}


def received(client) -> list:
    """Everything this page has been sent and nothing has consumed yet."""
    return BACKLOG.pop(id(client), []) + client.get_received()


def wait_for(client, event: str, timeout: float = 20.0) -> dict:
    """The next message of this kind, or a failure that says what came instead.

    Whatever else is read on the way is kept for the next reader.
    """
    seen, kept = [], []
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        messages = received(client)
        for i, message in enumerate(messages):
            seen.append(message["name"])
            if message["name"] == event:
                BACKLOG[id(client)] = kept + messages[i + 1:]
                return message["args"][0]
            kept.append(message)
        time.sleep(0.1)
    BACKLOG[id(client)] = kept
    raise AssertionError(f"no {event!r} within {timeout}s; saw {seen}")


def collect(client, seconds: float = 2.0) -> tuple[str, list]:
    """Everything one page is sent for a moment: its output, and its states."""
    text, states = "", []
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        for message in received(client):
            if message["name"] == "workflow_output":
                text += message["args"][0]["data"]
            elif message["name"] == "run_state":
                states.append(message["args"][0])
        time.sleep(0.1)
    return text, states


def start(page) -> dict:
    page.emit("run_workflow")
    return wait_for(page, "run_state")


# ── what a page is told ──────────────────────────────────────────────────────

def test_a_page_that_connects_to_nothing_is_told_so(console):
    open_page, experiment = console
    page = open_page()
    page.emit("attach", {})
    state = wait_for(page, "run_state")
    assert state["running"] is False
    assert state["can_start"] is True


def test_a_started_run_locks_the_page_and_reaches_the_console(console):
    open_page, experiment = console
    page = open_page()
    assert start(page)["running"] is True
    text, _ = collect(page)
    assert "N E X T F L O W" in text


def test_every_page_open_is_told_a_run_has_started(console):
    """Two tabs on one workspace are two views of one run."""
    open_page, experiment = console
    page, other = open_page(), open_page()
    start(page)
    state = wait_for(other, "run_state")
    assert state["running"] is True
    assert state["can_start"] is False


def test_a_reopened_run_that_failed_shows_its_own_error(console, workspace):
    """With nothing going, a page is sent the end of the last run of this
    identifier — for a run reopened to be run again, the error it ended on,
    rather than anything the page might say about it."""
    open_page, experiment = console
    # Where a run's log always is: a record cannot point the console anywhere else.
    out_dir = workspace / experiment.output_folder / experiment.exp_id
    out_dir.mkdir(parents=True, exist_ok=True)
    log = Path(model.live.log_path(out_dir))
    log.write_text("N E X T F L O W\nERROR ~ Process `KRAKEN2` terminated with an error\n")
    record = model.history.started(experiment.run_spec(), ["nextflow"], log=str(log))
    model.history.finished(record, model.history.FAILED, 1)
    experiment.restore(model.history.load(experiment.output_folder, experiment.exp_id))

    page = open_page()
    page.emit("attach", {})
    replay = wait_for(page, "replay")
    assert replay["id"] == experiment.exp_id
    assert replay["status"]["label"] == "failed"
    assert "ERROR ~ Process `KRAKEN2`" in replay["data"]


# ── closing the browser ──────────────────────────────────────────────────────

def test_closing_the_browser_leaves_the_run_going(console):
    open_page, experiment = console
    page = open_page()
    start(page)
    collect(page, 1.0)
    page.disconnect()
    time.sleep(1.0)
    assert [entry.exp_id for entry in experiment.in_flight()] == [experiment.exp_id]


def test_a_page_opened_again_mid_run_is_given_the_run_and_its_output(console):
    """The whole of what recovering a run is: the page asks what is going,
    and is sent the log from a little way back rather than from whatever
    happens to be written next."""
    open_page, experiment = console
    page = open_page()
    start(page)
    collect(page, 1.0)
    page.disconnect()

    reopened = open_page()
    reopened.emit("attach", {})
    state = wait_for(reopened, "run_state")
    assert state["running"] is True
    assert state["run"]["id"] == experiment.exp_id
    assert state["run"]["mine"] is True
    assert state["can_start"] is False
    text, _ = collect(reopened)
    assert "N E X T F L O W" in text


def test_a_page_is_not_sent_the_same_run_twice(console):
    """It asks to be attached whenever it learns something is running, and it
    learns that from more than one direction."""
    open_page, experiment = console
    page = open_page()
    start(page)
    page.emit("attach", {"exp_id": experiment.exp_id})
    page.emit("attach", {"exp_id": experiment.exp_id})
    text, _ = collect(page, 2.0)
    assert text.count("N E X T F L O W") == 1


# ── starting one twice ───────────────────────────────────────────────────────

def test_a_second_run_is_refused_while_one_is_going(console):
    open_page, experiment = console
    page = open_page()
    start(page)
    page.emit("run_workflow")
    text, _ = collect(page, 2.0)
    assert "already running" in text


# ── stopping one ─────────────────────────────────────────────────────────────

def test_stopping_a_run_ends_it_and_says_how_it_ended(console):
    open_page, experiment = console
    page = open_page()
    start(page)
    collect(page, 1.0)
    page.emit("cancel_workflow", {"exp_id": experiment.exp_id})

    deadline = time.monotonic() + 60
    while time.monotonic() < deadline:
        _, states = collect(page, 1.0)
        if states and states[-1]["running"] is False:
            break
    assert states[-1]["running"] is False
    assert states[-1]["can_start"] is True
    assert experiment.in_flight() == []
    assert model.history.load(experiment.output_folder, experiment.exp_id).status \
        == model.history.CANCELLED


# ── running one again ────────────────────────────────────────────────────────

def test_running_again_shows_this_attempt_and_not_the_one_before(console, workspace,
                                                                 monkeypatch):
    """Every attempt on a folder appends to the same log, so a console that
    replayed "a little way back" opened a restart on the failure it was
    meant to fix — which reads exactly like the restart failing again."""
    open_page, experiment = console
    failing = workspace / "failing.py"
    failing.write_text("print('ERROR ~ the first attempt', flush=True)\n"
                       "raise SystemExit(1)\n")
    monkeypatch.setattr(nextflow, "build_command",
                        lambda _: [sys.executable, str(failing)])
    page = open_page()
    start(page)
    deadline = time.monotonic() + 30
    while time.monotonic() < deadline:
        _, states = collect(page, 1.0)
        if states and states[-1]["running"] is False:
            break
    assert model.history.load(experiment.output_folder, experiment.exp_id).status \
        == model.history.FAILED

    fixed = workspace / "fixed.py"
    fixed.write_text("print('the second attempt', flush=True)\n")
    monkeypatch.setattr(nextflow, "build_command",
                        lambda _: [sys.executable, str(fixed)])
    start(page)
    text, _ = collect(page, 6.0)
    assert "the second attempt" in text
    assert "the first attempt" not in text

    # And reopened afterwards, the run's last words are this attempt's.
    experiment.restore(model.history.load(experiment.output_folder, experiment.exp_id))
    other = open_page()
    other.emit("attach", {})
    replay = wait_for(other, "replay")
    assert "the second attempt" in replay["data"]
    assert "the first attempt" not in replay["data"]


def test_running_again_straight_away_is_still_watched_to_the_end(console, workspace,
                                                                 monkeypatch):
    """Pressed while the watcher of the attempt before is still winding down.

    Both attempts write the same folder, so a page counted as already watching
    it was left with that old watcher — which ends with the old process, and
    took the new run's console with it the first time the run went quiet.
    """
    open_page, experiment = console
    failing = workspace / "failing.py"
    failing.write_text("raise SystemExit(1)\n")
    monkeypatch.setattr(nextflow, "build_command",
                        lambda _: [sys.executable, str(failing)])
    page = open_page()
    start(page)
    deadline = time.monotonic() + 30
    while time.monotonic() < deadline:
        _, states = collect(page, 0.2)
        if states and states[-1]["running"] is False:
            break

    quiet = workspace / "quiet.py"
    quiet.write_text("import time\n"
                     "print('before the pause', flush=True)\n"
                     "time.sleep(4)\n"
                     "print('after the pause', flush=True)\n"
                     "time.sleep(2)\n")
    monkeypatch.setattr(nextflow, "build_command",
                        lambda _: [sys.executable, str(quiet)])
    start(page)
    text, _ = collect(page, 9.0)
    assert "after the pause" in text


def test_a_fresh_start_stops_the_run_and_reloads_every_page(console, monkeypatch):
    """Both pages are told, since both are showing a state that is gone."""
    monkeypatch.setattr(model.fresh, "_docker", lambda *args: None)
    open_page, experiment = console
    page, other = open_page(), open_page()
    page.emit("run_workflow")
    wait_for(page, "run_state")
    page.emit("fresh_start")
    assert wait_for(page, "fresh_done", timeout=40) == {"ok": True}
    assert wait_for(other, "fresh_done", timeout=5) == {"ok": True}
    assert experiment.in_flight() == []
    assert experiment.exp_id == ""
