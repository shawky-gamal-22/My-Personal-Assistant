from fastapi import APIRouter, Depends
from fastapi.responses import StreamingResponse
from routes.dependencies import get_agent_twin
from mydigitaltwin.agent_twin import AgentTwin
from routes.schemas.chat import ChatRequest

router = APIRouter(prefix="/chat", tags=["Chat"])


@router.post("/stream")
async def chat_stream(
    req: ChatRequest,
    agent_twin: AgentTwin = Depends(get_agent_twin),
):
    return StreamingResponse(
        agent_twin.stream_ask(req.question, req.thread_id),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )