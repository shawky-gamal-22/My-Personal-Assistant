from pydantic import BaseModel


class ChatRequest(BaseModel):
    user_id: str
    question: str
    conversation_id: str | None = None
    message_id: str | None = None


class ConversationSummary(BaseModel):
    id: str
    title: str
    thread_id: str
    created_at: str
    updated_at: str


class UserConversationsResponse(BaseModel):
    user_id: str
    conversations: list[ConversationSummary]


class MessageItem(BaseModel):
    id: str
    role: str
    content: str
    created_at: str


class ConversationHistoryResponse(BaseModel):
    conversation: ConversationSummary
    messages: list[MessageItem]
