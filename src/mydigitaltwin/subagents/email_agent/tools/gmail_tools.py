from pathlib import Path
from langchain_google_community import GmailToolkit
from langchain_google_community.gmail.utils import (
    build_gmail_service,
    get_google_credentials,
)

BASE_DIR = Path(__file__).resolve().parent
TOKEN_FILE = BASE_DIR / "token.json"
CREDENTIALS_FILE = BASE_DIR / "credentials.json"


def is_gmail_configured() -> bool:
    """Return True when local Gmail OAuth credentials/token files exist."""
    return CREDENTIALS_FILE.exists() and TOKEN_FILE.exists()


def get_gmail_toolkit():
    """
    Get the Gmail toolkit for interacting with Gmail API.

    Returns:
        list: Tools from GmailToolkit.
    """
    credentials = get_google_credentials(
        token_file=str(TOKEN_FILE),
        scopes=["https://mail.google.com/"],
        client_secrets_file=str(CREDENTIALS_FILE),
    )
    api_resource = build_gmail_service(credentials=credentials)
    toolkit = GmailToolkit(api_resource=api_resource)
    return toolkit.get_tools()
