"""FastAPI Modular Monolith entrypoint — Smart Apartment Resident Management System."""

from contextlib import asynccontextmanager
import uuid

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.ai.engine import ai_engine, shadow_ai_engine
from app.api.router import api_router
from app.core.config import settings
from app.db.seed import seed_database
from app.db.session import Base, SessionLocal, engine

OPENAPI_TAGS = [
    {"name": "Authentication", "description": "Đăng nhập, xoay vòng Refresh Token, đăng xuất, đổi mật khẩu và khôi phục tài khoản."},
    {"name": "Users and Access Control", "description": "Thông tin tài khoản hiện tại và danh sách người dùng theo phạm vi quản lý."},
    {"name": "Buildings", "description": "Quản lý tòa nhà và danh sách tầng trong khu chung cư."},
    {"name": "Apartments", "description": "Quản lý căn hộ, diện tích, tình trạng sử dụng và lịch sử cư trú."},
    {"name": "Households", "description": "Quản lý danh sách thành viên hộ gia đình theo căn hộ."},
    {"name": "Residents", "description": "Quản lý hồ sơ cư dân, cập nhật cá nhân và yêu cầu điều chỉnh thông tin."},
    {"name": "Departments", "description": "Quản lý các bộ phận kỹ thuật – vận hành và khối lượng công việc."},
    {"name": "Employees", "description": "Quản lý nhân viên bộ phận và trạng thái sẵn sàng tiếp nhận công việc."},
    {"name": "Incidents", "description": "Tiếp nhận phản ánh tiếng Việt tự nhiên, xem xét điều phối, bình luận, đính kèm ảnh, kiểm tra lại và đánh giá."},
    {"name": "Work Orders", "description": "Quản lý vòng đời lệnh công việc, tiếp nhận, xử lý, điều chuyển bộ phận và hoàn thành."},
    {"name": "Notifications", "description": "Thông báo nội bộ, gửi thông báo toàn tòa / theo tòa nhà / bộ phận và đánh dấu đã đọc."},
    {"name": "Resident Services", "description": "Danh mục và yêu cầu dịch vụ hành chính cư dân (thẻ xe, chuyển đồ, tiện ích)."},
    {"name": "Analytics", "description": "Thống kê vận hành thời gian thực từ cơ sở dữ liệu và xuất báo cáo CSV/Excel."},
    {"name": "Audit Logs", "description": "Nhật ký kiểm toán bất biến cho các thao tác nghiệp vụ trọng yếu."},
    {"name": "System Health", "description": "Kiểm tra trạng thái hoạt động tối giản của dịch vụ và kết nối cơ sở dữ liệu."},
    {"name": "System Diagnostics", "description": "Chẩn đoán kỹ thuật nội bộ (chỉ dành cho vai trò quản trị kỹ thuật admin)."},
]


@asynccontextmanager
async def lifespan(_app: FastAPI):
    # Ensure schema & initial seed exist on startup (idempotent)
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    try:
        seed_database(db)
    finally:
        db.close()

    # Load frozen PhoBERT Multi-task + VnCoreNLP 1.2 ONCE at service startup
    if settings.AI_ENABLED and not ai_engine.ready:
        try:
            ai_engine.load()
        except Exception as exc:
            # Never crash API startup if AI artifact/JVM temporarily unavailable -> safe manual_bql fallback
            ai_engine.load_error = str(exc)

    # Optional Shadow Deployment of Candidate v2 (shares persistent VnCoreNLP JVM, never replaces v1)
    if (
        settings.AI_ENABLED
        and (settings.AI_OPERATION_MODE or "").lower() == "shadow"
        and settings.AI_CANDIDATE_MODEL_DIR
        and settings.AI_CANDIDATE_CALIBRATOR_PATH
        and settings.AI_CANDIDATE_POLICY_PATH
        and not shadow_ai_engine.ready
    ):
        try:
            shadow_ai_engine.load(
                model_dir_override=settings.AI_CANDIDATE_MODEL_DIR,
                calibrator_path_override=settings.AI_CANDIDATE_CALIBRATOR_PATH,
                policy_path_override=settings.AI_CANDIDATE_POLICY_PATH,
                version_tag_override=settings.AI_CANDIDATE_VERSION_TAG,
                shared_segmenter=ai_engine.segmenter,
                skip_v1_manifest_check=True,
            )
        except Exception as exc:
            shadow_ai_engine.load_error = str(exc)
    yield
    shadow_ai_engine.ready = False
    ai_engine.shutdown()


def create_app() -> FastAPI:
    app = FastAPI(
        title=settings.APP_NAME,
        version="2.0.0",
        description=(
            "Smart Residence REST API — Hệ thống quản lý vận hành chung cư, cư dân, căn hộ, "
            "tiếp nhận và điều phối phản ánh theo thời gian thực. Toàn bộ đường dẫn công khai "
            "sử dụng chuẩn `/api/...` (không sử dụng tiền tố `/v1`)."
        ),
        openapi_tags=OPENAPI_TAGS,
        openapi_url="/openapi.json",
        docs_url="/docs",
        redoc_url="/redoc",
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type", "Idempotency-Key", "X-Request-ID"],
        expose_headers=["X-Request-ID"],
    )

    @app.middleware("http")
    async def security_headers_middleware(request: Request, call_next):
        req_id = (request.headers.get("X-Request-ID") or "").strip()[:64] or uuid.uuid4().hex[:16]
        request.state.request_id = req_id
        response = await call_next(request)
        response.headers["X-Request-ID"] = req_id
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        if request.url.scheme == "https" or request.headers.get("X-Forwarded-Proto", "").lower() == "https":
            response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
        return response

    @app.exception_handler(Exception)
    async def unhandled_exception_handler(_request: Request, _exc: Exception):
        return JSONResponse(status_code=500, content={"detail": "Lỗi hệ thống nội bộ. Vui lòng thử lại sau."})

    app.include_router(api_router, prefix=settings.API_PREFIX)

    return app


app = create_app()
