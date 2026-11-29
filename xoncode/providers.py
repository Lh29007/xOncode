"""Model providers.

Both OpenRouter and Hugging Face Inference Providers expose an
OpenAI-compatible ``/chat/completions`` endpoint with tool calling, so a
single client handles both. Only the standard library is used so the package
installs and runs on Termux (Android, armv7) without compiling anything.
"""

import json
import os
import time
import urllib.error
import urllib.request


class ProviderError(Exception):
    """Raised when a provider call fails in a way the user should see."""


# Known providers. ``base_url`` can be overridden per provider in the config,
# which is also how the smoke tests point the client at a local server.
PROVIDERS = {
    "openrouter": {
        "base_url": "https://openrouter.ai/api/v1",
        "key_env": "OPENROUTER_API_KEY",
        "default_model": "openai/gpt-oss-120b",
        "extra_headers": {
            "HTTP-Referer": "https://github.com/xoncode",
            "X-Title": "xOncode",
        },
    },
    "huggingface": {
        "base_url": "https://router.huggingface.co/v1",
        "key_env": "HF_TOKEN",
        "default_model": "Qwen/Qwen2.5-Coder-32B-Instruct",
        "extra_headers": {},
    },
}


class OpenAICompatProvider:
    """Minimal client for an OpenAI-compatible chat completions API."""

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

    def _post(self, payload):
        url = self.base_url + "/chat/completions"
        data = json.dumps(payload).encode("utf-8")
        last_error = None
        for attempt in range(self.retries + 1):
            request = urllib.request.Request(url, data=data, headers=self._headers(), method="POST")
            try:
                with urllib.request.urlopen(request, timeout=self.timeout) as response:
                    body = response.read().decode("utf-8")
                return json.loads(body)
            except urllib.error.HTTPError as exc:
                detail = exc.read().decode("utf-8", "replace")[:500]
                last_error = ProviderError("HTTP %d from %s: %s" % (exc.code, self.name, detail))
                # Retry only on rate limits and server errors.
                if exc.code not in (429, 500, 502, 503, 504):
                    raise last_error
            except (urllib.error.URLError, TimeoutError, OSError) as exc:
                last_error = ProviderError("Network error talking to %s: %s" % (self.name, exc))
            except json.JSONDecodeError as exc:
                last_error = ProviderError("Invalid JSON from %s: %s" % (self.name, exc))
                raise last_error
            if attempt < self.retries:
                time.sleep(min(2 ** attempt, 8))
        raise last_error

    def chat(self, messages, tools=None):
        """Send the conversation and return the assistant message dict.

        The returned dict has ``role``, ``content`` (str or None) and, when the
        model wants to use tools, ``tool_calls`` in the OpenAI format.
        """
        payload = {"model": self.model, "messages": messages}
        if tools:
            payload["tools"] = tools
            payload["tool_choice"] = "auto"
        result = self._post(payload)
        try:
            message = result["choices"][0]["message"]
        except (KeyError, IndexError, TypeError):
            raise ProviderError("Unexpected response from %s: %s" % (self.name, str(result)[:300]))
        return {
            "role": "assistant",
            "content": message.get("content"),
            "tool_calls": message.get("tool_calls") or [],
        }


def build_provider(name, config, model=None):
    """Create a provider from the built-in table plus the user's config."""
    if name not in PROVIDERS:
        raise ProviderError("Unknown provider %r. Known: %s" % (name, ", ".join(sorted(PROVIDERS))))
    spec = PROVIDERS[name]
    settings = config.get("providers", {}).get(name, {})
    api_key = settings.get("api_key") or os.environ.get(spec["key_env"], "")
    base_url = settings.get("base_url") or spec["base_url"]
    chosen_model = model or settings.get("model") or spec["default_model"]
    return OpenAICompatProvider(
        name=name,
        base_url=base_url,
        api_key=api_key,
        model=chosen_model,
        extra_headers=spec["extra_headers"],
    )
