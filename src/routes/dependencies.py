from fastapi import Request
from mydigitaltwin.agent_twin import AgentTwin


def get_agent_twin(request: Request) -> AgentTwin:
    return request.app.state.agent_twin
