# MyDigitalTwin

MyDigitalTwin is a local desktop chat application powered by the Agent Twin API.
It provides a conversation history, a streaming chat view, and a simple dark
interface.

## Run the desktop app

1. Install the project dependencies with `uv sync`.
2. Configure the required model and database settings in `.env`.
3. Launch the app with `uv run mydigitaltwin`.

The desktop app starts the FastAPI service on a local-only address and shuts it
down when the window closes. Conversations are stored using the configured
SQLite database.

To run the API independently for development, start Uvicorn with `src` on the
Python import path and use `main:app`.