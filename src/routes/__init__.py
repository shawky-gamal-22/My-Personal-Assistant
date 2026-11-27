from fastapi import APIRouter
from routes.chat import router as chat_router
from routes.sessions import router as sessions_router

api_router = APIRouter()
api_router.include_router(chat_router)
api_router.include_router(sessions_router)
