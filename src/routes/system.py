from fastapi import APIRouter
from config.settings import get_settings
from mydigitaltwin.subagents.email_agent.tools import is_gmail_configured

router = APIRouter(prefix="/system", tags=["System"])


@router.get("/capabilities")
async def get_capabilities():
    settings = get_settings()
    return {
        "llm_type": settings.LLM_TYPE,
        "gmail_configured": is_gmail_configured(),
        "tools": ["email_assistant_tool"],
    }

