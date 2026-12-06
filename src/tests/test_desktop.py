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
from services.memory_service import MemoryService


def test_desktop_helpers():
    assert truncate_text("hello   world\nfoo", 10) == "hello wor…"
    assert parse_sse_line(b'data: {"type": "token", "content": "hi"}\n') == {
        "type": "token",
        "content": "hi",
    }
    assert parse_sse_line(b": keepalive\n") is None


def test_desktop_app_with_updated_backend_and_auto_title(tmp_path, monkeypatch, tk_root):
    db_file = str(tmp_path / "desktop_test.db")
    monkeypatch.setenv("DATABASE_PATH", db_file)

    async def fake_stream_ask(self, question: str, thread_id: str, memories: str = ""):
        yield {"type": "tool_start", "tool": "lookup"}
        yield {"type": "token", "content": "Hello **world**!\n\n- point 1"}

    monkeypatch.setattr(AgentTwin, "stream_ask", fake_stream_ask)
    monkeypatch.setattr(
        AgentTwin,
        "generate_title",
        AsyncMock(return_value="Smart Generated Title"),
    )
    monkeypatch.setattr(
        MemoryService,
        "extract_and_reconcile",
        AsyncMock(return_value=None),
    )

    server, thread, base_url = _start_api_server()
    try:
        client = ApiClient(base_url)
        assert client.list_conversations("desktop") == []
        assert client.list_memories("desktop") == []

        root = tk.Toplevel(tk_root)
        root.withdraw()
        app = DesktopApp(root, base_url)
        try:
            for _ in range(10):
                root.update()
                threading.Event().wait(0.02)

            assert app.conversation_id is None
            assert app.showing_welcome is True

            # Send a message through the DesktopApp UI flow
            app._send("Tell me about MyDigitalTwin architecture")
            for _ in range(40):
                root.update()
                if (
                    not app.busy
                    and app.conversations
                    and app.conversations[0]["title"] == "Smart Generated Title"
                ):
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
        finally:
            app.close()
    finally:
        server.should_exit = True
        thread.join(timeout=5)


def test_desktop_memory_panel_crud_and_cross_turn_injection(tmp_path, monkeypatch, tk_root):
    db_file = str(tmp_path / "desktop_mem_test.db")
    monkeypatch.setenv("DATABASE_PATH", db_file)

    seen_memories: list[str] = []

    async def fake_stream_ask(self, question: str, thread_id: str, memories: str = ""):
        seen_memories.append(memories)
        yield {"type": "token", "content": "Noted!"}

    async def fake_extract(
        self,
        user_id: str,
        user_message: str,
        assistant_message: str,
        conversation_id: str | None = None,
    ):
        if "I use Neovim" in user_message:
            await self.memory_repo.add(
                user_id=user_id,
                category="preference",
                content="User uses Neovim as their primary editor.",
                importance=4,
                source_conversation_id=conversation_id,
            )

    monkeypatch.setattr(AgentTwin, "stream_ask", fake_stream_ask)
    monkeypatch.setattr(AgentTwin, "generate_title", AsyncMock(return_value="Editor Chat"))
    monkeypatch.setattr(MemoryService, "extract_and_reconcile", fake_extract)

    server, thread, base_url = _start_api_server()
    try:
        client = ApiClient(base_url)

        root = tk.Toplevel(tk_root)
        root.withdraw()
        app = DesktopApp(root, base_url)
        try:
            for _ in range(10):
                root.update()
                threading.Event().wait(0.02)

            # 1. Toggle Memory Panel open and add/edit/delete via ApiClient & UI handlers
            assert app._memory_panel_visible is False
            app._toggle_memory_panel()
            assert app._memory_panel_visible is True

            created = client.create_memory("profile", "User lives in Cairo.", importance=5)
            mem_id = created["id"]
            assert created["category"] == "profile"

            client.update_memory(mem_id, "profile", "User is based in Cairo, Egypt.", 5)
            app._refresh_memories(notify_on_change=False)
            for _ in range(20):
                root.update()
                if app.memories:
                    break
                threading.Event().wait(0.02)

            assert len(app.memories) == 1
            assert app.memories[0]["content"] == "User is based in Cairo, Egypt."
            assert "Memories (1)" in app.memory_toggle_btn.cget("text")

            # 2. Send a chat message -> background extraction adds a 2nd memory
            app._send("I use Neovim for coding")
            for _ in range(40):
                root.update()
                if not app.busy and len(app.memories) == 2:
                    break
                threading.Event().wait(0.05)

            if len(app.memories) < 2:
                app._refresh_memories(notify_on_change=True)
                for _ in range(20):
                    root.update()
                    if len(app.memories) == 2:
                        break
                    threading.Event().wait(0.03)

            assert len(app.memories) == 2
            assert any("Neovim" in m["content"] for m in app.memories)

            # 3. Start a brand new conversation and verify both memories are injected into AgentTwin
            app._start_new_conversation()
            app._send("What editor do I use?")
            for _ in range(40):
                root.update()
                if not app.busy:
                    break
                threading.Event().wait(0.05)

            assert len(seen_memories) >= 2
            assert "Cairo, Egypt" in seen_memories[-1]
            assert "Neovim" in seen_memories[-1]

            # 4. Delete memory via API and verify DesktopApp updates count
            del_res = client.delete_memory(mem_id)
            assert del_res["status"] == "deleted"
            app._on_memory_deleted(mem_id)
            root.update()
            assert len(app.memories) == 1
        finally:
            app.close()
    finally:
        server.should_exit = True
        thread.join(timeout=5)
