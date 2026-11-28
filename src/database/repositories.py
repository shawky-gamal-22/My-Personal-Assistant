import uuid
import aiosqlite


class ConversationRepository:
    def __init__(self, conn: aiosqlite.Connection):
        self.conn = conn

    async def create(
        self,
        user_id: str,
        first_message: str,
        conversation_id: str | None = None,
    ) -> dict:
        conv_id = conversation_id or str(uuid.uuid4())
        thread_id = f"user_{user_id}_thread_{uuid.uuid4().hex[:12]}"
        title = first_message.strip()[:60] or "New Chat"

        await self.conn.execute(
            """
            INSERT INTO conversations (id, user_id, title, thread_id) 
            VALUES (?, ?, ?, ?)
            """,
            (conv_id, user_id, title, thread_id),
        )
        await self.conn.commit()
        return {
            "id": conv_id,
            "user_id": user_id,
            "title": title,
            "thread_id": thread_id,
        }

    async def get_by_id(self, conversation_id: str) -> dict | None:
        async with self.conn.execute(
            """
            SELECT id, user_id, title, thread_id, created_at, updated_at 
            FROM conversations 
            WHERE id = ?
            """,
            (conversation_id,),
        ) as cursor:
            row = await cursor.fetchone()
            return dict(row) if row else None

    async def list_by_user(self, user_id: str) -> list[dict]:
        async with self.conn.execute(
            """
            SELECT id, title, thread_id, created_at, updated_at 
            FROM conversations 
            WHERE user_id = ? 
            ORDER BY updated_at DESC
            """,
            (user_id,),
        ) as cursor:
            rows = await cursor.fetchall()
            return [dict(row) for row in rows]

    async def update_title(self, conversation_id: str, title: str):
        await self.conn.execute(
            """
            UPDATE conversations 
            SET title = ?, updated_at = CURRENT_TIMESTAMP 
            WHERE id = ?
            """,
            (title, conversation_id),
        )
        await self.conn.commit()

    async def touch(self, conversation_id: str):
        await self.conn.execute(
            "UPDATE conversations SET updated_at = CURRENT_TIMESTAMP WHERE id = ?",
            (conversation_id,),
        )
        await self.conn.commit()

    async def delete(self, conversation_id: str) -> bool:
        cursor = await self.conn.execute(
            "DELETE FROM conversations WHERE id = ?",
            (conversation_id,),
        )
        await self.conn.commit()
        return cursor.rowcount > 0


# ========================================================================================================================


class MessageRepository:
    def __init__(self, conn: aiosqlite.Connection):
        self.conn = conn

    async def add(
        self,
        conversation_id: str,
        role: str,
        content: str,
        message_id: str | None = None,
    ) -> dict:
        msg_id = message_id or str(uuid.uuid4())
        await self.conn.execute(
            """
            INSERT OR IGNORE INTO messages (id, conversation_id, role, content) 
            VALUES (?, ?, ?, ?)
            """,
            (msg_id, conversation_id, role, content),
        )
        await self.conn.commit()
        return {
            "id": msg_id,
            "conversation_id": conversation_id,
            "role": role,
            "content": content,
        }

    async def get_by_conversation(self, conversation_id: str) -> list[dict]:
        async with self.conn.execute(
            """
            SELECT id, role, content, created_at 
            FROM messages 
            WHERE conversation_id = ? 
            ORDER BY created_at ASC, rowid ASC
            """,
            (conversation_id,),
        ) as cursor:
            rows = await cursor.fetchall()
            return [dict(row) for row in rows]
