"""A fresh start (model/fresh.py): what it stops, and what it leaves alone.

Runs are real processes standing in for nextflow, registered the way a
launch registers them; docker is never asked — what it would answer is the
test's to decide.
"""

import os
import subprocess
import sys
import time

import pytest

from timon.app import presenters
from timon.app.model import fresh, live, nextflow


@pytest.fixture
def started():
    procs = []

    def run(output_folder, exp_id):
        proc = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"],
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                start_new_session=True)
        procs.append(proc)
        out_dir = os.path.join(output_folder, exp_id)
        os.makedirs(out_dir, exist_ok=True)
        return proc, live.register(live.Live(
            exp_id=exp_id, pid=proc.pid, out_dir=out_dir, launch_dir=output_folder,
            output_folder=output_folder, log=live.log_path(out_dir),
            started_at=time.time(), proc_start=live.process_start(proc.pid)))

    yield run
    for proc in procs:
        proc.kill()
        proc.wait()


@pytest.fixture
def no_docker(monkeypatch):
    monkeypatch.setattr(fresh, "_docker", lambda *args: None)


def test_every_run_of_this_workspace_is_stopped_and_no_other(experiment, started,
                                                             tmp_path, no_docker):
    here, _ = started(experiment.output_folder, "exp1")
    there, _ = started(str(tmp_path / "elsewhere"), "theirs")

    report = fresh.fresh_start(experiment)

    assert report.runs == ["exp1"] and report.stuck == []
    assert here.wait(timeout=5) is not None
    assert there.poll() is None
    assert [e.exp_id for e in live.running(experiment.output_folder)] == []


def test_each_step_is_said_as_it_begins(experiment, started, no_docker):
    started(experiment.output_folder, "exp1")
    said = []
    fresh.fresh_start(experiment, lambda step, detail: said.append(step))
    assert said == ["run"]


def test_the_form_is_emptied_and_the_engines_asked_again(experiment, no_docker):
    experiment.exp_id = "exp1"
    nextflow._daemon_answers["/usr/bin/docker"] = (0.0, False)
    nextflow._mount_answers[("/usr/bin/docker", "/x")] = (0.0, nextflow.Mounts.DENIED)

    fresh.fresh_start(experiment)

    assert experiment.exp_id == ""
    assert nextflow._daemon_answers == {} and nextflow._mount_answers == {}


def test_only_containers_in_this_work_folder_or_timons_own_are_removed(monkeypatch, tmp_path):
    work = tmp_path / "out" / ".work"
    work.mkdir(parents=True)
    other = tmp_path / "mine"
    other.mkdir()
    answers = {
        "ps": "aaa\nbbb\nccc\nddd\n",
        "inspect": (f"aaa /nxf-1\t{work}/ab/cdef\n"
                    f"bbb /my-postgres\t{other}\n"
                    f"ccc /timon-mount-check-12\t/somewhere\n"
                    f"ddd /nothing-mounted\n"),
    }
    monkeypatch.setattr(fresh, "_docker", lambda *args: answers.get(args[0]))
    assert fresh.leftover_containers(str(work)) == ["aaa", "ccc"]


def test_no_docker_is_no_containers(monkeypatch, tmp_path):
    monkeypatch.setattr(fresh, "_docker", lambda *args: None)
    assert fresh.leftover_containers(str(tmp_path)) == []


def test_the_console_names_a_quick_test_as_one():
    test = live.Live(exp_id="", pid=1, out_dir="/o/x_test", launch_dir="/", output_folder="/o",
                     log="", started_at=0, proc_start="", kind=live.TEST)
    assert "quick test" in presenters.fresh_line("run", test)
    assert "2 leftover containers" in presenters.fresh_line("containers", 2)
    assert "could not stop exp9" in presenters.fresh_summary(fresh.Report(stuck=["exp9"]))
