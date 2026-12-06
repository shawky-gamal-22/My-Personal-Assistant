from mydigitaltwin.llm_factory import LLMFactory
from mydigitaltwin.twin_tools import email_assistant_tool
from langchain.agents import create_agent, AgentState
from langchain.agents.middleware import ModelRequest, dynamic_prompt
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, RemoveMessage
from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver
import aiosqlite
from config.settings import get_settings
from typing import AsyncGenerator
import json
import uuid


class TwinAgentState(AgentState):
    summary: str = ""
    memories: str = ""


BASE_SYSTEM_PROMPT = (
    "You are MyDigitalTwin, a helpful personal AI assistant that can answer "
    "questions and assist with tasks accurately and concisely.\n\n"
    "You have access to `email_assistant_tool` to delegate Gmail tasks (searching, "
    "reading, summarizing, drafting, and sending emails). Always pass complete, "
    "self-contained context in `task`, and never instruct sending an email unless "
    "the user has explicitly confirmed the recipient, subject, and body."
)


@dynamic_prompt
def build_dynamic_system_prompt(request: ModelRequest) -> str:

    sections = [BASE_SYSTEM_PROMPT]

    memories = request.state.get("memories", "").strip()
    if memories:
        sections.append(f"### Long-Term User Memories:\n{memories}")

    summary = request.state.get("summary", "").strip()
    if summary:
        sections.append(f"### Current Conversation Summary:\n{summary}")

    return "\n\n".join(sections)


class AgentTwin:
    def __init__(
        self, conn: aiosqlite.Connection, max_tokens=3000, keep_recent_tokens=1000
    ):
        self.settings = get_settings()
        self.llm_factory = LLMFactory()
        self.llm = self.llm_factory.create_llm(self.settings.LLM_TYPE)
        self.max_tokens = max_tokens
        self.keep_recent_tokens = keep_recent_tokens

        self.conn = conn
        self.memory = AsyncSqliteSaver(self.conn)

        self.agent = create_agent(
            model=self.llm,
            state_schema=TwinAgentState,
            tools=[email_assistant_tool],
            middleware=[build_dynamic_system_prompt],
            checkpointer=self.memory,
        )

    def _estimate_tokens(self, messages: list[BaseMessage]) -> int:
        total_chars = 0

        for msg in messages:
            content = msg.content if isinstance(msg.content, str) else str(msg.content)
            total_chars += len(content)

        return int(total_chars / 3.5)

    def _split_messages_by_budget(
        self, messages: list[BaseMessage]
    ) -> tuple[list[BaseMessage], list[BaseMessage]]:

        recent_tokens = 0
        split_index = len(messages)

        for i in range(len(messages) - 1, -1, -1):
            msg_tokens = self._estimate_tokens([messages[i]])
            if (
                recent_tokens + msg_tokens > self.keep_recent_tokens
                and split_index < len(messages)
            ):
                break
            recent_tokens += msg_tokens
            split_index = i

        while split_index > 0 and not isinstance(messages[split_index], HumanMessage):
            split_index -= 1

        return messages[:split_index], messages[split_index:]

    async def stream_ask(
        self,
        question: str,
        thread_id: str,
        memories: str = "",
    ) -> AsyncGenerator[dict, None]:
        """
        Yields structured events (token, tool_start) without SSE formatting.
        """
        config = {"configurable": {"thread_id": thread_id}}
        await self._summarize_if_needed(config)

        inputs = {
            "messages": [{"role": "user", "content": question}],
            "memories": memories,
        }

        async for event in self.agent.astream_events(
            inputs, config=config, version="v2"
        ):
            kind = event["event"]

            if kind == "on_chat_model_stream":
                meta = event.get("metadata", {})
                tags = event.get("tags") or []
                checkpoint_ns = meta.get("langgraph_checkpoint_ns", "")
                if (
                    "subagent" in tags
                    or meta.get("is_subagent")
                    or "|" in checkpoint_ns
                    or checkpoint_ns.startswith("tools:")
                ):
                    continue
                chunk = event["data"]["chunk"]
                if isinstance(chunk.content, str) and chunk.content:
                    yield {"type": "token", "content": chunk.content}

            elif kind == "on_tool_start":
                yield {"type": "tool_start", "tool": event["name"]}

            elif kind == "on_tool_end":
                yield {"type": "tool_end", "tool": event["name"]}

    async def delete_checkpoints(self, thread_id: str) -> bool:
        return await self.delete_session(thread_id)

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

        messages: list[BaseMessage] = state.values["messages"]
        if self._estimate_tokens(messages) <= self.max_tokens:
            return

        to_summarize, _ = self._split_messages_by_budget(messages)
        if not to_summarize:
            return

        existing_summary = state.values.get("summary", "").strip()

        dialogue_lines = []
        for m in to_summarize:
            if isinstance(m, HumanMessage) and m.content:
                dialogue_lines.append(f"User: {m.content}")
            elif isinstance(m, AIMessage) and m.content:
                dialogue_lines.append(f"Assistant: {m.content}")

        if not dialogue_lines:
            return

        conversation_text = "\n".join(dialogue_lines)

        if existing_summary:
            summary_prompt = (
                "You are maintaining a rolling summary of a conversation.\n"
                f"Existing summary:\n{existing_summary}\n\n"
                f"New conversation lines to integrate:\n{conversation_text}\n\n"
                "Update the summary concisely in the same language(s) used, preserving key facts, "
                "decisions, user preferences, and technical context:"
            )
        else:
            summary_prompt = (
                "Summarize the following conversation concisely in the same language(s) used, "
                "preserving key facts, decisions, user preferences, and technical context:\n\n"
                f"{conversation_text}"
            )

        summary_response = await self.llm.ainvoke(summary_prompt)
        new_summary = summary_response.content.strip()

        # حذف جميع الرسائل القديمة (بما فيها أي ToolMessages قديمة) وتحديث حقل summary
        delete_ops = [RemoveMessage(id=m.id) for m in to_summarize if m.id]
        await self.agent.aupdate_state(
            config,
            {
                "messages": delete_ops,
                "summary": new_summary,
            },
        )

    async def generate_title(self, first_question: str, first_answer: str) -> str:
        prompt = (
            "Generate a very concise title (3 to 5 words max) for this conversation "
            "in the same language used by the user. Do not use quotes, punctuation, or prefixes.\n\n"
            f"User: {first_question[:300]}\n"
            f"Assistant: {first_answer[:300]}"
        )
        response = await self.llm.ainvoke(prompt)
        title = response.content.strip().strip('"').strip("'")
        return title[:60] if title else first_question.strip()[:60]


# if __name__ == "__main__":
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

# agent_twin = AgentTwin()
# # Delete a session by thread_id
# thread_id_to_delete = "124"
# deleted = agent_twin.delete_session(thread_id_to_delete)
# if deleted:
#     print(f"Session with thread_id '{thread_id_to_delete}' deleted successfully.")
# else:
#     print(f"No session found with thread_id '{thread_id_to_delete}'.")
