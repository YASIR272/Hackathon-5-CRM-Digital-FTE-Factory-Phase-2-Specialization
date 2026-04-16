"""Agent Orchestrator — coordinates intent, response, and escalation agents."""

from .intent_agent import IntentAgent
from .response_agent import ResponseAgent
from .escalation_agent import EscalationAgent


class AgentOrchestrator:
    """Placeholder orchestrator that calls agents in sequence."""

    def __init__(self) -> None:
        self.intent_agent = IntentAgent()
        self.response_agent = ResponseAgent()
        self.escalation_agent = EscalationAgent()

    def process_message(self, message: str) -> dict:
        """Run the full agent pipeline on an inbound message."""
        analysis = self.intent_agent.analyze_intent(message)
        response = self.response_agent.generate_response(analysis)
        escalation = self.escalation_agent.decide_escalation(analysis)

        return {
            "analysis": analysis,
            "response": response,
            "escalation": escalation,
        }
