import contextvars
import functools
import inspect
import time
from collections.abc import Callable
from typing import Any, Optional

from chronotrace.core import ChronoTraceKernel

_active_tracer: contextvars.ContextVar[Optional["Tracer"]] = contextvars.ContextVar("_active_tracer", default=None)


STEP_REGISTRY: dict[str, Callable[..., Any]] = {}


class Tracer:
    """Context manager routing @traced_step calls into a ChronoTraceKernel."""

    def __init__(
        self,
        kernel: ChronoTraceKernel,
        branch: str = "main",
        agent: str = "pipeline",
        initial_state: dict[str, Any] | None = None,
    ):
        self.kernel = kernel
        self.branch = branch
        self.agent = agent
        self.state: dict[str, Any] = dict(initial_state or {})
        self._token: contextvars.Token[Any] | None = None
        self._call_stack: list[int] = []

    def __enter__(self) -> "Tracer":
        self._token = _active_tracer.set(self)
        return self

    def __exit__(self, exc_type: Any, exc_val: Any, exc_tb: Any) -> None:
        if self._token is not None:
            _active_tracer.reset(self._token)
            self._token = None


def _bind_inputs(fn: Callable[..., Any], args: tuple, kwargs: dict) -> dict[str, Any]:
    sig = inspect.signature(fn)
    bound = sig.bind_partial(*args, **kwargs)
    bound.apply_defaults()
    return {k: v for k, v in bound.arguments.items() if k != "state"}


def traced_step(name: str, agent: str | None = None) -> Callable[[Callable[..., Any]], Callable[..., Any]]:
    """Records input, output, status, latency, and state on an active Tracer."""

    def decorator(fn: Callable[..., Any]) -> Callable[..., Any]:
        sig = inspect.signature(fn)
        takes_state = "state" in sig.parameters
        STEP_REGISTRY[name] = fn

        @functools.wraps(fn)
        def wrapper(*args: Any, **kwargs: Any) -> Any:
            tracer = _active_tracer.get()
            if tracer is None:
                return fn(*args, **kwargs)
            inputs = _bind_inputs(fn, args, kwargs)
            parent_seq = tracer._call_stack[-1] if tracer._call_stack else None
            seq = len(tracer.kernel.branches.get(tracer.branch, [])) + 1
            tracer._call_stack.append(seq)
            t0 = time.perf_counter()
            try:
                call_kw = {"state": tracer.state, **kwargs} if (takes_state and "state" not in kwargs) else kwargs
                out = fn(*args, **call_kw)
                ms = (time.perf_counter() - t0) * 1000.0
                if isinstance(out, dict):
                    tracer.state.update(out)
                tracer.state["last_step"] = name
                out_payload = out if isinstance(out, dict) else {"result": out}
                tracer.kernel.record(
                    tracer.branch, agent or tracer.agent, name, "OK", ms,
                    inputs, out_payload, tracer.state, parent_seq=parent_seq,
                )
                return out
            except Exception as exc:
                ms = (time.perf_counter() - t0) * 1000.0
                tracer.state["last_error"] = f"{type(exc).__name__}: {exc}"
                diag = f"{type(exc).__name__}: {exc}"
                tracer.kernel.record(
                    tracer.branch, agent or tracer.agent, name, "FAILED", ms,
                    inputs, {"error": str(exc)}, tracer.state, diagnostic=diag, parent_seq=parent_seq,
                )
                raise
            finally:
                tracer._call_stack.pop()

        return wrapper

    return decorator
