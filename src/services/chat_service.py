import asyncio
import json
import logging
from typing import AsyncGenerator
from database.repositories import ConversationRepository, MessageRepository
from mydigitaltwin.agent_twin import AgentTwin
from services.memory_service import MemoryService

logger = logging.getLogger(__name__)


class ChatService:
    def __init__(
        self,
        conv_repo: ConversationRepository,
        msg_repo: MessageRepository,
        agent_twin: AgentTwin,
        memory_service: MemoryService,
    ):
        self.conv_repo = conv_repo
        self.msg_repo = msg_repo
        self.agent_twin = agent_twin
        self.memory_service = memory_service
        self._background_tasks: set[asyncio.Task] = set()

    def _spawn_background_task(self, coro):
        "Running a background task to prevent premature deletion by the Garbage Collector"

        task = asyncio.create_task(coro)
        self._background_tasks.add(task)
        task.add_done_callback(self._background_tasks.discard)

    async def _generate_and_update_title(
        self, conversation_id: str, question: str, answer: str
    ):
        try:
            new_title = await self.agent_twin.generate_title(question, answer)
            if new_title:
                await self.conv_repo.update_title(conversation_id, new_title)
        except Exception as e:
            logger.warning(f"Failed to auto-generate title for {conversation_id}: {e}")

    async def send_message_stream(
        self,
        user_id: str,
        question: str,
        conversation_id: str | None = None,
        message_id: str | None = None,
    ) -> AsyncGenerator[str, None]:
        conversation = None
        is_new_conversation = False

        if conversation_id:
            conversation = await self.conv_repo.get_by_id(conversation_id)

        if not conversation:
            is_new_conversation = True
            conversation = await self.conv_repo.create(
                user_id=user_id,
                first_message=question,
                conversation_id=conversation_id,
            )

        conv_id = conversation["id"]
        thread_id = conversation["thread_id"]

        meta_payload = json.dumps(
            {
                "type": "metadata",
                "conversation_id": conv_id,
                "title": conversation["title"],
            },
            ensure_ascii=False,
        )
        yield f"data: {meta_payload}\n\n"

        await self.msg_repo.add(
            conversation_id=conv_id,
            role="user",
            content=question,
            message_id=message_id,
        )
        await self.conv_repo.touch(conv_id)

        formatted_memories = await self.memory_service.get_formatted_memories(user_id)

        full_response_chunks: list[str] = []
        try:
            async for event in self.agent_twin.stream_ask(
                question=question,
                thread_id=thread_id,
                memories=formatted_memories,
            ):
                if event["type"] == "token":
                    full_response_chunks.append(event["content"])

                payload = json.dumps(event, ensure_ascii=False)
                yield f"data: {payload}\n\n"

            full_answer = "".join(full_response_chunks)
            if full_answer:
                await self.msg_repo.add(
                    conversation_id=conv_id,
                    role="assistant",
                    content=full_answer,
                )
                await self.conv_repo.touch(conv_id)

                if is_new_conversation:
                    self._spawn_background_task(
                        self._generate_and_update_title(conv_id, question, full_answer)
                    )

                self._spawn_background_task(
                    self.memory_service.extract_and_reconcile(
                        user_id=user_id,
                        user_message=question,
                        assistant_message=full_answer,
                        conversation_id=conv_id,
                    )
                )

            yield f"data: {json.dumps({'type': 'done'})}\n\n"

        except Exception as e:
            error_payload = json.dumps(
                {"type": "error", "message": str(e)},
                ensure_ascii=False,
            )
            yield f"data: {error_payload}\n\n"

    async def get_user_conversations(self, user_id: str) -> list[dict]:
        return await self.conv_repo.list_by_user(user_id)

    async def get_conversation_history(self, conversation_id: str) -> dict | None:
        conversation = await self.conv_repo.get_by_id(conversation_id)
        if not conversation:
            return None
        messages = await self.msg_repo.get_by_conversation(conversation_id)
        return {
            "conversation": conversation,
            "messages": messages,
        }

    async def delete_conversation(self, conversation_id: str) -> bool:
        conversation = await self.conv_repo.get_by_id(conversation_id)
        if not conversation:
            return False

        await self.agent_twin.delete_checkpoints(conversation["thread_id"])
        return await self.conv_repo.delete(conversation_id)
