from __future__ import annotations

import logging
from dataclasses import dataclass

import httpx
from cryptography.fernet import InvalidToken
from sqlalchemy.orm import Session

from xuejie.config import Settings
from xuejie.models import Credential
from xuejie.quota.service import QuotaError, consume, get_remaining
from xuejie.redact import scrub
from xuejie.security import decrypt_secret

logger = logging.getLogger("xuejie.model_proxy")


class ChannelError(Exception):
    def __init__(self, message: str, status: int = 403):
        self.message = message
        self.status = status


class ModelError(Exception):
    def __init__(self, message: str):
        self.message = message


@dataclass
class Channel:
    base_url: str
    api_key: str
    model: str
    source: str
    provider: str


@dataclass
class ModelCall:
    text: str
    source: str
    user_id: int
    charged: bool = False

    def charge(self, db: Session) -> None:
        if self.source != "platform" or self.charged:
            return
        try:
            consume(db, self.user_id)
            self.charged = True
        except QuotaError:
            logger.info("platform quota already empty user=%s", self.user_id)


def chat_url(base_url: str) -> str:
    base = base_url.strip().rstrip("/")
    if base.endswith("/chat/completions"):
        return base
    if base.endswith("/v1"):
        return base + "/chat/completions"
    return base + "/v1/chat/completions"


def resolve_channel(db: Session, settings: Settings, user_id: int) -> Channel:
    credential = db.get(Credential, user_id)
    if credential and credential.secret_encrypted:
        try:
            api_key = decrypt_secret(credential.secret_encrypted, settings.secret_key).strip()
        except InvalidToken as exc:
            raise ChannelError("已保存的密钥无法读取。请在设置中重新保存。如果更换过加密主密钥，旧密钥会失效。") from exc
        if api_key:
            return Channel(
                base_url=credential.base_url,
                api_key=api_key,
                model=credential.model,
                source="user",
                provider=credential.provider,
            )
    ready, _message = settings.platform_status()
    remaining = get_remaining(db, user_id)
    if ready and remaining > 0:
        return Channel(
            base_url=settings.platform_base_url,
            api_key=settings.platform_api_key,
            model=settings.platform_model,
            source="platform",
            provider="platform",
        )
    if ready and remaining <= 0:
        raise ChannelError("模拟额度已用完。请在设置中填写自己的密钥，或在商店再次模拟购买。")
    raise ChannelError("还不能出题。请到设置填写自己的接口密钥，或到商店了解额度方案。")


def _provider_message(response: httpx.Response) -> str:
    try:
        data = response.json()
    except Exception:
        return ""
    if not isinstance(data, dict):
        return ""
    error = data.get("error")
    if isinstance(error, dict):
        return str(error.get("message") or "")
    if isinstance(error, str):
        return error
    if isinstance(data.get("message"), str):
        return data["message"]
    return ""


def _message_text(data: dict) -> str:
    choices = data.get("choices")
    if not isinstance(choices, list) or not choices or not isinstance(choices[0], dict):
        raise ModelError("模型没有返回内容。")
    message = choices[0].get("message")
    if not isinstance(message, dict):
        raise ModelError("模型没有返回内容。")
    content = message.get("content")
    if isinstance(content, str) and content.strip():
        return content
    if isinstance(content, list):
        parts: list[str] = []
        for part in content:
            if isinstance(part, str):
                parts.append(part)
            elif isinstance(part, dict):
                parts.append(str(part.get("text") or ""))
        text = "".join(parts).strip()
        if text:
            return text
    raise ModelError("模型没有返回正文。请确认模型名是否支持对话补全。")


async def request_completion(
    base_url: str,
    api_key: str,
    model: str,
    messages: list[dict],
    *,
    purpose: str,
    temperature: float,
    max_tokens: int,
    timeout: float,
) -> str:
    url = chat_url(base_url)
    payload = {
        "model": model,
        "messages": messages,
        "temperature": temperature,
        "max_tokens": max_tokens,
        "stream": False,
    }
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
    }
    logger.info("model request purpose=%s model=%s", purpose, model)
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(timeout, connect=15.0)) as client:
            response = await client.post(url, headers=headers, json=payload)
    except httpx.TimeoutException as exc:
        logger.info("model timeout purpose=%s model=%s", purpose, model)
        raise ModelError("连接模型超时，请稍后重试。") from exc
    except httpx.HTTPError as exc:
        logger.info("model connection failure purpose=%s model=%s", purpose, model)
        raise ModelError("无法连接到模型接口，请检查 Base URL 和网络。") from exc
    logger.info("model response purpose=%s model=%s status=%s", purpose, model, response.status_code)
    if response.status_code in {401, 403}:
        raise ModelError("密钥被拒绝或没有权限。请检查密钥、接口地址和模型名。")
    if response.status_code == 404:
        raise ModelError("接口地址或模型不存在。请检查 Base URL 和模型名。")
    if response.status_code == 429:
        raise ModelError("请求过于频繁，或接口额度受限。请稍后再试。")
    if response.status_code == 402:
        raise ModelError("接口额度不足。请检查账号余额，或改用其他密钥。")
    if response.status_code >= 400:
        detail = scrub(_provider_message(response))
        if detail:
            raise ModelError(f"接口拒绝了这次请求：{detail}")
        raise ModelError(f"接口返回错误（HTTP {response.status_code}）。请检查地址、模型名和密钥。")
    try:
        data = response.json()
    except Exception as exc:
        raise ModelError("接口返回的内容无法解析。") from exc
    if not isinstance(data, dict):
        raise ModelError("接口返回的内容无法解析。")
    return _message_text(data)


async def call_model(
    db: Session,
    settings: Settings,
    user_id: int,
    messages: list[dict],
    *,
    purpose: str,
    temperature: float,
    max_tokens: int,
    timeout: float,
) -> ModelCall:
    channel = resolve_channel(db, settings, user_id)
    source = channel.source
    base_url = channel.base_url
    api_key = channel.api_key
    model = channel.model
    db.commit()
    text = await request_completion(
        base_url,
        api_key,
        model,
        messages,
        purpose=purpose,
        temperature=temperature,
        max_tokens=max_tokens,
        timeout=timeout,
    )
    return ModelCall(text=text, source=source, user_id=user_id)
