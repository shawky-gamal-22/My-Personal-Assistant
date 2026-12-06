import asyncio
import json
from typing import AsyncGenerator
import aiosqlite
import pytest
from httpx import ASGITransport, AsyncClient
from database.connection import AppDatabase
from database.repositories import (
    ConversationRepository,
    MemoryRepository,
    MessageRepository,
)
from main import app
from schemas.memory import MemoryExtractionResult, MemoryOperation
from services.chat_service import ChatService
from services.memory_service import MemoryService


class FakeStructuredLLM:
    """محاكي لـ llm.with_structured_output لاختبار منطق ADD / UPDATE / EMPTY"""

    def __init__(self):
        self.last_prompt: str = ""

    async def ainvoke(self, messages) -> MemoryExtractionResult:
        human_content = messages[-1].content
        self.last_prompt = human_content

        # 1. رسالة عامة لا تحتوي على معلومات شخصية -> قائمة فارغة
        if "What is the capital of France?" in human_content:
            return MemoryExtractionResult(operations=[])

        # 2. معلومة شخصية جديدة -> ADD
        if "I prefer using uv on drive D" in human_content:
            return MemoryExtractionResult(
                operations=[
                    MemoryOperation(
                        action="ADD",
                        category="preference",
                        content="User prefers using uv on drive D.",
                        importance=4,
                    )
                ]
            )

        # 3. تحديث لمعلومة سابقة -> استخراج الـ id الموجود في الـ Prompt وعمل UPDATE
        if "Actually, I switched to Poetry now" in human_content:
            existing_id = None
            for line in human_content.splitlines():
                if line.startswith("- id="):
                    existing_id = line.split("|")[0].replace("- id=", "").strip()
                    break

            if existing_id:
                return MemoryExtractionResult(
                    operations=[
                        MemoryOperation(
                            action="UPDATE",
                            memory_id=existing_id,
                            category="preference",
                            content="User switched to Poetry for package management.",
                            importance=4,
                        )
                    ]
                )

        return MemoryExtractionResult(operations=[])


class FakeLLM:
    def __init__(self):
        self.structured = FakeStructuredLLM()

    def with_structured_output(self, schema):
        return self.structured


class FakeAgentTwinWithMemory:
    """يسجل الذكريات الممررة له في كل دورة للتحقق من حقنها عبر المحادثات"""

    def __init__(self, conn: aiosqlite.Connection):
        self.conn = conn
        self.received_memories_history: list[str] = []

    async def stream_ask(
        self, question: str, thread_id: str, memories: str = ""
    ) -> AsyncGenerator[dict, None]:
        self.received_memories_history.append(memories)
        yield {"type": "token", "content": "Got it."}

    async def generate_title(self, first_question: str, first_answer: str) -> str:
        return "Memory Test Chat"

    async def delete_checkpoints(self, thread_id: str):
        pass


@pytest.mark.asyncio
async def test_long_term_memory_cross_conversations(tmp_path):
    db_file = str(tmp_path / "test_memory.sqlite")

    app_db = AppDatabase()
    app_db.db_path = db_file
    await app_db.connect()

    lg_conn = await aiosqlite.connect(db_file)
    conv_repo = ConversationRepository(app_db.conn)
    msg_repo = MessageRepository(app_db.conn)
    mem_repo = MemoryRepository(app_db.conn)

    fake_llm = FakeLLM()
    fake_agent = FakeAgentTwinWithMemory(conn=lg_conn)
    memory_service = MemoryService(memory_repo=mem_repo, llm=fake_llm)

    app.state.memory_repo = mem_repo
    app.state.chat_service = ChatService(
        conv_repo=conv_repo,
        msg_repo=msg_repo,
        agent_twin=fake_agent,
        memory_service=memory_service,
    )

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        # 1. محادثة بسؤال عام -> يجب ألا يتم حفظ أي ذكرى
        async with client.stream(
            "POST",
            "/chat/stream",
            json={"user_id": "shawky", "question": "What is the capital of France?"},
        ) as resp:
            assert resp.status_code == 200
            await resp.aread()

        if app.state.chat_service._background_tasks:
            await asyncio.gather(*app.state.chat_service._background_tasks)

        mem_resp = await client.get("/memories/user/shawky")
        assert mem_resp.json()["memories"] == []

        # 2. محادثة أولى بمعلومة شخصية -> يجب استخراجها وحفظها
        conv1_id = None
        async with client.stream(
            "POST",
            "/chat/stream",
            json={"user_id": "shawky", "question": "I prefer using uv on drive D"},
        ) as resp:
            assert resp.status_code == 200
            async for line in resp.aiter_lines():
                if line.startswith("data: "):
                    event = json.loads(line.removeprefix("data: "))
                    if event["type"] == "metadata":
                        conv1_id = event["conversation_id"]

        if app.state.chat_service._background_tasks:
            await asyncio.gather(*app.state.chat_service._background_tasks)

        mem_resp = await client.get("/memories/user/shawky")
        memories = mem_resp.json()["memories"]
        assert len(memories) == 1
        assert memories[0]["content"] == "User prefers using uv on drive D."
        saved_mem_id = memories[0]["id"]

        # 3. حذف المحادثة الأولى -> الذكرى يجب أن تبقى محفوظة (ON DELETE SET NULL)
        del_conv_resp = await client.delete(f"/conversations/{conv1_id}")
        assert del_conv_resp.status_code == 200

        mem_after_conv_del = await client.get("/memories/user/shawky")
        assert len(mem_after_conv_del.json()["memories"]) == 1

        # 4. فتح محادثة جديدة تماماً وتحديث التفضيل -> يجب حقن الذكرى السابقة ثم تحديثها
        async with client.stream(
            "POST",
            "/chat/stream",
            json={
                "user_id": "shawky",
                "question": "Actually, I switched to Poetry now",
            },
        ) as resp:
            assert resp.status_code == 200
            await resp.aread()

        # التأكد من أن الـ Agent استلم الذكرى القديمة في المحادثة الجديدة
        assert (
            "User prefers using uv on drive D."
            in fake_agent.received_memories_history[-1]
        )

        if app.state.chat_service._background_tasks:
            await asyncio.gather(*app.state.chat_service._background_tasks)

        # التأكد من تحديث نفس السجل (UPDATE) وعدم إنشاء سجل مكرر
        updated_memories = (await client.get("/memories/user/shawky")).json()[
            "memories"
        ]
        assert len(updated_memories) == 1
        assert updated_memories[0]["id"] == saved_mem_id
        assert (
            updated_memories[0]["content"]
            == "User switched to Poetry for package management."
        )

        # 5. حذف الذكرى يدوياً عبر API
        del_mem_resp = await client.delete(f"/memories/{saved_mem_id}/user/shawky")
        assert del_mem_resp.status_code == 200
        assert (await client.get("/memories/user/shawky")).json()["memories"] == []

    await lg_conn.close()
    await app_db.close()
