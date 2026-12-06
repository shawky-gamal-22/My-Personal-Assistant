from langchain.tools import tool
from .subagents import get_email_agent


@tool
async def email_assistant_tool(task: str) -> str:
    """Delegate any Gmail-related tasks to the specialized Email Sub-Agent.

    WHEN TO USE THIS TOOL:
    - Searching or finding specific emails, threads, senders, subjects, or attachments in Gmail.
    - Reading, summarizing, or extracting information from individual emails or full email conversations.
    - Drafting new emails or replies for user review.
    - Sending emails (ONLY after the user has explicitly confirmed the recipient, subject, and body).
    - Do NOT use this tool for general writing tasks that do not involve Gmail, or for calendar/scheduling tasks unless checking email confirmations.

    HOW TO USE THIS TOOL (INPUT GUIDELINES):
    - Pass a clear, self-contained natural-language instruction in `task` containing all necessary context (e.g., sender names/addresses, keywords, date ranges, or full recipient/subject/body details for drafts/sends).
    - Because the sub-agent has no access to your conversation history, explicitly include any relevant names, email addresses, or prior context in `task`.
    - For sending emails: explicitly state in `task` whether the user has already approved sending, or instruct the sub-agent to create a draft first.

    RETURNS:
    - A concise summary of the retrieved email information, confirmation of the created draft, or the status of the sent message.
    """
    try:
        agent = get_email_agent()
        result = await agent.ainvoke(
            {"messages": [("user", task)]},
            config={"tags": ["subagent"], "metadata": {"is_subagent": True}},
        )
        return str(result["messages"][-1].content)
    except Exception as exc:
        return f"Unable to complete the Gmail task right now: {exc}"
