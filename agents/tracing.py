"""Optional Langfuse tracing helpers for Anthropic calls."""
from __future__ import annotations

import os
from typing import Any, Callable, TypeVar

from config import LANGFUSE_HOST, LANGFUSE_PUBLIC_KEY, LANGFUSE_SECRET_KEY

T = TypeVar("T")


def _enabled() -> bool:
    return bool(LANGFUSE_PUBLIC_KEY and LANGFUSE_SECRET_KEY)


def _response_text(response: Any) -> str:
    try:
        return response.content[0].text
    except Exception:
        return ""


def traced_generation(
    *,
    name: str,
    model: str,
    input_payload: Any,
    metadata: dict[str, Any] | None,
    call: Callable[[], T],
) -> T:
    """Run a model call inside a Langfuse generation when configured."""
    if not _enabled():
        return call()
    response: T | None = None
    try:
        if LANGFUSE_HOST and not os.getenv("LANGFUSE_BASE_URL"):
            os.environ["LANGFUSE_BASE_URL"] = LANGFUSE_HOST
        from langfuse import get_client

        langfuse = get_client()
    except Exception:
        return call()

    called = False
    try:
        with langfuse.start_as_current_observation(
            as_type="generation",
            name=name,
            model=model,
            input=input_payload,
            metadata=metadata or {},
        ) as generation:
            try:
                called = True
                response = call()
            except Exception as exc:
                try:
                    generation.update(metadata={"error": str(exc), **(metadata or {})})
                except Exception:
                    pass
                raise
            try:
                generation.update(output=_response_text(response))
            except Exception:
                pass
            return response
    except Exception:
        if response is not None:
            return response
        if called:
            raise
        return call()
    finally:
        try:
            langfuse.flush()
        except Exception:
            pass
