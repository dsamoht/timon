"""The gate: only the page timon opened is answered (app/gate.py).

The suite's application is built ungated, so each test here turns the gate
on for itself by giving the one application a token, and the setting goes
back when the test ends.
"""

import pytest

from timon.app import gate, model, socketio as sio
from timon.app.model.experiment import Experiment

TOKEN = "s3cret-token"


@pytest.fixture
def gated(app, monkeypatch, workspace):
    monkeypatch.setitem(app.config, "TIMON_TOKEN", TOKEN)
    monkeypatch.setitem(app.config, "TIMON_HOST", "127.0.0.1")
    monkeypatch.setitem(app.config, "TIMON_PORT", 5123)
    monkeypatch.setattr(model, "EXPERIMENT", Experiment())
    return app


def cookie(app) -> str:
    return gate.cookie_name(app)


def test_a_request_without_the_token_is_refused(gated):
    with gated.test_client() as client:
        assert client.get("/").status_code == 403
        assert client.get("/browse").status_code == 403


def test_a_form_posted_from_elsewhere_changes_nothing(gated):
    """What a cross-site form looks like: no cookie, since it is SameSite."""
    model.ACCESS.lock()
    try:
        with gated.test_client() as client:
            response = client.post("/browse_allow_outside")
        assert response.status_code == 403
        assert model.ACCESS.granted() is False
    finally:
        model.ACCESS.allow_outside()


def test_the_link_timon_opens_sets_the_cookie_and_drops_the_token(gated):
    with gated.test_client() as client:
        response = client.get(f"/?token={TOKEN}")
        assert response.status_code == 302
        assert response.headers["Location"] == "/"
        set_cookie = response.headers["Set-Cookie"]
        assert "HttpOnly" in set_cookie and "SameSite=Strict" in set_cookie
        assert client.get("/").status_code == 200


def test_a_wrong_token_is_refused(gated):
    with gated.test_client() as client:
        assert client.get("/?token=guess").status_code == 403
        client.set_cookie(cookie(gated), "guess")
        assert client.get("/").status_code == 403
        client.set_cookie(cookie(gated), "é")        # not ASCII: still a refusal
        assert client.get("/").status_code == 403


def test_a_rebound_hostname_is_refused_even_with_the_cookie(gated):
    """DNS rebinding: the browser sends the attacker's name as the Host."""
    with gated.test_client() as client:
        client.set_cookie(cookie(gated), TOKEN, domain="evil.example")
        assert client.get("/", headers={"Host": "evil.example:5123"}).status_code == 403


@pytest.mark.parametrize("host", ["localhost:5123", "127.0.0.1:5123", "[::1]:5123",
                                  "localhost:8888"])
def test_loopback_is_answered_under_any_of_its_names_and_ports(gated, host):
    """Any port, because an SSH tunnel puts the page on one of its own."""
    with gated.test_client() as client:
        client.set_cookie(cookie(gated), TOKEN, domain=host.rsplit(":", 1)[0].strip("[]"))
        assert client.get("/", headers={"Host": host}).status_code == 200


def test_bound_to_the_network_the_token_is_the_guard(gated, monkeypatch):
    monkeypatch.setitem(gated.config, "TIMON_HOST", "0.0.0.0")
    with gated.test_client() as client:
        client.set_cookie(cookie(gated), TOKEN, domain="10.0.0.5")
        assert client.get("/", headers={"Host": "10.0.0.5:5123"}).status_code == 200
    with gated.test_client() as client:
        assert client.get("/", headers={"Host": "10.0.0.5:5123"}).status_code == 403


# ── results, which a sandboxed report fetches without the cookie ─────────────

def test_a_result_is_read_under_its_key_without_the_cookie(gated):
    """A 404 is the route answering: the gate let it through."""
    with gated.test_client() as client:
        assert client.get(gate.raw_prefix(gated) + "exp1/none.html").status_code == 404


def test_the_results_key_is_not_the_token(gated):
    assert gate.raw_key(gated) != TOKEN
    with gated.test_client() as client:
        assert client.get(f"/?token={gate.raw_key(gated)}").status_code == 403
        client.set_cookie(cookie(gated), gate.raw_key(gated))
        assert client.get("/browse").status_code == 403


def test_the_results_key_opens_nothing_but_results(gated):
    with gated.test_client() as client:
        assert client.post(gate.raw_prefix(gated) + "x").status_code == 403
        assert client.get("/results/raw/guess/exp1/none.html").status_code == 403


def test_the_results_key_still_meets_the_host_check(gated):
    with gated.test_client() as client:
        response = client.get(gate.raw_prefix(gated) + "exp1/none.html",
                              headers={"Host": "evil.example:5123"})
        assert response.status_code == 403


# ── the socket ───────────────────────────────────────────────────────────────

def test_a_socket_without_the_cookie_is_not_connected(gated):
    page = sio.test_client(gated)
    assert not page.is_connected()


def test_a_socket_with_the_cookie_is_connected(gated):
    page = sio.test_client(gated, headers={"Cookie": f"{cookie(gated)}={TOKEN}"})
    assert page.is_connected()
    page.disconnect()


@pytest.mark.parametrize("host,expected", [
    ("127.0.0.1", True), ("127.0.0.2", True), ("localhost", True), ("::1", True),
    ("[::1]", True), ("0.0.0.0", False), ("192.168.1.4", False), ("evil.example", False),
])
def test_what_counts_as_loopback(host, expected):
    assert gate.is_loopback(host) is expected
