from functools import lru_cache
from langchain.agents import create_agent
from mydigitaltwin.llm_factory import LLMFactory
from .prompts import GMAIL_AGENT_SYSTEM_PROMPT
from .tools import get_gmail_toolkit


@lru_cache(maxsize=1)
def get_email_agent():
    """Lazily construct and cache the compiled Gmail sub-agent."""
    llm = LLMFactory().create_llm("GROQ")
    tools = get_gmail_toolkit()
    return create_agent(
        model=llm,
        tools=tools,
        system_prompt=GMAIL_AGENT_SYSTEM_PROMPT,
    )


def __getattr__(name: str):
    if name == "agent":
        return get_email_agent()
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


if __name__ == "__main__":
    query = "give me the last unread email from my inbox"
    stream = get_email_agent().stream_events(
        {"messages": [{"role": "user", "content": query}]},
        version="v2",
    )
    for event in stream:
        print(event)
