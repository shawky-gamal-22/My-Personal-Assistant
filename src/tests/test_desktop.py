import asyncio
import json
import os
import threading
import tkinter as tk
from unittest.mock import AsyncMock

from mydigitaltwin.agent_twin import AgentTwin
from mydigitaltwin.desktop import (
    ApiClient,
    DesktopApp,
    _start_api_server,
    parse_sse_line,
    truncate_text,
)


def test_desktop_helpers():
    assert truncate_text("hello   world\nfoo", 10) == "hello wor…"
    assert parse_sse_line(b'data: {"type": "token", "content": "hi"}\n') == {
        "type": "token",
        "content": "hi",
    }
    assert parse_sse_line(b": keepalive\n") is None


def test_desktop_app_with_updated_backend_and_auto_title(tmp_path, monkeypatch):
    db_file = str(tmp_path / "desktop_test.db")
    monkeypatch.setenv("DATABASE_PATH", db_file)

    async def fake_stream_ask(self, question: str, thread_id: str):
        yield {"type": "tool_start", "tool": "lookup"}
        yield {"type": "token", "content": "Hello **world**!\n\n- point 1"}

    monkeypatch.setattr(AgentTwin, "stream_ask", fake_stream_ask)
    monkeypatch.setattr(
        AgentTwin,
        "generate_title",
        AsyncMock(return_value="Smart Generated Title"),
    )

    server, thread, base_url = _start_api_server()
    try:
        client = ApiClient(base_url)
        assert client.list_conversations("desktop") == []

        root = tk.Tk()
        root.withdraw()
        app = DesktopApp(root, base_url)
        for _ in range(10):
            root.update()
            threading.Event().wait(0.02)

        assert app.conversation_id is None
        assert app.showing_welcome is True

        # Send a message through the DesktopApp UI flow
        app._send("Tell me about MyDigitalTwin architecture")
        for _ in range(40):
            root.update()
            if not app.busy and app.conversations and app.conversations[0]["title"] == "Smart Generated Title":
                break
            threading.Event().wait(0.05)

        assert app.busy is False
        assert app.conversation_id is not None
        conv_id = app.conversation_id

        # Wait briefly if background title poll hasn't fired yet, then trigger poll directly
        if app.conversation_title != "Smart Generated Title":
            app._poll_generated_title()
            for _ in range(20):
                root.update()
                if app.conversation_title == "Smart Generated Title":
                    break
                threading.Event().wait(0.03)

        assert app.conversation_title == "Smart Generated Title"
        assert app.header_title.cget("text") == "Smart Generated Title"

        rendered = app.conversation.get("1.0", "end-1c")
        assert "Hello world!" in rendered
        assert "point 1" in rendered

        # Delete via API and verify DesktopApp updates cleanly
        del_resp = client.delete_conversation(conv_id)
        assert del_resp["status"] == "deleted"
        app._on_conversation_deleted(conv_id)
        root.update()
        assert app.conversation_id is None
        assert app.showing_welcome is True

        app.close()
    finally:
        server.should_exit = True
        thread.join(timeout=5)

