"""Minimal security placeholders."""


def get_current_user():
    """Return a dummy user. Placeholder only."""
    # TODO: implement real authentication later
    return {"id": "dummy-user", "name": "Test User"}
