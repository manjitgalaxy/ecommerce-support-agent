"""Model factory. Swap models with SUPPORT_AGENT_MODEL / config.yaml, e.g.
'anthropic:claude-opus-5-5', 'openai:gpt-5-mini', 'ollama:llama3.1', or 'offline'.
"""

from __future__ import annotations

import json
import re
from functools import lru_cache

from langchain_core.language_models import BaseChatModel

from support_agent.config import get_settings


@lru_cache(maxsize=4)
def get_chat_model(spec: str | None = None) -> BaseChatModel:
    from langchain.chat_models import init_chat_model

    spec = spec or get_settings().agent_model
    if spec == "offline":
        raise RuntimeError("No chat model in offline mode")
    # "provider:model". Sampling params are left at defaults on purpose: newer models
    # reject temperature/top_p, and the rest of the code doesn't depend on them.
    return init_chat_model(spec, max_tokens=get_settings().max_tokens)


def message_text(msg) -> str:
    """Plain text of a model reply, whatever its content-block shape."""
    text = getattr(msg, "text", None)
    if callable(text) and not isinstance(text, str):  # older langchain-core: a method
        text = text()
    if isinstance(text, str):
        return text.strip()
    content = getattr(msg, "content", msg)
    if isinstance(content, str):
        return content.strip()
    return "".join(b.get("text", "") for b in content if isinstance(b, dict)).strip()


def parse_json_object(text: str) -> dict | None:
    """Pull the first JSON object out of a model reply (tolerates ```json fences)."""
    m = re.search(r"\{.*\}", text, re.S)
    if not m:
        return None
    try:
        val = json.loads(m.group(0))
    except json.JSONDecodeError:
        return None
    return val if isinstance(val, dict) else None
