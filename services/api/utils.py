"""Minimal utility functions."""


def get_orchestrator():
    """Return an AgentOrchestrator instance.

    # TODO: Wire up once services.agents package is available in this container.
    """
    try:
        from services.agents import AgentOrchestrator
        return AgentOrchestrator()
    except ImportError:
        return None
