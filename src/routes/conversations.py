from fastapi import APIRouter, Depends, HTTPException
from .dependencies import get_chat_service
from .schemas.chat import ConversationHistoryResponse, UserConversationsResponse
from services.chat_service import ChatService

router = APIRouter(prefix="/conversations", tags=["Conversations"])


@router.get("/user/{user_id}", response_model=UserConversationsResponse)
async def get_user_conversations(
    user_id: str,
    chat_service: ChatService = Depends(get_chat_service),
):
    conversations = await chat_service.get_user_conversations(user_id)
    return UserConversationsResponse(user_id=user_id, conversations=conversations)


@router.get("/{conversation_id}/history", response_model=ConversationHistoryResponse)
async def get_conversation_history(
    conversation_id: str,
    chat_service: ChatService = Depends(get_chat_service),
):
    data = await chat_service.get_conversation_history(conversation_id)
    if not data:
        raise HTTPException(status_code=404, detail="Conversation not found")
    return data


@router.delete("/{conversation_id}")
async def remove_conversation(
    conversation_id: str,
    chat_service: ChatService = Depends(get_chat_service),
):
    deleted = await chat_service.delete_conversation(conversation_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="Conversation not found")
    return {"status": "deleted", "conversation_id": conversation_id}