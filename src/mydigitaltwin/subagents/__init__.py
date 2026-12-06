from .email_agent import get_email_agent


def __getattr__(name: str):
    if name == "email_agent":
        return get_email_agent()
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


__all__ = ["email_agent", "get_email_agent"]
