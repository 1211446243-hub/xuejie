from __future__ import annotations

import json
import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse

from xuejie.auth.router import router as auth_router
from xuejie.billing.router import router as billing_router
from xuejie.branding import APP_NAME, AUTHOR, AUTHOR_NAME
from xuejie.config import Settings, get_settings
from sqlalchemy.orm import sessionmaker
from xuejie.database import ensure_schema, make_engine
from xuejie.papers.router import router as papers_router
from xuejie.practice.router import router as practice_router
from xuejie.redact import RedactFilter
from xuejie.settings.router import router as settings_router

logger = logging.getLogger("xuejie")

DEV_HINT = """<!doctype html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8" />
  <title>学阶</title>
  <style>
    body { font-family: "Segoe UI", sans-serif; margin: 48px auto; max-width: 640px; line-height: 1.6; color: #241c15; }
    code, pre { font-family: Consolas, monospace; background: #f6f1e7; }
    pre { padding: 12px 16px; }
  </style>
</head>
<body>
  <h1>学阶后端已启动</h1>
  <p>开发时请另开一个终端，在 web 目录安装并启动前端，然后打开 <a href="http://127.0.0.1:5173">http://127.0.0.1:5173</a>。</p>
  <pre>cd web
npm install
npm run dev</pre>
  <p>若要由这个地址直接打开页面，请先在 web 目录执行 npm run build，再重新启动本服务。</p>
</body>
</html>
"""


class UTF8JSONResponse(JSONResponse):
    def render(self, content) -> bytes:
        return json.dumps(content, ensure_ascii=False, separators=(",", ":")).encode("utf-8")


def _safe_file(dist: Path, relative: str) -> Path | None:
    if not relative or relative.endswith("/"):
        return None
    root = dist.resolve()
    candidate = (dist / relative).resolve()
    try:
        candidate.relative_to(root)
    except ValueError:
        return None
    if candidate.is_file():
        return candidate
    return None


def _attach_frontend(app: FastAPI, dist: Path) -> None:
    index = dist / "index.html"
    if not index.is_file():

        @app.get("/", include_in_schema=False)
        def frontend_missing():
            return HTMLResponse(DEV_HINT)

        return

    @app.get("/", include_in_schema=False)
    def frontend_index():
        return FileResponse(index)

    @app.get("/{full_path:path}", include_in_schema=False)
    def frontend(full_path: str):
        if full_path == "api" or full_path.startswith("api/"):
            raise HTTPException(status_code=404, detail="未找到接口")
        target = _safe_file(dist, full_path)
        if target is not None:
            return FileResponse(target)
        return FileResponse(index)


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    if not settings.skill_path.is_file():
        raise RuntimeError("缺少 skills/question_gen.md")
    for name in ("paper_gen.md", "question_replace.md", "exam_type_suggest.md"):
        if not (settings.skill_path.parent / name).is_file():
            raise RuntimeError(f"缺少 skills/{name}")
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    root_logger = logging.getLogger()
    if not any(isinstance(item, RedactFilter) for item in root_logger.filters):
        root_logger.addFilter(RedactFilter())

    engine = make_engine(settings.database_path)
    ensure_schema(engine)
    session_factory = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        logger.info("ready name=%s host=%s port=%s", APP_NAME, settings.host, settings.port)
        yield

    app = FastAPI(title=APP_NAME, default_response_class=UTF8JSONResponse, lifespan=lifespan)
    app.state.settings = settings
    app.state.engine = engine
    app.state.session_factory = session_factory

    @app.middleware("http")
    async def cache_middleware(request: Request, call_next):
        response = await call_next(request)
        if request.url.path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store"
        elif "text/html" in response.headers.get("content-type", ""):
            response.headers["Cache-Control"] = "no-cache"
        return response

    @app.exception_handler(HTTPException)
    async def handle_http(_request: Request, exc: HTTPException):
        response = UTF8JSONResponse(status_code=exc.status_code, content={"detail": exc.detail})
        if exc.headers:
            response.headers.update(exc.headers)
        return response

    @app.exception_handler(RequestValidationError)
    async def handle_validation(_request: Request, _exc: RequestValidationError):
        return UTF8JSONResponse(status_code=422, content={"detail": "提交的内容格式不正确，请检查表单。"})

    @app.exception_handler(Exception)
    async def handle_unexpected(request: Request, exc: Exception):
        logger.exception("unhandled path=%s", request.url.path)
        return UTF8JSONResponse(status_code=500, content={"detail": "服务器内部出错，请稍后重试。"})

    @app.get("/api/meta")
    def meta():
        return {"name": APP_NAME, "author": AUTHOR, "author_name": AUTHOR_NAME}

    @app.get("/api/health")
    def health():
        return {"ok": True, "name": APP_NAME}

    app.include_router(auth_router)
    app.include_router(settings_router)
    app.include_router(billing_router)
    app.include_router(practice_router)
    app.include_router(papers_router)
    _attach_frontend(app, settings.web_dist)
    return app
