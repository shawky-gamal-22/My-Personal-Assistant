# MyDigitalTwin

MyDigitalTwin is a local desktop AI chat application built with **FastAPI**, **LangChain / LangGraph**, **SQLite**, and a **Tkinter** desktop interface. It embeds a local Uvicorn API server that starts automatically with the app and shuts down cleanly when the window closes.

## Features

- **Streaming Chat (SSE):** Token-by-token responses via `POST /chat/stream` with live status updates (`Thinking...`, `Using <tool>...`, `Responding...`) and idempotent message persistence (`message_id`).
- **Persistent Conversations & Memory:** Stores conversations and messages in SQLite (`conversations` and `messages` tables) alongside LangGraph `AsyncSqliteSaver` checkpoints.
- **Token-Budget Summarization:** Automatically summarizes older turns into a rolling conversation summary (`TwinAgentState.summary`) once message history exceeds the configured token budget (`max_tokens=3000`, `keep_recent_tokens=1000`).
- **Automatic Title Generation:** Generates a concise title in the background after the first exchange in a new conversation and updates the desktop sidebar and header automatically.
- **Rich Markdown Desktop UI:**
  - Bordered, responsive **Markdown tables** with column alignment and `<br>` line-break support
  - **Fenced code blocks** with language badge and one-click **Copy** button
  - Headings (`#`–`####`), blockquotes, horizontal dividers, nested/task lists, inline formatting (`**bold**`, `*italic*`, `` `code` ``, `~~strikethrough~~`), and clickable links
  - Sidebar conversation search (`Ctrl+F`), draft-first new chat (`Ctrl+N`), and conversation deletion (removing both DB records and LangGraph checkpoints)

## Project Structure

```text
MyDigitalTwin/
├── Launch MyDigitalTwin.bat        # Windows launcher script
├── pyproject.toml                  # Project metadata & dependencies
├── src/
│   ├── main.py                     # FastAPI app & lifespan initialization
│   ├── config/
│   │   └── settings.py             # Pydantic settings loaded from .env
│   ├── database/
│   │   ├── connection.py           # SQLite schema & WAL connection setup
│   │   └── repositories.py         # ConversationRepository & MessageRepository
│   ├── mydigitaltwin/
│   │   ├── agent_twin.py           # LangGraph agent, summarization & title generation
│   │   ├── llm_factory.py          # LLM provider factory (Groq)
│   │   ├── markdown_renderer.py    # Markdown parser & Tkinter widget renderer
│   │   └── desktop.py              # Desktop UI & embedded Uvicorn server
│   ├── routes/
│   │   ├── __init__.py             # API router registration
│   │   ├── chat.py                 # POST /chat/stream
│   │   ├── conversations.py        # GET/DELETE /conversations endpoints
│   │   ├── dependencies.py         # FastAPI dependency injection
│   │   └── schemas/chat.py         # Request/response Pydantic models
│   ├── services/
│   │   └── chat_service.py         # Chat orchestration, streaming & auto-titling
│   └── tests/
│       ├── test_chat_flow.py       # API & SQLite persistence lifecycle tests
│       ├── test_desktop.py         # Desktop app & auto-title integration tests
│       └── test_markdown_renderer.py # Markdown parsing & widget rendering tests
```

## Setup & Configuration

Requires **Python 3.13+** and [`uv`](https://docs.astral.sh/uv/).

1. Install dependencies:
   ```bash
   uv sync
   ```
2. Create a `.env` file in the project root with the settings required by `src/config/settings.py`:
   ```env
   LLM_TYPE=GROQ
   GROQ_API_KEY=your_groq_api_key
   CHAT_MODEL_NAME=llama-3.3-70b-versatile
   TEMPERATURE=0.7
   MAX_RETRIES=2
   DATABASE_PATH=src/data/mydigitaltwin.db
   ```

## Running the Desktop App

```bash
uv run mydigitaltwin
```

On Windows, you can also run `Launch MyDigitalTwin.bat`. The desktop client automatically binds FastAPI + Uvicorn to a free port on `127.0.0.1` and terminates it when the window exits.

## Running the API Standalone

To run only the FastAPI backend for development (with `src` on `PYTHONPATH`):

```bash
uv run uvicorn main:app --app-dir src --reload
```

### API Endpoints

- `POST /chat/stream` — Stream SSE events (`metadata`, `token`, `tool_start`, `done`, `error`) for a message (`user_id`, `question`, optional `conversation_id` and `message_id`).
- `GET /conversations/user/{user_id}` — List a user's conversations ordered by `updated_at DESC`.
- `GET /conversations/{conversation_id}/history` — Retrieve conversation metadata and ordered message history.
- `DELETE /conversations/{conversation_id}` — Delete a conversation, its messages, and its LangGraph checkpoints.

## Running Tests

```bash
uv run pytest -v
```
