"""Admin-managed API keys. These are API connections, not CLI subscription logins."""

import base64
import hashlib
import json
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from cryptography.fernet import Fernet

from .config import APP_SECRET
from .db import IntegrationCredential, SessionLocal


PROVIDERS = {
    "openai": {"name": "OpenAI API", "model": "gpt-6-astra", "docs": "https://platform.openai.com/api-keys"},
    "anthropic": {"name": "Anthropic API", "model": "claude-sonnet-4-6", "docs": "https://console.anthropic.com/settings/keys"},
}


def cipher() -> Fernet:
    return Fernet(base64.urlsafe_b64encode(hashlib.sha256(APP_SECRET.encode()).digest()))


def request_json(url: str, headers: dict[str, str], payload: dict | None = None) -> dict:
    body = json.dumps(payload).encode() if payload is not None else None
    req = Request(url, data=body, headers=headers, method="POST" if body is not None else "GET")
    try:
        with urlopen(req, timeout=25) as response:
            return json.load(response)
    except HTTPError as exc:
        raise ValueError(f"Provider rejected the request (HTTP {exc.code})") from None
    except (URLError, TimeoutError, json.JSONDecodeError):
        raise ValueError("Provider connection failed") from None


def headers(provider: str, key: str) -> dict[str, str]:
    if provider == "openai":
        return {"Authorization": f"Bearer {key}", "Content-Type": "application/json"}
    return {"x-api-key": key, "anthropic-version": "2023-06-01", "Content-Type": "application/json"}


def verify_key(provider: str, key: str) -> None:
    url = "https://api.openai.com/v1/models" if provider == "openai" else "https://api.anthropic.com/v1/models?limit=1"
    request_json(url, headers(provider, key))


def connect(provider: str, key: str) -> None:
    if provider not in PROVIDERS or not key.strip() or len(key) > 500:
        raise ValueError("Invalid provider or API key")
    verify_key(provider, key.strip())
    encrypted = cipher().encrypt(key.strip().encode()).decode()
    with SessionLocal.begin() as session:
        credential = session.get(IntegrationCredential, provider)
        if credential:
            credential.encrypted_key = encrypted
        else:
            session.add(IntegrationCredential(provider=provider, encrypted_key=encrypted))


def status() -> list[dict]:
    with SessionLocal() as session:
        configured = {c.provider: c for c in session.query(IntegrationCredential).all()}
    return [{"id": key, **value, "connected": key in configured, "mode": "API key"} for key, value in PROVIDERS.items()]


def ask(provider: str, prompt: str) -> dict:
    if provider not in PROVIDERS:
        raise ValueError("Unknown provider")
    with SessionLocal() as session:
        credential = session.get(IntegrationCredential, provider)
        if not credential:
            raise ValueError("Connect an API key first")
        key = cipher().decrypt(credential.encrypted_key.encode()).decode()
    model = PROVIDERS[provider]["model"]
    if provider == "openai":
        data = request_json("https://api.openai.com/v1/responses", headers(provider, key), {"model": model, "input": prompt, "max_output_tokens": 500})
        answer = "\n".join(part.get("text", "") for item in data.get("output", []) for part in item.get("content", []) if part.get("type") == "output_text")
    else:
        data = request_json("https://api.anthropic.com/v1/messages", headers(provider, key), {"model": model, "max_tokens": 500, "messages": [{"role": "user", "content": prompt}]})
        answer = "\n".join(part.get("text", "") for part in data.get("content", []) if part.get("type") == "text")
    return {"provider": provider, "model": model, "answer": answer}
