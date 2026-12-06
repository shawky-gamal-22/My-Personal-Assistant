from fastapi import APIRouter
from routes.chat import router as chat_router
from routes.conversations import router as conversations_router
from routes.memories import router as memories_router
from routes.system import router as system_router

api_router = APIRouter()
api_router.include_router(chat_router)
api_router.include_router(conversations_router)
api_router.include_router(memories_router)
api_router.include_router(system_router)
