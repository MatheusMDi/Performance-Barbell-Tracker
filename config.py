"""
bartrack/config.py
Configurações globais da aplicação. Todos os valores têm defaults seguros.
"""

import os
from pathlib import Path

# ── Diretórios ────────────────────────────────────────────────────────────────

BASE_DIR: Path = Path(__file__).parent
DATA_DIR: Path = BASE_DIR / "data"
SESSIONS_DIR: Path = DATA_DIR / "sessions"
TRASH_DIR: Path = DATA_DIR / "trash"
UPLOADS_DIR: Path = DATA_DIR / "uploads"

# Garante que os diretórios existem
for _d in (SESSIONS_DIR, TRASH_DIR, UPLOADS_DIR):
    _d.mkdir(parents=True, exist_ok=True)

# ── Flask ─────────────────────────────────────────────────────────────────────

FLASK_DEBUG: bool = os.environ.get("FLASK_DEBUG", "0") == "1"
FLASK_HOST: str = os.environ.get("FLASK_HOST", "127.0.0.1")
FLASK_PORT: int = int(os.environ.get("FLASK_PORT", "5000"))
SECRET_KEY: str = os.environ.get("BARTRACK_SECRET", "bartrack-dev-secret-change-in-prod")

# ── Tracker ───────────────────────────────────────────────────────────────────

DEFAULT_MARKER_SIZE_M: float = 0.05    # 5 cm
DEFAULT_MARKER_ID: int = 0
DEFAULT_FPS: int = 30
MAX_CAMERA_INDEX: int = 4              # testa câmeras de 0 a MAX_CAMERA_INDEX

# ── Análise ───────────────────────────────────────────────────────────────────

MAX_UPLOAD_MB: int = int(os.environ.get("BARTRACK_MAX_UPLOAD_MB", "500"))
ALLOWED_VIDEO_EXTENSIONS: set[str] = {".mp4", ".avi", ".mov", ".mkv", ".webm"}

# ── Movimentos ────────────────────────────────────────────────────────────────

MOVEMENTS: dict[str, list[str]] = {
    "Levantamento de Peso Olímpico (LPO)": [
        "Clean",
        "Snatch",
        "Clean & Jerk",
        "Power Clean",
        "Power Snatch",
        "Hang Clean",
        "Hang Snatch",
        "Hang Power Clean",
        "Hang Power Snatch",
        "Push Jerk",
        "Split Jerk",
        "Push Press",
    ],
    "Força / Powerlifting": [
        "Back Squat",
        "Front Squat",
        "Overhead Squat",
        "Deadlift",
        "Romanian Deadlift (RDL)",
        "Strict Press",
        "Bench Press",
        "Sumo Deadlift",
    ],
    "CrossFit / Funcionais (com barra)": [
        "Thruster",
    ],
}

# Todos os movimentos agora usam marcador — sem exceção
NO_BAR_MOVEMENTS: set[str] = set()

# Peso padrão da barra olímpica (kg)
DEFAULT_BAR_WEIGHT_KG: float = 20.0

# Placas disponíveis (valor de par, kg)
PLATE_OPTIONS: list[float] = [25.0, 20.0, 15.0, 10.0, 5.0, 2.5, 1.25]
