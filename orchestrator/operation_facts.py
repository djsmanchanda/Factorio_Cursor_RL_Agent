# Path: orchestrator/operation_facts.py | Purpose: Retain read-only decision evidence in the selected operation's durable invocation.
"""Facts explain an invocation; they never authorize dispatch or clear a fence."""
from contextlib import contextmanager
from contextvars import ContextVar


_sink = ContextVar("operation_fact_sink", default=None)
_first = ContextVar("operation_first_fact", default=None)


def enabled():
    return _sink.get() is not None


def record(kind, **facts):
    sink = _sink.get()
    if sink is not None:
        sink({"kind": kind, **facts})


def record_first(kind, build):
    scope = _first.get()
    if scope is not None and scope[0] == kind:
        _first.set(None)
        scope[1]({"kind": kind, **build()})


@contextmanager
def capture_first(kind, sink):
    """Retain one lazily built diagnostic without enabling general fact capture."""
    token = _first.set((kind, sink))
    try:
        yield
    finally:
        _first.reset(token)


@contextmanager
def capture(sink):
    token = _sink.set(sink)
    try:
        yield
    finally:
        _sink.reset(token)


@contextmanager
def collect(kind):
    """Correlate one predicate's direct read while forwarding durable facts."""
    facts = []
    sink = _sink.get()
    def retain(fact):
        if fact["kind"] == kind:
            facts.append(fact)
        sink(fact)
    with capture(retain if sink is not None else None):
        yield facts
