import json
from typing import AsyncGenerator
from database.repositories import ConversationRepository, MessageRepository
from mydigitaltwin.agent_twin import AgentTwin


class ChatService:
    def __init__(
        self,
        conv_repo: ConversationRepository,
        msg_repo: MessageRepository,
        agent_twin: AgentTwin,
    ):
        self.conv_repo = conv_repo
        self.msg_repo = msg_repo
        self.agent_twin = agent_twin

    async def send_message_stream(
        self,
        user_id: str,
        question: str,
        conversation_id: str | None = None,
        message_id: str | None = None,
    ) -> AsyncGenerator[str, None]:

        conversation = None
        if conversation_id:
            conversation = await self.conv_repo.get_by_id(conversation_id)

        if not conversation:
            conversation = await self.conv_repo.create(
                user_id=user_id,
                first_message=question,
                conversation_id=conversation_id,
            )

        conv_id = conversation["id"]
        thread_id = conversation["thread_id"]

        # Send conversation data to the frontend immediately (very useful in the first message to retrieve the new conv_id)
        meta_payload = json.dumps(
            {
                "type": "metadata",
                "conversation_id": conv_id,
                "title": conversation["title"],
            },
            ensure_ascii=False,
        )
        yield f"data: {meta_payload}\n\n"

        # 2. Save the user message before running the Agent (to ensure it isn't lost if a failure occurs)
        await self.msg_repo.add(
            conversation_id=conv_id,
            role="user",
            content=question,
            message_id=message_id,
        )
        await self.conv_repo.touch(conv_id)

        # Run the Agent and aggregate the respnose
        full_response_chunks: list[str] = []
        try:
            async for raw_sse in self.agent_twin.stream_ask(question, thread_id):
                yield raw_sse

                if raw_sse.startswith("data: "):
                    data = json.loads(raw_sse.removeprefix("data: ").strip())
                    if data.get("type") == "token" and data.get("content"):
                        full_response_chunks.append(data["content"])

            # save the assistant response
            full_answer = "".join(full_response_chunks)
            if full_answer:
                await self.msg_repo.add(
                    conversation_id=conv_id,
                    role="assistant",
                    content=full_answer,
                )
                await self.conv_repo.touch(conv_id)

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
