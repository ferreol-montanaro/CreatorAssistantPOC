"""LiteLLM wrapper with Ollama primary + Claude secondary routing."""
import yaml
from pathlib import Path
from typing import AsyncIterator

import litellm

_ROOT = Path(__file__).parent.parent.parent
_config_cache = None


def _cfg():
    global _config_cache
    if _config_cache is None:
        with open(_ROOT / "config.yaml") as f:
            _config_cache = yaml.safe_load(f)
    return _config_cache


def reload_config():
    global _config_cache
    _config_cache = None


def _routing_tasks() -> list[str]:
    return _cfg()["llm"]["routing"].get("use_secondary_for", [])


def _primary_kwargs() -> dict:
    p = _cfg()["llm"]["primary"]
    kwargs = {
        "model": f"ollama/{p['model']}",
        "api_base": p["base_url"],
        "temperature": p.get("temperature", 0.7),
        "max_tokens": p.get("max_tokens", 2048),
        # Disable thinking mode for Qwen3 and similar models
        "extra_body": {"options": {"think": False}},
    }
    if p.get("api_key"):
        kwargs["api_key"] = p["api_key"]
    return kwargs


def _secondary_kwargs() -> dict:
    s = _cfg()["llm"]["secondary"]
    return {
        "model": s["model"],
        "api_key": s.get("api_key", ""),
        "temperature": s.get("temperature", 0.5),
        "max_tokens": s.get("max_tokens", 4096),
    }


def _choose_kwargs(task: str) -> dict:
    if task in _routing_tasks():
        return _secondary_kwargs()
    return _primary_kwargs()


class _ThinkFilter:
    """Strip <think>...</think> blocks from streamed output (Qwen3, DeepSeek, etc.)."""

    def __init__(self):
        self._buf = ""
        self._in_think = False
        self._done = False

    def feed(self, chunk: str) -> str:
        if self._done:
            return chunk
        self._buf += chunk
        output = []
        while self._buf:
            if self._in_think:
                end = self._buf.find("</think>")
                if end >= 0:
                    self._in_think = False
                    self._done = True
                    remaining = self._buf[end + 8:].lstrip("\n")
                    self._buf = ""
                    if remaining:
                        output.append(remaining)
                else:
                    self._buf = ""
                break
            else:
                start = self._buf.find("<think>")
                if start == 0:
                    self._in_think = True
                    self._buf = self._buf[7:]
                elif start > 0:
                    output.append(self._buf[:start])
                    self._in_think = True
                    self._buf = self._buf[start + 7:]
                else:
                    safe = max(0, len(self._buf) - 6)
                    if safe > 0:
                        output.append(self._buf[:safe])
                        self._buf = self._buf[safe:]
                    break
        return "".join(output)

    def flush(self) -> str:
        result = "" if self._in_think else self._buf
        self._buf = ""
        return result


async def stream(task: str, messages: list[dict]) -> AsyncIterator[str]:
    """Stream tokens, stripping <think> blocks and routing to correct model."""
    kwargs = _choose_kwargs(task)
    f = _ThinkFilter()
    try:
        response = await litellm.acompletion(messages=messages, stream=True, **kwargs)
        async for chunk in response:
            delta = chunk.choices[0].delta
            if delta and delta.content:
                out = f.feed(delta.content)
                if out:
                    yield out
        tail = f.flush()
        if tail:
            yield tail
    except Exception as e:
        if kwargs is not _primary_kwargs():
            # Fallback to primary
            f2 = _ThinkFilter()
            primary = _primary_kwargs()
            response = await litellm.acompletion(messages=messages, stream=True, **primary)
            async for chunk in response:
                delta = chunk.choices[0].delta
                if delta and delta.content:
                    out = f2.feed(delta.content)
                    if out:
                        yield out
            tail = f2.flush()
            if tail:
                yield tail
        else:
            raise


async def complete(task: str, messages: list[dict]) -> str:
    """Non-streaming completion, strips think blocks from result."""
    kwargs = _choose_kwargs(task)
    try:
        response = await litellm.acompletion(messages=messages, **kwargs)
        content = response.choices[0].message.content or ""
        # Strip think block from complete response
        import re
        content = re.sub(r"<think>.*?</think>", "", content, flags=re.DOTALL).strip()
        return content
    except Exception:
        if kwargs is not _primary_kwargs():
            primary = _primary_kwargs()
            response = await litellm.acompletion(messages=messages, **primary)
            content = response.choices[0].message.content or ""
            import re
            content = re.sub(r"<think>.*?</think>", "", content, flags=re.DOTALL).strip()
            return content
        raise
