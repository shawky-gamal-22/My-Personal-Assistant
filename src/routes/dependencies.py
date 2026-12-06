from fastapi import Request
from services.chat_service import ChatService
from database.repositories import MemoryRepository


def get_chat_service(request: Request) -> ChatService:
    return request.app.state.chat_service


def get_memory_repo(request: Request) -> MemoryRepository:
    return request.app.state.memory_repo
