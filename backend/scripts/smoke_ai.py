"""Free AI-provider smoke check (issue #8): keys valid + required models visible.

Calls only GET /v1/models on Anthropic and OpenAI. Those list endpoints are free, so this
script never spends credit. Usage: uv run python scripts/smoke_ai.py
"""

import sys

import httpx

from crowdcomic.settings import get_settings

REQUIRED = {
    "anthropic": ["claude-haiku-5-5", "claude-sonnet-5-5"],
    "openai": ["omni-moderation-latest", "text-embedding-3-small", "gpt-image-2"],
}


def list_models(provider: str, key: str) -> set[str]:
    if provider == "anthropic":
        url, headers = (
            "https://api.anthropic.com/v1/models?limit=1000",
            {"x-api-key": key, "anthropic-version": "2023-06-01"},
        )
    else:
        url, headers = "https://api.openai.com/v1/models", {"Authorization": f"Bearer {key}"}
    res = httpx.get(url, headers=headers, timeout=20)
    if res.status_code != 200:
        raise RuntimeError(f"HTTP {res.status_code}")
    return {m["id"] for m in res.json()["data"]}


def main() -> int:
    settings = get_settings()
    keys = {"anthropic": settings.anthropic_api_key, "openai": settings.openai_api_key}
    ok = True
    for provider, required in REQUIRED.items():
        key = keys[provider]
        if key is None or not key.get_secret_value():
            print(f"[skip] {provider}: no API key set")
            ok = False
            continue
        try:
            available = list_models(provider, key.get_secret_value())
        except (httpx.HTTPError, RuntimeError) as exc:
            print(f"[fail] {provider}: {type(exc).__name__}: {exc}")
            ok = False
            continue
        for model in required:
            # Anthropic lists dated snapshots too; accept an alias or any snapshot of it.
            found = model in available or any(m.startswith(f"{model}-") for m in available)
            print(f"[{'ok' if found else 'missing'}] {provider}: {model}")
            ok &= found
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
