from mydigitaltwin.llm_factory import LLMFactory
from langchain.agents import create_agent
from langchain_core.messages import RemoveMessage, SystemMessage
from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver
import aiosqlite
from config.settings import get_settings
from typing import AsyncGenerator
import json
import uuid


class AgentTwin:
    def __init__(self, conn: aiosqlite.Connection, max_messages=10, keep_recent=4):
        self.settings = get_settings()
        self.llm_factory = LLMFactory()
        self.llm = self.llm_factory.create_llm(self.settings.LLM_TYPE)
        self.max_messages = max_messages
        self.keep_recent = keep_recent

        self.conn = conn
        self.memory = AsyncSqliteSaver(self.conn)

        self.agent = create_agent(
            model=self.llm,
            system_prompt="You are a helpful assistant that can answer questions about the MyDigitalTwin project.",
            tools=[],
            checkpointer=self.memory,
        )

    def create_session(self, user_id: str) -> str:
        """Creates a new session for a given user_id and returns the thread_id."""
        session_id = uuid.uuid4().hex[:8]
        return f"user_{user_id}_session_{session_id}"

    async def list_user_sessions(self, user_id: str) -> list[str]:
        """Lists all session thread_ids for a given user_id."""
        async with self.conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name='checkpoints'"
        ) as cursor:
            if not await cursor.fetchone():
                return []

        async with self.conn.execute(
            "SELECT DISTINCT thread_id FROM checkpoints WHERE thread_id LIKE ?",
            (f"user_{user_id}_%",),
        ) as cursor:
            rows = await cursor.fetchall()
            return [row[0] for row in rows]

    async def stream_ask(
        self, question: str, thread_id: str
    ) -> AsyncGenerator[str, None]:
        """
        Streams the response from the agent for a given question and thread_id.
        """
        config = {"configurable": {"thread_id": thread_id}}
        await self._summarize_if_needed(config)

        message = {"messages": [{"role": "user", "content": question}]}

        async for event in self.agent.astream_events(
            message, config=config, version="v2"
        ):
            kind = event["event"]

            if kind == "on_chat_model_stream":
                chunk = event["data"]["chunk"]
                if chunk.content:
                    payload = json.dumps(
                        {"type": "token", "content": chunk.content}, ensure_ascii=False
                    )
                    yield f"data: {payload}\n\n"

            elif kind == "on_tool_start":
                payload = json.dumps(
                    {"type": "tool_start", "tool": event["name"]}, ensure_ascii=False
                )
                yield f"data: {payload}\n\n"

        yield f"data: {json.dumps({'type': 'done'})}\n\n"

    async def get_chat_history(self, thread_id: str) -> list[dict]:
        config = {"configurable": {"thread_id": thread_id}}
        state = await self.agent.aget_state(config)

        if not state or not state.values or "messages" not in state.values:
            return []

        history = []
        for msg in state.values["messages"]:
            if msg.type in ("human", "ai") and msg.content:
                history.append(
                    {
                        "role": "User" if msg.type == "human" else "Agent Twin",
                        "content": msg.content,
                    }
                )
        return history

    async def delete_session(self, thread_id: str) -> bool:
        async with self.conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name IN ('checkpoints', 'writes')"
        ) as cursor:
            existing_tables = {row[0] for row in await cursor.fetchall()}

        deleted_count = 0
        if "checkpoints" in existing_tables:
            cursor = await self.conn.execute(
                "DELETE FROM checkpoints WHERE thread_id = ?", (thread_id,)
            )
            deleted_count += cursor.rowcount
        if "writes" in existing_tables:
            await self.conn.execute(
                "DELETE FROM writes WHERE thread_id = ?", (thread_id,)
            )

        await self.conn.commit()
        return deleted_count > 0

    async def _summarize_if_needed(self, config: dict):
        state = await self.agent.aget_state(config)
        if not state or not state.values or "messages" not in state.values:
            return

        messages = state.values["messages"]
        if len(messages) <= self.max_messages:
            return

        to_summarize = messages[: -self.keep_recent]

        conversation_text = "\n".join(
            f"{m.type}: {m.content}" for m in to_summarize if m.content
        )
        summary_prompt = (
            "Summarize the following conversation concisely, preserving key facts, "
            "user preferences, and technical context:\n\n" + conversation_text
        )
        summary_response = await self.llm.ainvoke(summary_prompt)

        delete_ops = [RemoveMessage(id=m.id) for m in to_summarize if m.id]
        summary_msg = SystemMessage(
            content=f"Previous conversation summary: {summary_response.content}"
        )

        await self.agent.aupdate_state(config, {"messages": delete_ops + [summary_msg]})


if __name__ == "__main__":
    # agent_twin = AgentTwin()
    # question = "Hi how are you?"
    # flag = True

    # while flag:
    #     answer = agent_twin.ask(question, thread_id="124")
    #     print("Agent Twin:", answer)
    #     question = input("You: ")
    #     if question.lower() in ["exit", "quit"]:
    #         flag = False

    # agent_twin = AgentTwin()
    # history, state = agent_twin.get_chat_history(thread_id="124")
    # print("Chat History:")
    # print(history)
    # print("Agent State:")
    # print(state)

    agent_twin = AgentTwin()
    # Delete a session by thread_id
    thread_id_to_delete = "124"
    deleted = agent_twin.delete_session(thread_id_to_delete)
    if deleted:
        print(f"Session with thread_id '{thread_id_to_delete}' deleted successfully.")
    else:
        print(f"No session found with thread_id '{thread_id_to_delete}'.")
