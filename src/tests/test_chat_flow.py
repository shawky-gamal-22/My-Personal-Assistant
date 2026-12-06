import asyncio
import json
from typing import AsyncGenerator
import aiosqlite
import pytest
from httpx import ASGITransport, AsyncClient
from database.connection import AppDatabase
from database.repositories import ConversationRepository, MessageRepository
from main import app
from services.chat_service import ChatService


class DummyMemoryService:
    async def get_formatted_memories(self, user_id: str, limit: int = 15) -> str:
        return ""

    async def extract_and_reconcile(self, **kwargs):
        pass


class FakeAgentTwin:
    def __init__(self, conn: aiosqlite.Connection):
        self.conn = conn
        self.deleted_threads: list[str] = []

    async def _ensure_mock_checkpoint_table(self):
        await self.conn.execute(
            "CREATE TABLE IF NOT EXISTS checkpoints (thread_id TEXT, checkpoint_id TEXT)"
        )
        await self.conn.commit()

    async def stream_ask(
        self, question: str, thread_id: str, memories: str = ""
    ) -> AsyncGenerator[dict, None]:
        await self._ensure_mock_checkpoint_table()
        await self.conn.execute(
            "INSERT INTO checkpoints (thread_id, checkpoint_id) VALUES (?, ?)",
            (thread_id, "chk_1"),
        )
        await self.conn.commit()

        for word in ["This ", "is ", "a ", "mocked ", "response."]:
            yield {"type": "token", "content": word}

    async def generate_title(self, first_question: str, first_answer: str) -> str:
        return "Auto Generated Title"

    async def delete_checkpoints(self, thread_id: str):
        self.deleted_threads.append(thread_id)
        await self._ensure_mock_checkpoint_table()
        await self.conn.execute(
            "DELETE FROM checkpoints WHERE thread_id = ?", (thread_id,)
        )
        await self.conn.commit()


async def build_test_app(db_path: str):
    app_db = AppDatabase()
    app_db.db_path = db_path
    await app_db.connect()

    lg_conn = await aiosqlite.connect(db_path)
    conv_repo = ConversationRepository(app_db.conn)
    msg_repo = MessageRepository(app_db.conn)
    fake_agent = FakeAgentTwin(conn=lg_conn)

    app.state.chat_service = ChatService(
        conv_repo=conv_repo,
        msg_repo=msg_repo,
        agent_twin=fake_agent,
        memory_service=DummyMemoryService(),
    )
    return app_db, lg_conn, fake_agent


@pytest.mark.asyncio
async def test_full_conversation_lifecycle_and_restart(tmp_path):
    db_file = str(tmp_path / "test_twin.sqlite")
    app_db, lg_conn, fake_agent = await build_test_app(db_file)

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        # 1. إرسال أول رسالة (Create on First Message)
        events = []
        async with client.stream(
            "POST",
            "/chat/stream",
            json={
                "user_id": "shawky",
                "question": "Explain MyDigitalTwin architecture",
            },
        ) as response:
            assert response.status_code == 200
            async for line in response.aiter_lines():
                if line.startswith("data: "):
                    events.append(json.loads(line.removeprefix("data: ")))

        # التحقق من تسلسل أحداث الـ SSE
        assert events[0]["type"] == "metadata"
        conv_id = events[0]["conversation_id"]
        assert events[-1]["type"] == "done"

        # انتظار اكتمال مهمة الخلفية الخاصة بتوليد العنوان
        if app.state.chat_service._background_tasks:
            await asyncio.gather(*app.state.chat_service._background_tasks)

        # 2. إرسال رسالة ثانية في نفس المحادثة مع message_id لاختبار الـ Idempotency
        for _ in range(2):  # تكرار الطلب مرتين لمحاكاة Retry
            async with client.stream(
                "POST",
                "/chat/stream",
                json={
                    "user_id": "shawky",
                    "question": "Follow up question",
                    "conversation_id": conv_id,
                    "message_id": "msg_unique_101",
                },
            ) as resp:
                assert resp.status_code == 200
                await resp.aread()

    # 3. محاكاة إغلاق السيرفر وإعادة تشغيله (Restart Persistence)
    await lg_conn.close()
    await app_db.close()

    app_db_restarted, lg_conn_restarted, fake_agent_restarted = await build_test_app(
        db_file
    )

    async with AsyncClient(transport=transport, base_url="http://test") as client:
        # التحقق من قائمة محادثات المستخدم وتحديث العنوان التلقائي
        list_resp = await client.get("/conversations/user/shawky")
        assert list_resp.status_code == 200
        conversations = list_resp.json()["conversations"]
        assert len(conversations) == 1
        assert conversations[0]["id"] == conv_id
        assert conversations[0]["title"] == "Auto Generated Title"

        # التحقق من سجل الرسائل وعدم تكرار الرسالة المرسلة مرتين
        hist_resp = await client.get(f"/conversations/{conv_id}/history")
        assert hist_resp.status_code == 200
        messages = hist_resp.json()["messages"]

        # نتوقع 4 رسائل: (سؤال 1 + رد 1 + سؤال 2 مرة واحدة + رد 2)
        user_msgs = [m for m in messages if m["role"] == "user"]
        assert len(user_msgs) == 2
        assert user_msgs[0]["content"] == "Explain MyDigitalTwin architecture"
        assert user_msgs[1]["content"] == "Follow up question"

        # 4. حذف المحادثة والتأكد من حذف البيانات والـ Checkpoints معاً
        del_resp = await client.delete(f"/conversations/{conv_id}")
        assert del_resp.status_code == 200
        assert len(fake_agent_restarted.deleted_threads) == 1

        # التأكد من اختفاء المحادثة عند طلبها مجدداً
        not_found_resp = await client.get(f"/conversations/{conv_id}/history")
        assert not_found_resp.status_code == 404

    await lg_conn_restarted.close()
    await app_db_restarted.close()
