"""Build the aops API app (`aops serve`)."""

from pathlib import Path

from fastapi import Depends, FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException

from .. import __version__
from . import auth
from .api import admin, agents, batches, browse, evaluations, lifecycle, meta, monitor, ops, projects, registry, sessions
from ..dbx.service import ServiceError
from .common import NotImplementedYet, Problem, bearer

PREFIX = "/api/v1"
WEB = Path(__file__).resolve().parent / "web"
WEB_NEXT = Path(__file__).resolve().parent / "web-next"  # the console built from console/ (React + Databricks design system)

DESCRIPTION = """\
aops의 dbx 기능을 HTTP로 엽니다. console 화면, 조직의 외부 포털, Omnigent 탭, Genie Code 스킬, CLI가 모두 이 API를 씁니다.
각 요청 설명의 **CLI**는 같은 일을 하는 명령입니다. 전체 대응표는 `GET /api/v1/meta/commands`에 있습니다.

- **인증:** Databricks OAuth 토큰을 `Authorization: Bearer`로 보냅니다 (사람 U2M, 서비스 M2M).
- **오류:** 2xx가 아니면 `Problem`(RFC 9457). 화면은 `code`로 분기합니다.
- **목록:** `Page`. `next_cursor`를 다음 요청의 `cursor`로 넘깁니다.
- **오래 걸리는 일:** 평가는 `202` + 상태, 진행은 `GET …/evaluations/{id}/progress`(폴링). SSE `…/events`는 설계(501).
- **실행 스트림:** AG-UI 이벤트(`threadId`=세션, `runId`=턴). aops 정보는 `CUSTOM` 이벤트.
- **지금 상태:** 형식만 정해졌고 기능은 `501`을 돌려줍니다.
"""

TAGS = [
    {"name": "프로젝트", "description": "`aops project`: 조직용 에이전트를 묶는 프로젝트, 참여자, 보관, 정책 지정"},
    {"name": "에이전트", "description": "`aops init` · `add`·`remove` · `configure`, 설정 스위치"},
    {"name": "세션·실행", "description": '`aops run "<질문>"` · `aops session`: 하네스를 바꿔도 이어지는 세션'},
    {"name": "비교 실행", "description": "`aops run <질문 파일>`: 질문 × 구성 × 반복"},
    {"name": "평가·메모리", "description": "`aops evaluate` · `aops memory`"},
    {"name": "검증·등록·배포", "description": "`aops validate` · `register` · `deploy` · `promote`, 심사·승인"},
    {"name": "레지스트리", "description": "에이전트·버전·검증·배포·운영 기록 (console 레지스트리 화면)"},
    {"name": "모니터링", "description": "`aops monitor`: 사용량·예산·비용·운영 중인 에이전트"},
    {"name": "점검·하네스", "description": "`aops doctor` · `aops harness`"},
    {"name": "관리자", "description": "`aops admin setup` · `aops admin policy`, 단가표"},
    {"name": "서버", "description": "상태·버전·내 계정·명령 대응표"},
]

def problem(status: int, code: str, title: str, detail: str | None = None, command: str | None = None,
            data: dict | None = None) -> JSONResponse:
    body = Problem(title=title, status=status, code=code, detail=detail, command=command, data=data)
    return JSONResponse(body.model_dump(), status_code=status, media_type="application/problem+json")


def create_app(*, edition: str = "dbx", cors_origins: list[str] | None = None) -> FastAPI:
    app = FastAPI(
        title="aops API",
        version=__version__,
        description=DESCRIPTION,
        openapi_tags=TAGS,
        openapi_url=f"{PREFIX}/openapi.json",
        docs_url=f"{PREFIX}/docs",
        redoc_url=f"{PREFIX}/redoc",
    )
    app.state.edition = edition
    # Outside Databricks Apps the server logs people in itself when an OAuth app is configured (server/auth.py)
    app.state.oauth = auth.OAuth.from_env()
    if app.state.oauth is not None:
        app.include_router(auth.router)
        app.middleware("http")(auth.middleware)
    secured = [Depends(bearer)]
    for module in (projects, agents, browse, sessions, batches, evaluations, lifecycle, registry, monitor, ops, admin):
        app.include_router(module.router, prefix=PREFIX, dependencies=secured)
    app.include_router(meta.router, prefix=PREFIX)

    if cors_origins:
        app.add_middleware(CORSMiddleware, allow_origins=cors_origins, allow_methods=["*"], allow_headers=["*"])

    @app.exception_handler(NotImplementedYet)
    async def not_implemented(_: Request, exc: NotImplementedYet) -> JSONResponse:
        what = f"`{exc.command}`에 해당하는 API" if exc.command else "이 API"
        return problem(501, "not_implemented", "아직 구현되지 않았습니다", f"{what}는 형식만 정해졌습니다.", exc.command)

    @app.exception_handler(ServiceError)
    async def service_error(_: Request, exc: ServiceError) -> JSONResponse:
        return problem(exc.status, exc.code, exc.message, command=exc.command, data=getattr(exc, "data", None))

    @app.exception_handler(HTTPException)
    async def http_error(_: Request, exc: HTTPException) -> JSONResponse:
        return problem(exc.status_code, f"http_{exc.status_code}", str(exc.detail))

    # The console: every CLI command of the dbx edition as a screen, on this same API.
    app.add_middleware(GZipMiddleware, minimum_size=2048)  # the console script is large; it goes compressed
    app.mount("/web", StaticFiles(directory=WEB), name="web")

    page = (WEB / "index.html").read_text(encoding="utf-8")
    page = page.replace("/web/app.js", f"/web/app.js?v={__version__}").replace("/web/style.css", f"/web/style.css?v={__version__}")

    @app.get("/", include_in_schema=False)
    def root() -> HTMLResponse:
        return HTMLResponse(page, headers={"Cache-Control": "no-cache"})  # assets carry the version, so a new server is never stale

    if (WEB_NEXT / "index.html").is_file():
        app.mount("/web-next", StaticFiles(directory=WEB_NEXT), name="web-next")
        next_page = (WEB_NEXT / "index.html").read_text(encoding="utf-8")
        next_page = next_page.replace("/web-next/app.js", f"/web-next/app.js?v={__version__}").replace(
            "/web-next/style.css", f"/web-next/style.css?v={__version__}")

        @app.get("/next", include_in_schema=False)
        def next_root() -> HTMLResponse:
            return HTMLResponse(next_page, headers={"Cache-Control": "no-cache"})

    return app
