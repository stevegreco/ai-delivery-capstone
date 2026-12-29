"""Shared by the tests of the MCP server's slices (W8-18)."""

from contextlib import contextmanager

import pytest
from mcp.client import advertise
from mcp.server.apps import APP_MIME_TYPE, EXTENSION_ID

from delivery_assurance.mcp_server import core

# Client(server.build(), extensions=APPS) is a client that can show views, like Claude Desktop.
# Without extensions it is one that can't, like a terminal.
APPS = [advertise(EXTENSION_ID, {"mimeTypes": [APP_MIME_TYPE]})]


def words(result) -> str:
    """What the model reads."""
    return "\n".join(c.text for c in result.content)


def drawn(result) -> dict:
    """What the view gets, and the model doesn't."""
    assert result.structured_content is None
    return result.meta[core.DRAWN]


@pytest.fixture
def rolled_back(monkeypatch):
    """The server's tools read and write on this connection, and nothing is kept. A tool's own
    transaction is a savepoint inside it, so a refusal still undoes only that tool's writes."""
    with core.web.engine().connect() as conn:
        outer = conn.begin()

        @contextmanager
        def reading():
            yield conn

        @contextmanager
        def writing():
            with conn.begin_nested():
                yield conn

        monkeypatch.setattr(core, "reading", reading)
        monkeypatch.setattr(core, "writing", writing)
        yield conn
        outer.rollback()
