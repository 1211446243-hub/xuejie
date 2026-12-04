from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")


@dataclass(frozen=True)
class Settings:
    secret_key: str
    platform_api_key: str
    platform_base_url: str
    platform_model: str
    database_path: Path
    host: str
    port: int
    skill_path: Path
    web_dist: Path

    def platform_status(self) -> tuple[bool, str]:
        missing: list[str] = []
        if not self.platform_api_key:
            missing.append("XUEJIE_PLATFORM_API_KEY")
        if not self.platform_base_url:
            missing.append("XUEJIE_PLATFORM_BASE_URL")
        if not self.platform_model:
            missing.append("XUEJIE_PLATFORM_MODEL")
        if missing:
            names = "、".join(missing)
            return False, f"尚未配置本机平台接口（缺少 {names}），不能完成模拟开通。"
        return True, ""


def get_settings(database_path: Path | None = None) -> Settings:
    secret = os.environ.get("XUEJIE_SECRET_KEY", "").strip()
    if not secret:
        raise RuntimeError(
            "未设置 XUEJIE_SECRET_KEY。请把 .env.example 复制为 .env，并填入随机字符串。"
            '可运行：python -c "import secrets; print(secrets.token_urlsafe(32))"'
        )
    if len(secret) < 16:
        raise RuntimeError("XUEJIE_SECRET_KEY 过短，请使用至少 16 位的随机字符串。")
    raw_db = database_path or os.environ.get("XUEJIE_DATABASE_PATH", "").strip()
    path = Path(raw_db) if raw_db else ROOT / "data" / "xuejie.db"
    if not path.is_absolute():
        path = ROOT / path
    return Settings(
        secret_key=secret,
        platform_api_key=os.environ.get("XUEJIE_PLATFORM_API_KEY", "").strip(),
        platform_base_url=os.environ.get("XUEJIE_PLATFORM_BASE_URL", "").strip(),
        platform_model=os.environ.get("XUEJIE_PLATFORM_MODEL", "").strip(),
        database_path=path,
        host=os.environ.get("XUEJIE_HOST", "127.0.0.1").strip() or "127.0.0.1",
        port=int(os.environ.get("XUEJIE_PORT", "8000")),
        skill_path=ROOT / "skills" / "question_gen.md",
        web_dist=ROOT / "web" / "dist",
    )
