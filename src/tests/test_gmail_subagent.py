import json
import threading
import tkinter as tk
from unittest.mock import AsyncMock

import aiosqlite
from langchain.agents import create_agent
from langchain.tools import tool
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, AIMessageChunk
from langchain_core.outputs import ChatGeneration, ChatGenerationChunk, ChatResult
import pytest

from mydigitaltwin import twin_tools
from mydigitaltwin.agent_twin import AgentTwin
from mydigitaltwin.desktop import ApiClient, DesktopApp, _start_api_server
from services.memory_service import MemoryService


class _SeqChat(BaseChatModel):
    responses: list[AIMessage]
    idx: int = 0

    @property
    def _llm_type(self) -> str:
        return "seq"

    def bind_tools(self, tools, *, tool_choice=None, **kwargs):
        return self

    def _generate(self, messages, stop=None, run_manager=None, **kwargs):
        msg = self.responses[self.idx]
        self.idx += 1
        return ChatResult(generations=[ChatGeneration(message=msg)])

    async def _astream(self, messages, stop=None, run_manager=None, **kwargs):
        msg = self.responses[self.idx]
        self.idx += 1
        tool_call_chunks = [
            {"name": tc["name"], "args": json.dumps(tc["args"]), "id": tc["id"], "index": i}
            for i, tc in enumerate(msg.tool_calls)
        ]
        chunk = AIMessageChunk(
            content=msg.content,
            tool_calls=msg.tool_calls,
            tool_call_chunks=tool_call_chunks,
        )
        yield ChatGenerationChunk(message=chunk)


@pytest.mark.asyncio
async def test_email_assistant_tool_delegates_async_and_handles_errors(monkeypatch):
    @tool
    def fake_gmail_search(query: str) -> str:
        """Search Gmail."""
        return "Subject: Sprint Planning | From: lead@example.com"

    fake_sub_llm = _SeqChat(
        responses=[
            AIMessage(
                content="",
                tool_calls=[
                    {"name": "fake_gmail_search", "args": {"query": "is:unread"}, "id": "t1"}
                ],
            ),
            AIMessage(content="Latest unread email is 'Sprint Planning' from lead@example.com."),
        ]
    )
    fake_email_agent = create_agent(
        model=fake_sub_llm,
        tools=[fake_gmail_search],
        system_prompt="Email assistant",
    )

    monkeypatch.setattr(twin_tools, "get_email_agent", lambda: fake_email_agent)
    result = await twin_tools.email_assistant_tool.ainvoke(
        {"task": "Find my latest unread email"}
    )
    assert "Sprint Planning" in result

    def broken_agent():
        raise RuntimeError("Local LLM server offline")

    monkeypatch.setattr(twin_tools, "get_email_agent", broken_agent)
    err_result = await twin_tools.email_assistant_tool.ainvoke({"task": "Check email"})
    assert "Unable to complete the Gmail task right now" in err_result
    assert "Local LLM server offline" in err_result


@pytest.mark.asyncio
async def test_agent_twin_streams_gmail_tool_events_without_subagent_leak(
    tmp_path, monkeypatch
):
    @tool
    def fake_gmail_search(query: str) -> str:
        """Search Gmail."""
        return "Invoice #99"

    inner_llm = _SeqChat(
        responses=[
            AIMessage(
                content="",
                tool_calls=[
                    {"name": "fake_gmail_search", "args": {"query": "invoice"}, "id": "c1"}
                ],
            ),
            AIMessage(content="INTERNAL_SUBAGENT_TEXT: Invoice #99."),
        ]
    )
    inner_agent = create_agent(
        model=inner_llm, tools=[fake_gmail_search], system_prompt="Email agent"
    )
    monkeypatch.setattr(twin_tools, "get_email_agent", lambda: inner_agent)

    outer_llm = _SeqChat(
        responses=[
            AIMessage(
                content="",
                tool_calls=[
                    {
                        "name": "email_assistant_tool",
                        "args": {"task": "Find invoice"},
                        "id": "c2",
                    }
                ],
            ),
            AIMessage(content="You received Invoice #99."),
        ]
    )

    class _FakeFactory:
        def create_llm(self, _name):
            return outer_llm

    monkeypatch.setattr("mydigitaltwin.agent_twin.LLMFactory", _FakeFactory)

    conn = await aiosqlite.connect(str(tmp_path / "agent_gmail.db"))
    try:
        twin = AgentTwin(conn=conn)
        events = [
            ev
            async for ev in twin.stream_ask(
                question="Check my invoice email", thread_id="t-gmail-1"
            )
        ]
    finally:
        await conn.close()

    event_types = [e["type"] for e in events]
    assert "tool_start" in event_types
    assert "tool_end" in event_types
    assert any(
        e["type"] == "tool_start" and e["tool"] == "email_assistant_tool" for e in events
    )
    combined_tokens = "".join(e["content"] for e in events if e["type"] == "token")
    assert combined_tokens == "You received Invoice #99."
    assert "INTERNAL_SUBAGENT_TEXT" not in combined_tokens


def test_desktop_gmail_capabilities_and_tool_status(tmp_path, monkeypatch, tk_root):
    db_file = str(tmp_path / "desktop_gmail.db")
    monkeypatch.setenv("DATABASE_PATH", db_file)

    async def fake_stream_ask(self, question: str, thread_id: str, memories: str = ""):
        yield {"type": "tool_start", "tool": "email_assistant_tool"}
        yield {"type": "tool_end", "tool": "email_assistant_tool"}
        yield {"type": "token", "content": "You have **1 unread email**."}

    monkeypatch.setattr(AgentTwin, "stream_ask", fake_stream_ask)
    monkeypatch.setattr(AgentTwin, "generate_title", AsyncMock(return_value="Inbox Check"))
    monkeypatch.setattr(MemoryService, "extract_and_reconcile", AsyncMock(return_value=None))
    monkeypatch.setattr("routes.system.is_gmail_configured", lambda: True)

    server, thread, base_url = _start_api_server()
    try:
        client = ApiClient(base_url)
        caps = client.get_capabilities()
        assert caps["gmail_configured"] is True
        assert "email_assistant_tool" in caps["tools"]

        root = tk.Toplevel(tk_root)
        root.withdraw()
        app = DesktopApp(root, base_url)
        try:
            for _ in range(20):
                root.update()
                if "Gmail connected" in app.gmail_status_label.cget("text"):
                    break
                threading.Event().wait(0.03)

            assert "Gmail connected" in app.gmail_status_label.cget("text")

            app._send("Check my latest unread emails")
            for _ in range(40):
                root.update()
                if not app.busy:
                    break
                threading.Event().wait(0.05)

            assert app.busy is False
            rendered = app.conversation.get("1.0", "end-1c")
            assert "You have 1 unread email." in rendered
        finally:
            app.close()
    finally:
        server.should_exit = True
        thread.join(timeout=5)

