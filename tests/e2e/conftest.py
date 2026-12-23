"""Runs the app on 127.0.0.1 in a background thread for Playwright (memory storage)."""

import socket
import threading
import time
from collections.abc import Iterator

import pytest
import uvicorn
from fastapi import FastAPI
from playwright.sync_api import ConsoleMessage, Page

from risk_trainer.storage.memory import MemoryAttemptStore
from risk_trainer.web.app import create_app
from tests.web_helpers import rt001, settings

# Console errors a test may see and still pass, named in full. Empty: the pages load only
# same-origin files, so the COOP and CORP headers (R12) must not produce any.
ALLOWED_CONSOLE_ERRORS: tuple[str, ...] = ()


def _free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port: int = sock.getsockname()[1]
        return port


@pytest.fixture
def page(page: Page) -> Iterator[Page]:
    """pytest-playwright's page, failing the test on any console error or uncaught page error."""
    problems: list[str] = []

    def on_console(message: ConsoleMessage) -> None:
        if message.type == "error" and message.text not in ALLOWED_CONSOLE_ERRORS:
            problems.append(f"console error: {message.text} ({message.location['url']})")

    page.on("console", on_console)
    page.on("pageerror", lambda error: problems.append(f"page error: {error}"))
    yield page
    assert not problems, "\n".join(problems)


@pytest.fixture(scope="session")
def base_url() -> Iterator[str]:
    app = create_app(
        settings(session_cookie_secure=False), MemoryAttemptStore(), [rt001()], preview=False
    )
    yield from _serve(app)


@pytest.fixture(scope="session")
def preview_base_url() -> Iterator[str]:
    """Like `rt preview`: rt-001 as a draft, so the R18 banner and draft pill show."""
    app = create_app(
        settings(session_cookie_secure=False),
        MemoryAttemptStore(),
        [rt001(status="draft")],
        preview=True,
    )
    yield from _serve(app)


def _serve(app: FastAPI) -> Iterator[str]:
    port = _free_port()
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_config=None))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    deadline = time.monotonic() + 10
    while not server.started:
        if time.monotonic() > deadline:
            raise RuntimeError("test server did not start")
        time.sleep(0.05)
    yield f"http://127.0.0.1:{port}"
    server.should_exit = True
    thread.join(timeout=5)
