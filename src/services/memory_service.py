import logging
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import HumanMessage, SystemMessage
from database.repositories import MemoryRepository
from schemas.memory import MemoryExtractionResult

logger = logging.getLogger(__name__)

EXTRACTION_SYSTEM_PROMPT = """You are a Long-Term Memory Extractor for a personal AI assistant.
Inspect the latest user message (with assistant reply for context) and decide if it reveals any DURABLE, PERSONAL facts worth remembering across future conversations.

Categories:
- profile: Identity, education, career, skills, hardware/OS setup.
- preference: Coding style, preferred tools/libraries, response format likes/dislikes.
- project: Ongoing projects, architecture decisions, goals.
- constraint: Permanent limitations or rules (e.g., disk space limits, forbidden tools).

CRITICAL RULES:
1. DEFAULT TO EMPTY: Most messages (general Q&A, code debugging, explanations) contain NO personal facts. Return `operations: []` in those cases.
2. DO NOT force extraction. Only extract explicit facts stated or strongly confirmed by the user.
3. DEDUPLICATE & RECONCILE against the "Existing Memories" list:
   - If the fact is already captured with the same meaning, DO NOT add it again.
   - If the new message updates or contradicts an existing memory, emit `UPDATE` with its exact `memory_id`.
   - If the user explicitly states a past fact is no longer valid, emit `DELETE` with its exact `memory_id`.
4. Write `content` as a concise, standalone English statement about the user."""


class MemoryService:
    def __init__(self, memory_repo: MemoryRepository, llm: BaseChatModel):
        self.memory_repo = memory_repo
        self.structured_llm = llm.with_structured_output(MemoryExtractionResult)

    async def get_formatted_memories(self, user_id: str, limit: int = 15) -> str:
        memories = await self.memory_repo.get_top_memories(user_id=user_id, limit=limit)
        if not memories:
            return ""

        lines = [f"- [{m['category'].upper()}] {m['content']}" for m in memories]
        return "\n".join(lines)

    async def extract_and_reconcile(
        self,
        user_id: str,
        user_message: str,
        assistant_message: str,
        conversation_id: str | None = None,
    ):
        try:
            existing_memories = await self.memory_repo.get_top_memories(
                user_id=user_id, limit=30
            )
            existing_text = (
                "\n".join(
                    f"- id={m['id']} | [{m['category']}] {m['content']}"
                    for m in existing_memories
                )
                if existing_memories
                else "None"
            )

            human_prompt = (
                f"Existing Memories:\n{existing_text}\n\n"
                f"Latest Conversation Turn:\n"
                f"User: {user_message}\n"
                f"Assistant: {assistant_message[:500]}"
            )

            result: MemoryExtractionResult = await self.structured_llm.ainvoke(
                [
                    SystemMessage(content=EXTRACTION_SYSTEM_PROMPT),
                    HumanMessage(content=human_prompt),
                ]
            )

            if not result or not result.operations:
                return

            valid_ids = {m["id"] for m in existing_memories}

            for op in result.operations:
                if op.action == "ADD":
                    await self.memory_repo.add(
                        user_id=user_id,
                        category=op.category,
                        content=op.content,
                        importance=op.importance,
                        source_conversation_id=conversation_id,
                    )
                elif op.action == "UPDATE" and op.memory_id in valid_ids:
                    await self.memory_repo.update(
                        memory_id=op.memory_id,
                        user_id=user_id,
                        category=op.category,
                        content=op.content,
                        importance=op.importance,
                    )
                elif op.action == "DELETE" and op.memory_id in valid_ids:
                    await self.memory_repo.delete(
                        memory_id=op.memory_id,
                        user_id=user_id,
                    )

        except Exception as e:
            logger.warning(
                f"Background memory extraction failed for user {user_id}: {e}"
            )
