from fastapi import APIRouter, Depends
from fastapi.responses import StreamingResponse
from .dependencies import get_chat_service
from .schemas.chat import ChatRequest
from services.chat_service import ChatService

router = APIRouter(prefix="/chat", tags=["Chat"])


@router.post("/stream")
async def chat_stream(
    req: ChatRequest,
    chat_service: ChatService = Depends(get_chat_service),
):
    return StreamingResponse(
        chat_service.send_message_stream(
            user_id=req.user_id,
            question=req.question,
            conversation_id=req.conversation_id,
            message_id=req.message_id,
        ),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )
