from fastapi import APIRouter, Depends, HTTPException
from mydigitaltwin.agent_twin import AgentTwin
from routes.dependencies import get_agent_twin
from routes.schemas.chat import (
    ChatHistoryResponse,
    CreateSessionRequest,
    SessionResponse,
    UserSessionsResponse,
)

router = APIRouter(prefix="/sessions", tags=["Sessions"])


@router.post("/", response_model=SessionResponse)
async def create_new_session(
    req: CreateSessionRequest,
    agent_twin: AgentTwin = Depends(get_agent_twin),
):
    thread_id = agent_twin.create_session(req.user_id)
    return SessionResponse(thread_id=thread_id)


@router.get("/user/{user_id}", response_model=UserSessionsResponse)
async def get_user_sessions(
    user_id: str,
    agent_twin: AgentTwin = Depends(get_agent_twin),
):
    sessions = await agent_twin.list_user_sessions(user_id)
    return UserSessionsResponse(user_id=user_id, sessions=sessions)


@router.get("/{thread_id}/history", response_model=ChatHistoryResponse)
async def get_session_history(
    thread_id: str,
    agent_twin: AgentTwin = Depends(get_agent_twin),
):
    messages = await agent_twin.get_chat_history(thread_id)
    return ChatHistoryResponse(thread_id=thread_id, messages=messages)


@router.delete("/{thread_id}")
async def remove_session(
    thread_id: str,
    agent_twin: AgentTwin = Depends(get_agent_twin),
):
    deleted = await agent_twin.delete_session(thread_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="Session not found")
    return {"status": "deleted", "thread_id": thread_id}
