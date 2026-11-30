"""Reads named by a web address (model/remote.py, validation._url_errors).

A server of the test's own on loopback stands in for the web: the suite
never reaches the network, and what a refusal looks like has to be
something the test decides.
"""

import socket
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from timon.app.config import PIPELINES
from timon.app.model import remote, validation
from timon.app import presenters

FILES = {"/reads.fastq.gz": b"\x1f\x8b" + b"x" * 30, "/empty.fastq.gz": b""}


class Handler(BaseHTTPRequestHandler):
    def _send(self, body: bool):
        path = self.path.split("?")[0]
        # A signed object-store URL: GET only, as many are.
        if path.startswith("/nohead/") and self.command == "HEAD":
            self.send_response(405); self.end_headers(); return
        data = FILES.get(path.replace("/nohead", ""))
        if data is None:
            self.send_response(404); self.end_headers(); return
        if self.headers.get("Range") and data:
            self.send_response(206)
            self.send_header("Content-Range", f"bytes 0-0/{len(data)}")
            self.send_header("Content-Length", "1")
            self.end_headers()
            if body: self.wfile.write(data[:1])
            return
        self.send_response(200)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        if body: self.wfile.write(data)

    def do_HEAD(self): self._send(False)
    def do_GET(self):  self._send(True)
    def log_message(self, *args): pass


@pytest.fixture(scope="module")
def web():
    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_address[1]}"
    server.shutdown()


@pytest.fixture
def dead_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


FASTQ = PIPELINES["isolate-wf"]["column_rules"]["long_reads"]


def errors(url, rule=FASTQ):
    return validation._cell_errors(url, rule)


def test_only_web_schemes_are_addresses():
    assert remote.is_url("https://example.org/a.fastq.gz")
    assert remote.is_url("FTP://host/a.fq")
    assert not remote.is_url("/data/a.fastq.gz")
    assert not remote.is_url("s3://bucket/a.fastq.gz")
    assert not remote.is_url("http://")


def test_a_file_that_answers_is_accepted(web):
    assert errors(f"{web}/reads.fastq.gz") == []


def test_a_server_refusing_head_is_asked_with_get(web):
    assert errors(f"{web}/nohead/reads.fastq.gz") == []


def test_a_missing_file_is_refused(web):
    [error] = errors(f"{web}/gone.fastq.gz")
    assert "HTTP 404" in error


def test_no_server_is_refused(dead_port):
    [error] = errors(f"http://127.0.0.1:{dead_port}/reads.fastq.gz")
    assert "cannot be reached" in error


def test_an_empty_file_is_refused_where_reads_are_wanted(web):
    assert errors(f"{web}/empty.fastq.gz") == [f"'{web}/empty.fastq.gz' is empty"]


def test_the_pipelines_own_pattern_still_applies(web):
    # Never asked: the name alone is turned away, as nf-schema would.
    [error] = errors(f"{web}/reads.bam")
    assert "is not accepted" in error


def test_the_name_is_read_without_the_query(web):
    rule = PIPELINES["roshab-cli"]["column_rules"]["reads"]
    assert errors(f"{web}/reads.fastq.gz?sig=abc", rule) == []


def test_a_folder_column_takes_no_address(web):
    [error] = errors(f"{web}/reads.fastq.gz", {"path": "dir"})
    assert "takes a folder" in error


def test_a_sheet_asks_each_address_once(web, monkeypatch):
    asked = []
    real = remote.probe
    monkeypatch.setattr(remote, "probe", lambda url, **kw: asked.append(url) or real(url))
    url = f"{web}/reads.fastq.gz"
    rows = [{"sample_id": f"s{i}", "long_reads": url} for i in range(3)]
    # Without its sheet rules: isolate-wf itself refuses one file for three
    # samples, and this is about the asking, not about that.
    pipe = {**PIPELINES["isolate-wf"], "sheet_rules": []}
    assert validation.validate_samples(rows, pipe) == []
    assert asked == [url]


def test_the_column_help_says_an_address_works():
    help = presenters.column_help(PIPELINES["isolate-wf"])
    assert "http(s) or ftp" in help["long_reads"]
    assert "http(s) or ftp" not in help["sample_id"]
