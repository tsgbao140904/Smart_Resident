"""Application configuration via environment variables (pydantic-settings).

All runtime paths are resolved portably from PROJECT_ROOT (`smart-residence/`),
relative paths, or explicit environment variables — NEVER hardcoded personal machine paths.
"""

from pathlib import Path
from typing import List

from pydantic_settings import BaseSettings, SettingsConfigDict


BACKEND_ROOT = Path(__file__).resolve().parents[2]
PROJECT_ROOT = BACKEND_ROOT.parent  # smart-residence/
WORKSPACE_ROOT = PROJECT_ROOT.parent  # Optional sibling academic workspace if present


def _resolve_existing(candidates: List[Path], fallback: Path) -> str:
    for c in candidates:
        if c.exists():
            return str(c)
    return str(fallback)


_DEFAULT_MODEL_DIR = _resolve_existing(
    [
        PROJECT_ROOT / "ml" / "artifacts" / "phobert_final",
        WORKSPACE_ROOT / "04_mo_hinh_hoc_sau" / "phobert" / "artifacts" / "phobert_final",
    ],
    PROJECT_ROOT / "ml" / "artifacts" / "phobert_final",
)
_DEFAULT_MANIFEST = _resolve_existing(
    [
        PROJECT_ROOT / "ml" / "manifests" / "dataset_manifest.json",
        WORKSPACE_ROOT / "02_du_lieu_nghien_cuu" / "dataset_final" / "manifest.json",
    ],
    PROJECT_ROOT / "ml" / "manifests" / "dataset_manifest.json",
)
_DEFAULT_VNCORENLP = _resolve_existing(
    [
        PROJECT_ROOT / "ml" / "artifacts" / "vncorenlp" / "VnCoreNLP-1.2.jar",
    ],
    PROJECT_ROOT / "ml" / "artifacts" / "vncorenlp" / "VnCoreNLP-1.2.jar",
)


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(str(PROJECT_ROOT / ".env"), str(BACKEND_ROOT / ".env")),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    APP_NAME: str = "Smart Residence API"
    APP_ENV: str = "development"
    API_PREFIX: str = "/api"

    DATABASE_URL: str = "postgresql+psycopg://sr_app:CHANGE_ME@127.0.0.1:5432/smart_residence"
    MIGRATION_DATABASE_URL: str = ""
    STAGING_DATABASE_URL: str = ""
    TEST_DATABASE_URL: str = ""
    TEST_APP_DATABASE_URL: str = ""
    PG_BIN_DIR: str = ""
    DB_POOL_SIZE: int = 10
    DB_MAX_OVERFLOW: int = 10
    DB_POOL_TIMEOUT: int = 30
    DB_POOL_RECYCLE: int = 1800
    DB_STATEMENT_TIMEOUT_MS: int = 15000
    EXPECTED_ALEMBIC_REVISION: str = "0003_optimize_indexes"

    JWT_SECRET_KEY: str = "dev-only-change-in-production-min-32-chars-secret-key-2026"
    JWT_ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 30
    REFRESH_TOKEN_EXPIRE_DAYS: int = 7

    CORS_ORIGINS: str = (
        "http://localhost:5173,http://127.0.0.1:5173,"
        "http://localhost:8081,http://127.0.0.1:8081,http://localhost:19006"
    )

    RATE_LIMIT_ENABLED: bool = True
    RATE_LIMIT_AUTH_PER_MIN: int = 30
    RATE_LIMIT_INCIDENT_PER_MIN: int = 60

    UPLOAD_DIR: str = str(BACKEND_ROOT / "data" / "uploads")
    MAX_UPLOAD_MB: int = 5

    # Official locked AI artifacts (configurable via .env; portable defaults)
    DATASET_MANIFEST_PATH: str = _DEFAULT_MANIFEST
    AI_MODEL_DIR: str = _DEFAULT_MODEL_DIR
    AI_CALIBRATOR_PATH: str = str(Path(_DEFAULT_MODEL_DIR) / "calibrator_phobert_final.json")
    AI_POLICY_PATH: str = str(Path(_DEFAULT_MODEL_DIR) / "routing_policy_phobert_final.json")
    VNCORENLP_JAR_PATH: str = _DEFAULT_VNCORENLP
    AI_DEVICE: str = "auto"  # auto | cuda | cpu
    AI_MAX_LENGTH: int = 128
    AI_ENABLED: bool = True

    AI_OPERATION_MODE: str = "active"  # active | advisory | shadow
    AI_CANDIDATE_MODEL_DIR: str = ""
    AI_CANDIDATE_CALIBRATOR_PATH: str = ""
    AI_CANDIDATE_POLICY_PATH: str = ""
    AI_CANDIDATE_VERSION_TAG: str = "phobert-final-candidate"

    def resolve_path(self, raw_path: str) -> Path:
        p = Path(raw_path)
        if not p.is_absolute():
            cand = (PROJECT_ROOT / p).resolve()
            if cand.exists():
                return cand
            return (BACKEND_ROOT / p).resolve()
        return p

    @property
    def cors_origin_list(self) -> List[str]:
        return [o.strip() for o in self.CORS_ORIGINS.split(",") if o.strip()]

    @property
    def upload_path(self) -> Path:
        p = self.resolve_path(self.UPLOAD_DIR)
        p.mkdir(parents=True, exist_ok=True)
        return p


settings = Settings()
