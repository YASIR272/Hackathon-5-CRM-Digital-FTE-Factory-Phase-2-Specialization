"""Agent Factory — creates agent instances by type."""

from .intent_agent import IntentAgent
from .response_agent import ResponseAgent
from .escalation_agent import EscalationAgent


class AgentFactory:
    """Factory for creating agent instances.

    # TODO: Add configuration-based agent creation and dependency injection.
    """

    _agents = {
        "intent": IntentAgent,
        "response": ResponseAgent,
        "escalation": EscalationAgent,
    }

    def create(self, agent_type: str):
        """Create an agent instance by type name.

        # TODO: Add validation, configuration passing, and error handling.
        """
        agent_class = self._agents.get(agent_type)
        if agent_class is None:
            raise ValueError(f"Unknown agent type: {agent_type}")
        return agent_class()
