from pydantic import BaseModel


class ChatRequest(BaseModel):
    question: str
    thread_id: str


class CreateSessionRequest(BaseModel):
    user_id: str


class SessionResponse(BaseModel):
    thread_id: str


class UserSessionsResponse(BaseModel):
    user_id: str
    sessions: list[str]


class MessageItem(BaseModel):
    role: str
    content: str


class ChatHistoryResponse(BaseModel):
    thread_id: str
    messages: list[MessageItem]
