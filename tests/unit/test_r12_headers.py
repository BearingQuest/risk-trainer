"""R12 — the app sends every security header itself, and no page is cached by default.

CloudFront's Free plan allows only AWS-managed response-headers policies, and the managed
SecurityHeadersPolicy keeps origin values (it overrides only X-Content-Type-Options), so the
origin's X-XSS-Protection: 0 reaches visitors instead of the policy's "1; mode=block".
"""

import anyio
import pytest
from fastapi import APIRouter
from fastapi.testclient import TestClient
from starlette.types import Message, Receive, Scope, Send

from risk_trainer.web.assets import CACHE_CURRENT, CACHE_OTHER_VERSION
from risk_trainer.web.middleware import SECURITY_HEADERS, SecurityHeadersMiddleware
from tests.web_helpers import RT001_ID, STATIC_VERSION, client, static_path, submit

ORIGIN_SECRET = "o" * 64

# Written out here as well as read from SECURITY_HEADERS, so a typo in both places still fails.
EXPECTED_NEW_HEADERS = {
    "x-xss-protection": "0",
    "permissions-policy": "camera=(), microphone=(), geolocation=(), payment=(), usb=()",
    "cross-origin-opener-policy": "same-origin",
    "cross-origin-resource-policy": "same-origin",
}


def _client_with_boom() -> TestClient:
    test_client = client()
    router = APIRouter()

    @router.get("/boom")
    async def boom() -> None:
        raise RuntimeError("internal detail")

    test_client.app.include_router(router)  # type: ignore[attr-defined]
    return test_client


def header_sets() -> list[tuple[str, dict[str, str]]]:
    test_client = client()
    responses = [
        ("home", test_client.get("/")),
        ("exercise", test_client.get(f"/s/{RT001_ID}")),
        ("static", test_client.get(static_path("app.css"))),
        ("not found", test_client.get("/missing")),
        ("result", submit(test_client)),
        ("forbidden POST", test_client.post(f"/s/{RT001_ID}", data={})),
        ("server error", _client_with_boom().get("/boom")),
        ("origin rejected", client(origin_verify_secret=ORIGIN_SECRET).get("/")),
    ]
    return [(name, dict(response.headers)) for name, response in responses]


@pytest.mark.parametrize(
    ("name", "headers"), header_sets(), ids=lambda v: v if isinstance(v, str) else ""
)
def test_r12_security_headers_on_every_response(name: str, headers: dict[str, str]) -> None:
    for header, value in SECURITY_HEADERS.items():
        assert headers[header] == value, header
    for header, value in EXPECTED_NEW_HEADERS.items():
        assert headers[header] == value, header
    assert headers["strict-transport-security"] == "max-age=31536000"
    assert headers["x-content-type-options"] == "nosniff"
    assert headers["referrer-policy"] == "strict-origin-when-cross-origin"
    csp = headers["content-security-policy"]
    assert "frame-ancestors 'none'" in csp
    assert "script-src 'self'" in csp
    assert "unsafe-inline" not in csp
    assert "unsafe-eval" not in csp
    assert "http:" not in csp and "https:" not in csp, "no third-party script origins"


def test_r12_security_headers_table_has_the_new_headers() -> None:
    for header, value in EXPECTED_NEW_HEADERS.items():
        assert SECURITY_HEADERS[header] == value


def test_r12_origin_rejection_still_gets_security_headers() -> None:
    headers = client(origin_verify_secret=ORIGIN_SECRET).get("/").headers
    assert headers["strict-transport-security"] == "max-age=31536000"
    assert "frame-ancestors 'none'" in headers["content-security-policy"]


def test_r12_get_pages_and_error_pages_are_no_store() -> None:
    test_client = _client_with_boom()
    paths = ["/", "/stats", "/responses", "/about", "/privacy", f"/s/{RT001_ID}", "/missing"]
    for path in paths:
        assert test_client.get(path).headers["cache-control"] == "no-store", path
    assert test_client.get("/boom").headers["cache-control"] == "no-store", "500 page"
    assert test_client.get(static_path("missing.css")).headers["cache-control"] == "no-store"
    assert test_client.get("/static/nothex/app.css").headers["cache-control"] == "no-store"


def test_r12_post_responses_are_no_store() -> None:
    test_client = client()
    assert submit(test_client).headers["cache-control"] == "no-store"
    assert test_client.post(f"/s/{RT001_ID}", data={}).headers["cache-control"] == "no-store"


def test_r12_current_static_version_keeps_its_immutable_header() -> None:
    test_client = client()
    response = test_client.get(static_path("app.css"))
    assert response.status_code == 200
    assert response.headers["cache-control"] == CACHE_CURRENT
    assert "no-store" not in response.headers["cache-control"]


def test_r12_other_static_version_stays_no_store() -> None:
    other = "0" * 12
    assert other != STATIC_VERSION
    response = client().get(f"/static/{other}/app.css")
    assert response.status_code == 200
    assert response.headers["cache-control"] == CACHE_OTHER_VERSION


def _run_middleware(method: str, response_headers: list[tuple[bytes, bytes]]) -> dict[str, str]:
    sent: list[Message] = []

    async def app(scope: Scope, receive: Receive, send: Send) -> None:
        await send({"type": "http.response.start", "status": 200, "headers": response_headers})
        await send({"type": "http.response.body", "body": b""})

    async def receive() -> Message:
        return {"type": "http.request", "body": b""}

    async def send(message: Message) -> None:
        sent.append(message)

    async def run() -> None:
        scope: Scope = {"type": "http", "method": method, "headers": []}
        await SecurityHeadersMiddleware(app)(scope, receive, send)

    anyio.run(run)
    return {name.decode(): value.decode() for name, value in sent[0]["headers"]}


def test_r12_middleware_keeps_a_cache_control_the_response_set() -> None:
    headers = _run_middleware("GET", [(b"cache-control", b"public, max-age=60")])
    assert headers["cache-control"] == "public, max-age=60"


def test_r12_middleware_adds_no_store_when_none_is_set() -> None:
    assert _run_middleware("GET", [])["cache-control"] == "no-store"


def test_r12_middleware_forces_no_store_on_post() -> None:
    headers = _run_middleware("POST", [(b"cache-control", b"public, max-age=60")])
    assert headers["cache-control"] == "no-store"
