from contextlib import asynccontextmanager
from fastapi import FastAPI
import aiosqlite
from fastapi.middleware.cors import CORSMiddleware
from mydigitaltwin.agent_twin import AgentTwin
from routes import api_router
from config.settings import get_settings


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Initialize the database connection
    settings = get_settings()
    db_path = settings.DATABASE_PATH
    conn = await aiosqlite.connect(db_path)
    app.state.agent_twin = AgentTwin(conn=conn)

    yield

    # Close the database connection
    await conn.close()


app = FastAPI(title="MyDigitalTwin API", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(api_router)
