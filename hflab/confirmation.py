"""Confirmări consumabile, reținute exclusiv în starea sesiunii Gradio."""
from time import monotonic


def confirmed(session, target):
    now = monotonic()
    previous, deadline = session.pop("pending", (None, 0))
    if previous == target and now <= deadline:
        return True
    session["pending"] = (target, now + 15)
    return False
