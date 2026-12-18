"""Model factory.

Which LLM runs is one switch, LLM_PROVIDER (in .env) or model.provider (config.yaml):
  lmstudio  -> a local model served by LM Studio's OpenAI-compatible server
  ollama    -> a model served by Ollama (this machine or another one on your network),
               through Ollama's OpenAI-compatible /v1 endpoint
  anthropic -> hosted Claude (ANTHROPIC_API_KEY)
  offline   -> no LLM (rules router + templates)
Specs look like "lmstudio:auto", "ollama:qwen2.5:7b", "anthropic:claude-opus-5-5".
Any other LangChain init_chat_model spec ("openai:...", "google_genai:...") also works.

Run `python -m support_agent.llm` to check that the configured model is reachable.
"""

from __future__ import annotations

import json
import os
import re
import urllib.error
import urllib.request
from functools import lru_cache

from langchain_core.language_models import BaseChatModel

from support_agent.config import get_settings


# ---------------------------------------------------------------- LM Studio helpers
def _get_json(url: str, timeout: float = 3.0) -> dict | None:
    try:
        with urllib.request.urlopen(url, timeout=timeout) as resp:  # noqa: S310 (local URL)
            return json.loads(resp.read().decode())
    except (urllib.error.URLError, TimeoutError, ValueError, OSError):
        return None


def lmstudio_models(base_url: str | None = None) -> list[dict]:
    """Models LM Studio reports, as dicts with at least 'id' (and 'type'/'state' when the
    native /api/v0 endpoint is available). Empty list if the server isn't running."""
    base = (base_url or get_settings().lmstudio_base_url).rstrip("/")
    root = base[: -len("/v1")] if base.endswith("/v1") else base
    native = _get_json(f"{root}/api/v0/models")  # has type (llm/embeddings) + loaded state
    if native and isinstance(native.get("data"), list):
        return native["data"]
    openai = _get_json(f"{base}/models")
    if openai and isinstance(openai.get("data"), list):
        return openai["data"]
    return []


def resolve_lmstudio_model(name: str, base_url: str | None = None) -> str:
    """'auto' -> the loaded chat model (or the first chat model listed)."""
    if name and name != "auto":
        return name
    models = lmstudio_models(base_url)
    chat = [m for m in models if m.get("type", "llm") in ("llm", "vlm")
            and "embed" not in m.get("id", "").lower()]
    loaded = [m for m in chat if m.get("state") == "loaded"]
    pick = (loaded or chat)
    if not pick:
        raise RuntimeError(
            "LM Studio has no chat model available. Open LM Studio, load a model, and start "
            "the server (Developer tab), or set LLM_PROVIDER=anthropic.")
    return pick[0]["id"]


# ---------------------------------------------------------------- Ollama helpers
def _is_embedding_model(m: dict) -> bool:
    fam = str((m.get("details") or {}).get("family", "")).lower()
    return "embed" in m.get("id", "").lower() or fam in ("bert", "nomic-bert")


def ollama_models(base_url: str | None = None) -> list[dict]:
    """Models Ollama has pulled, as dicts with 'id' and 'state' ("loaded" when it is in
    memory right now). Empty list if the server isn't running."""
    root = (base_url or get_settings().ollama_base_url).rstrip("/")
    tags = _get_json(f"{root}/api/tags")
    if not tags or not isinstance(tags.get("models"), list):
        openai = _get_json(f"{root}/v1/models")  # e.g. behind a proxy that only speaks /v1
        if openai and isinstance(openai.get("data"), list):
            return [{"id": m["id"], "state": "unknown"} for m in openai["data"]]
        return []
    running = {m.get("name") for m in (_get_json(f"{root}/api/ps") or {}).get("models", [])}
    return [{"id": m.get("name") or m.get("model"), "details": m.get("details") or {},
             "state": "loaded" if (m.get("name") in running) else "not-loaded"}
            for m in tags["models"]]


def resolve_ollama_model(name: str, base_url: str | None = None) -> str:
    """'auto' -> the chat model Ollama has in memory, else the first one pulled."""
    if name and name != "auto":
        return name
    chat = [m for m in ollama_models(base_url) if not _is_embedding_model(m)]
    loaded = [m for m in chat if m["state"] == "loaded"]
    pick = loaded or chat
    if not pick:
        raise RuntimeError(
            "Ollama has no chat model. Pull one, e.g. `ollama pull qwen2.5:7b`, or set "
            "OLLAMA_MODEL in .env.")
    return pick[0]["id"]


def check_model(spec: str) -> tuple[bool, str]:
    """Is the model behind `spec` usable right now? Returns (ok, human-readable message)."""
    if spec == "offline":
        return True, "offline mode (no LLM)"
    provider, _, name = spec.partition(":")
    if provider == "lmstudio":
        base = get_settings().lmstudio_base_url
        models = lmstudio_models(base)
        if not models:
            return False, (f"Can't reach LM Studio at {base}. Open LM Studio > Developer tab > "
                           "Start Server, and load a model. (Or set LLM_PROVIDER=anthropic.)")
        try:
            resolved = resolve_lmstudio_model(name, base)
        except RuntimeError as e:
            return False, str(e)
        ids = [m.get("id") for m in models]
        if name != "auto" and resolved not in ids:
            return False, (f"LM Studio doesn't list a model called {resolved!r}. "
                           f"Available: {', '.join(map(str, ids))}")
        return True, f"LM Studio at {base}, model {resolved}"
    if provider == "ollama":
        root = get_settings().ollama_base_url
        models = ollama_models(root)
        if not models:
            return False, (f"Can't reach Ollama at {root}, or it has no models. Start it "
                           "(`ollama serve`, or open the Ollama app) and pull a model "
                           "(`ollama pull qwen2.5:7b`). On another computer, set "
                           "OLLAMA_BASE_URL. (Or set LLM_PROVIDER=lmstudio.)")
        try:
            resolved = resolve_ollama_model(name, root)
        except RuntimeError as e:
            return False, str(e)
        ids = [m["id"] for m in models]
        # "qwen2.5" means "qwen2.5:latest" to Ollama
        if name != "auto" and resolved not in ids and f"{resolved}:latest" not in ids:
            return False, (f"Ollama doesn't have a model called {resolved!r}. Pull it with "
                           f"`ollama pull {resolved}`. Available: {', '.join(ids)}")
        return True, f"Ollama at {root}, model {resolved}"
    if provider == "anthropic":
        if os.getenv("ANTHROPIC_API_KEY") or os.getenv("ANTHROPIC_AUTH_TOKEN"):
            return True, f"Anthropic, model {name}"
        return False, "ANTHROPIC_API_KEY isn't set. Put it in .env (see .env.example)."
    return True, f"{provider} model {name} (not pre-checked)"


# ---------------------------------------------------------------- factory
@lru_cache(maxsize=8)
def get_chat_model(spec: str | None = None) -> BaseChatModel:
    s = get_settings()
    spec = spec or s.agent_model
    if spec == "offline":
        raise RuntimeError("No chat model in offline mode")
    provider, _, name = spec.partition(":")
    # Sampling params are left at defaults on purpose: newer hosted models reject
    # temperature/top_p, and nothing in the code depends on them.
    if provider == "ollama":
        from langchain_openai import ChatOpenAI

        return ChatOpenAI(
            model=resolve_ollama_model(name, s.ollama_base_url),
            base_url=f"{s.ollama_base_url}/v1",
            api_key=os.getenv("OLLAMA_API_KEY", "ollama"),  # Ollama ignores it
            max_tokens=s.max_tokens,
            timeout=s.ollama_timeout,
            max_retries=1,
        )
    if provider == "lmstudio":
        from langchain_openai import ChatOpenAI

        return ChatOpenAI(
            model=resolve_lmstudio_model(name, s.lmstudio_base_url),
            base_url=s.lmstudio_base_url,
            api_key=os.getenv("LMSTUDIO_API_KEY", "lm-studio"),  # LM Studio ignores it
            max_tokens=s.max_tokens,
            timeout=s.lmstudio_timeout,
            max_retries=1,
        )
    from langchain.chat_models import init_chat_model

    return init_chat_model(spec, max_tokens=s.max_tokens)


# ---------------------------------------------------------------- reply parsing
_THINK = re.compile(r"<think>.*?</think>", re.S | re.I)


def message_text(msg) -> str:
    """Plain text of a model reply, whatever its content-block shape. Strips the
    <think>...</think> blocks that local reasoning models (Qwen3, DeepSeek-R1) emit."""
    text = getattr(msg, "text", None)
    if callable(text) and not isinstance(text, str):  # older langchain-core: a method
        text = text()
    if not isinstance(text, str):
        content = getattr(msg, "content", msg)
        if isinstance(content, str):
            text = content
        else:
            text = "".join(b.get("text", "") for b in content if isinstance(b, dict))
    text = _THINK.sub("", text)
    if "</think>" in text:  # opening tag was in the prompt template
        text = text.split("</think>", 1)[1]
    return text.strip()


def parse_json_object(text: str) -> dict | None:
    """Pull the first JSON object out of a model reply (tolerates ```json fences)."""
    text = _THINK.sub("", text)
    m = re.search(r"\{.*\}", text, re.S)
    if not m:
        return None
    try:
        val = json.loads(m.group(0))
    except json.JSONDecodeError:
        # small local models sometimes add text after the object; try the shortest match
        m = re.search(r"\{.*?\}", text, re.S)
        if not m:
            return None
        try:
            val = json.loads(m.group(0))
        except json.JSONDecodeError:
            return None
    return val if isinstance(val, dict) else None


def main() -> int:
    """`python -m support_agent.llm`: show the provider and check the models are reachable."""
    s = get_settings()
    print(f"LLM_PROVIDER = {s.provider}")
    ok_all = True
    for role, spec in (("agent", s.agent_model), ("judge", s.judge_model)):
        ok, msg = check_model(spec)
        ok_all &= ok
        print(f"  {role:<5} {spec:<40} {'OK ' if ok else 'ERR'} {msg}")
    if s.provider == "lmstudio" or s.agent_model.startswith("lmstudio:"):
        ids = [m.get("id") for m in lmstudio_models()]
        if ids:
            print("  LM Studio lists:", ", ".join(map(str, ids)))
    if s.provider == "ollama" or s.agent_model.startswith("ollama:"):
        models = ollama_models()
        if models:
            print("  Ollama has:", ", ".join(
                m["id"] + (" (in memory)" if m["state"] == "loaded" else "") for m in models))
    return 0 if ok_all else 1


if __name__ == "__main__":
    raise SystemExit(main())
