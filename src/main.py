from contextlib import asynccontextmanager
import aiosqlite
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from config.settings import get_settings
from database.connection import AppDatabase
from database.repositories import (
    ConversationRepository,
    MessageRepository,
    MemoryRepository,
)
from mydigitaltwin.agent_twin import AgentTwin
from routes import api_router
from services.chat_service import ChatService
from services.memory_service import MemoryService


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()

    app_db = AppDatabase()
    await app_db.connect()

    lg_conn = await aiosqlite.connect(settings.DATABASE_PATH)
    await lg_conn.execute("PRAGMA journal_mode=WAL;")
    await lg_conn.execute("PRAGMA busy_timeout=5000;")

    conv_repo = ConversationRepository(app_db.conn)
    msg_repo = MessageRepository(app_db.conn)
    mem_repo = MemoryRepository(app_db.conn)

    agent_twin = AgentTwin(conn=lg_conn)
    memory_service = MemoryService(memory_repo=mem_repo, llm=agent_twin.llm)

    app.state.memory_repo = mem_repo
    app.state.chat_service = ChatService(
        conv_repo=conv_repo,
        msg_repo=msg_repo,
        agent_twin=agent_twin,
        memory_service=memory_service,
    )

    yield

    await lg_conn.close()
    await app_db.close()


app = FastAPI(title="MyDigitalTwin API", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(api_router)
