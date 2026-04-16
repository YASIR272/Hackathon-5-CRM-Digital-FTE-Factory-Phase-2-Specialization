"""Entry point for agents service."""

from .agent_orchestrator import AgentOrchestrator


def main():
    """Run a simple orchestrator example."""
    orchestrator = AgentOrchestrator()
    result = orchestrator.process_message("Hello, what is my order status?")
    print(f"Orchestrator result: {result}")


if __name__ == "__main__":
    main()
