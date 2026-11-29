"""Model providers.

OpenRouter, Hugging Face Inference Providers, Ollama and any server that speaks
the OpenAI chat-completions protocol share one client. Only the standard
library is used so the package runs on Termux (Android, armv7) without
compiling anything.
"""

import json
import os
import time
import urllib.error
import urllib.request


class ProviderError(Exception):
    """Raised when a provider call fails in a way the user should see."""


PROVIDERS = {
    "openrouter": {
        "base_url": "https://openrouter.ai/api/v1",
        "key_env": "OPENROUTER_API_KEY",
        "key_required": True,
        "default_model": "openai/gpt-oss-120b",
        "extra_headers": {"HTTP-Referer": "https://github.com/Lh29007/xOncode", "X-Title": "xOncode"},
    },
    "huggingface": {
        "base_url": "https://router.huggingface.co/v1",
        "key_env": "HF_TOKEN",
        "key_required": True,
        "default_model": "Qwen/Qwen2.5-Coder-32B-Instruct",
        "extra_headers": {},
    },
    "ollama": {
        "base_url": "http://localhost:11434/v1",
        "key_env": "OLLAMA_API_KEY",
        "key_required": False,
        "default_model": "qwen2.5-coder:7b",
        "extra_headers": {},
    },
    "custom": {
        "base_url": None,  # must be set with: xoncode config set custom base_url URL
        "key_env": "XONCODE_API_KEY",
        "key_required": False,
        "default_model": "",
        "extra_headers": {},
    },
}


class OpenAICompatProvider:
    """Client for an OpenAI-compatible API (chat completions and model list)."""

    def __init__(self, name, base_url, api_key, model, extra_headers=None,
                 timeout=120, retries=3):
        self.name = name
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.model = model
        self.extra_headers = dict(extra_headers or {})
        self.timeout = timeout
        self.retries = retries

    def _headers(self):
        headers = {
            "Content-Type": "application/json",
            "Accept": "application/json",
            "User-Agent": "xOncode/0.1",
        }
        if self.api_key:
            headers["Authorization"] = "Bearer " + self.api_key
        headers.update(self.extra_headers)
        return headers

    def _request(self, method, path, payload=None, retry=True):
        url = self.base_url + path
        data = json.dumps(payload).encode("utf-8") if payload is not None else None
        attempts = self.retries + 1 if retry else 1
        last_error = None
        for attempt in range(attempts):
            request = urllib.request.Request(url, data=data, headers=self._headers(), method=method)
            try:
                with urllib.request.urlopen(request, timeout=self.timeout) as response:
                    body = response.read().decode("utf-8")
                try:
                    return json.loads(body)
                except json.JSONDecodeError as exc:
                    raise ProviderError("Invalid JSON from %s: %s" % (self.name, exc))
            except urllib.error.HTTPError as exc:
                detail = exc.read().decode("utf-8", "replace")[:500]
                last_error = ProviderError("HTTP %d from %s: %s" % (exc.code, self.name, detail))
                if exc.code not in (429, 500, 502, 503, 504):
                    raise last_error
            except (urllib.error.URLError, TimeoutError, OSError) as exc:
                last_error = ProviderError("Network error talking to %s: %s" % (self.name, exc))
            if attempt < attempts - 1:
                time.sleep(min(2 ** attempt, 8))
        raise last_error

    def chat(self, messages, tools=None):
        """Send the conversation and return the assistant message dict.

        The dict has ``role``, ``content`` (str) and ``tool_calls`` (OpenAI format,
        possibly empty).
        """
        payload = {"model": self.model, "messages": messages}
        if tools:
            payload["tools"] = tools
            payload["tool_choice"] = "auto"
        result = self._request("POST", "/chat/completions", payload)
        try:
            message = result["choices"][0]["message"]
        except (KeyError, IndexError, TypeError):
            raise ProviderError("Unexpected response from %s: %s" % (self.name, str(result)[:300]))
        return {
            "role": "assistant",
            "content": message.get("content") or "",
            "tool_calls": message.get("tool_calls") or [],
        }

    def list_models(self):
        """Model ids the server offers, sorted. Raises ProviderError if unsupported."""
        result = self._request("GET", "/models", None, retry=False)
        items = result.get("data") or result.get("models") or []
        ids = []
        for item in items:
            identifier = item.get("id") if isinstance(item, dict) else str(item)
            if identifier:
                ids.append(identifier)
        return sorted(set(ids))

    def ping(self):
        """Send a tiny request and return the reply text (used by `xoncode check`)."""
        reply = self.chat([{"role": "user", "content": "Réponds uniquement par OK."}])
        return reply["content"].strip()


def resolve_settings(name, config):
    """Return (base_url, api_key, default_model, extra_headers) for a provider."""
    if name not in PROVIDERS:
        raise ProviderError("Unknown provider %r. Known: %s" % (name, ", ".join(sorted(PROVIDERS))))
    spec = PROVIDERS[name]
    settings = config.get("providers", {}).get(name, {})
    base_url = settings.get("base_url") or spec["base_url"]
    if not base_url:
        raise ProviderError("Provider %s needs a base_url: xoncode config set %s base_url URL" % (name, name))
    api_key = settings.get("api_key") or os.environ.get(spec["key_env"], "")
    default_model = settings.get("model") or spec["default_model"]
    return base_url, api_key, default_model, spec["extra_headers"]


def build_provider(name, config, model=None):
    base_url, api_key, default_model, extra = resolve_settings(name, config)
    return OpenAICompatProvider(
        name=name,
        base_url=base_url,
        api_key=api_key,
        model=model or default_model,
        extra_headers=extra,
    )


def missing_key_message(name):
    spec = PROVIDERS[name]
    return "No API key for %s. Run `xoncode setup` or set %s." % (name, spec["key_env"])
