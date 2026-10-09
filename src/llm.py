import time

import requests


class GLM:
    """Minimal BigModel (GLM) OpenAI-compatible client with one retry."""

    def __init__(self, api_cfg):
        self.base = api_cfg["base_url"].rstrip("/")
        self.key = api_cfg["api_key"]
        self.max_tokens = api_cfg.get("max_tokens", 4096)
        self.timeout = api_cfg.get("timeout", 120)

    def chat(self, model, temperature, messages, max_tokens=None, thinking="disabled"):
        # glm-4.5 family defaults to thinking mode: ~10s+ and burns tokens before any visible
        # output; real-time pipeline always sends this switch explicitly.
        payload = {
            "model": model,
            "temperature": temperature,
            "max_tokens": max_tokens or self.max_tokens,
            "messages": messages,
            "thinking": {"type": thinking},
        }
        last = None
        for attempt, delay in enumerate([0, 3, 10, 25, 50, 50]):
            if delay:
                time.sleep(delay)
            try:
                t0 = time.time()
                r = requests.post(
                    f"{self.base}/chat/completions",
                    headers={"Authorization": f"Bearer {self.key}"},
                    json=payload, timeout=self.timeout,
                )
                if r.status_code == 429:
                    last = RuntimeError("429 rate limited")
                    continue
                r.raise_for_status()
                data = r.json()
                return {
                    "text": data["choices"][0]["message"]["content"].strip(),
                    "seconds": round(time.time() - t0, 2),
                    "usage": data.get("usage", {}),
                }
            except Exception as e:  # noqa: BLE001
                last = e
        raise RuntimeError(f"GLM chat failed: {last}")
