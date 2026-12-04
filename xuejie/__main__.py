from xuejie.config import get_settings


def main() -> None:
    try:
        settings = get_settings()
    except RuntimeError as exc:
        raise SystemExit(str(exc)) from exc
    import uvicorn

    uvicorn.run("xuejie.main:create_app", factory=True, host=settings.host, port=settings.port)


if __name__ == "__main__":
    main()
