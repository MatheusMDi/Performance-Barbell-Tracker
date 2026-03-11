"""
bartrack/core/storage.py
Persistencia de sessoes: cada sessao em data/sessions/{uuid}/session.json.
Index rapido em data/sessions/index.json.
"""

import csv
import json
import logging
import shutil
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any, Optional

import sys
sys.path.insert(0, str(Path(__file__).parent.parent))

from config import SESSIONS_DIR, TRASH_DIR
from core.tracker import Session

logger = logging.getLogger(__name__)

INDEX_FILE: Path = SESSIONS_DIR / "index.json"


def get_session_dir(session_id: str) -> Path:
    """Retorna (e cria) a pasta exclusiva da sessao."""
    path = SESSIONS_DIR / session_id
    path.mkdir(parents=True, exist_ok=True)
    return path


def _session_json_path(session_id: str) -> Path:
    return SESSIONS_DIR / session_id / "session.json"


# ── Indice ─────────────────────────────────────────────────────────────────────

def _load_index() -> list[dict[str, Any]]:
    if not INDEX_FILE.exists():
        return []
    try:
        with open(INDEX_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    except (json.JSONDecodeError, OSError):
        logger.warning("Indice corrompido -- reconstruindo.")
        return _rebuild_index()


def _save_index(index: list[dict[str, Any]]) -> None:
    with open(INDEX_FILE, "w", encoding="utf-8") as f:
        json.dump(index, f, indent=2, ensure_ascii=False)


def _rebuild_index() -> list[dict[str, Any]]:
    """Reconstroi o indice a partir das subpastas existentes."""
    index: list[dict[str, Any]] = []
    for session_file in SESSIONS_DIR.glob("*/session.json"):
        sid = session_file.parent.name
        try:
            with open(session_file, "r", encoding="utf-8") as f:
                data = json.load(f)
            reps = data.get("reps", [])
            peak = max((r.get("peak_velocity", 0) for r in reps), default=0.0)
            index.append({
                "id":            sid,
                "movement":      data.get("movement", ""),
                "weight_kg":     data.get("weight_kg", 0),
                "recorded_at":   data.get("recorded_at", ""),
                "reps":          len(reps),
                "peak_velocity": round(peak, 3),
                "athlete":       data.get("athlete", ""),
                "is_pr":         data.get("is_pr", False),
            })
        except (json.JSONDecodeError, OSError) as exc:
            logger.warning("Erro ao ler %s: %s", session_file, exc)
    index.sort(key=lambda s: s.get("recorded_at", ""), reverse=True)
    _save_index(index)
    return index


def _index_add(entry: dict[str, Any]) -> None:
    index = _load_index()
    index = [i for i in index if i.get("id") != entry["id"]]
    index.insert(0, entry)
    _save_index(index)


def _index_remove(session_id: str) -> None:
    index = _load_index()
    index = [i for i in index if i.get("id") != session_id]
    _save_index(index)


# ── Serializacao ───────────────────────────────────────────────────────────────

def _session_to_dict(
    session: Session,
    session_id: str,
    recorded_at: str,
    athlete: str = "",
    notes: str = "",
    is_pr: bool = False,
) -> dict[str, Any]:
    return {
        "id":           session_id,
        "movement":     session.movement,
        "weight_kg":    session.weight_kg,
        "fps":          session.fps,
        "px_per_meter": session.px_per_meter,
        "recorded_at":  recorded_at,
        "athlete":      athlete,
        "notes":        notes,
        "is_pr":        is_pr,
        "reps": [
            {
                "rep_number":      r.rep_number,
                "start_frame":     r.start_frame,
                "end_frame":       r.end_frame,
                "peak_velocity":   round(r.peak_velocity,  3),
                "mean_velocity":   round(r.mean_velocity,  3),
                "concentric_vel":  round(r.concentric_vel, 3),
                "eccentric_vel":   round(r.eccentric_vel,  3),
                "range_of_motion": round(r.range_of_motion, 3),
                "duration_s":      round(r.duration_s, 3),
                "path_deviation":  round(r.path_deviation, 2),
                "points": [
                    {
                        "frame":    p.frame_idx,
                        "t":        round(p.timestamp, 4),
                        "x_m":      round(p.x_m, 4),
                        "y_m":      round(p.y_m, 4),
                        "x_px":     round(getattr(p, "x_px", p.x), 1),
                        "y_px":     round(getattr(p, "y_px", p.y), 1),
                        "velocity": round(p.velocity, 4),
                    }
                    for p in r.points
                ],
            }
            for r in session.reps
        ],
    }


def _check_pr(movement: str, peak_velocity: float) -> bool:
    index = _load_index()
    for entry in index:
        if entry.get("movement") == movement:
            if entry.get("peak_velocity", 0) >= peak_velocity:
                return False
    return True


# ── API Publica ────────────────────────────────────────────────────────────────

def save_session(
    session: Session,
    athlete: str = "",
    notes: str = "",
) -> tuple[Path, str]:
    """Salva sessao e retorna (path_json, session_id)."""
    session_id  = str(uuid.uuid4())
    recorded_at = datetime.now().isoformat()
    peak  = max((r.peak_velocity for r in session.reps), default=0.0)
    is_pr = _check_pr(session.movement, peak) if session.reps else False
    data  = _session_to_dict(session, session_id, recorded_at,
                              athlete=athlete, notes=notes, is_pr=is_pr)
    sdir  = get_session_dir(session_id)
    file_path = sdir / "session.json"
    with open(file_path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
    _index_add({
        "id":            session_id,
        "movement":      session.movement,
        "weight_kg":     session.weight_kg,
        "recorded_at":   recorded_at,
        "reps":          len(session.reps),
        "peak_velocity": round(peak, 3),
        "athlete":       athlete,
        "is_pr":         is_pr,
    })
    logger.info("Sessao salva: %s", session_id)
    return file_path, session_id


def save_video_original(session_id: str, src_path: "str | Path", ext: str = "mp4") -> Path:
    """Copia video original para a pasta da sessao."""
    dest = get_session_dir(session_id) / f"video_original.{ext}"
    shutil.copy2(str(src_path), str(dest))
    return dest


def save_video_analysis(session_id: str, src_path: "str | Path") -> Path:
    """Copia video de analise para a pasta da sessao."""
    dest = get_session_dir(session_id) / "video_analysis.mp4"
    shutil.copy2(str(src_path), str(dest))
    return dest


def load_session(session_id: str) -> Optional[dict[str, Any]]:
    """Carrega sessao pelo UUID."""
    path = _session_json_path(session_id)
    if not path.exists():
        return None
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def list_sessions(
    movement:  Optional[str] = None,
    athlete:   Optional[str] = None,
    date_from: Optional[str] = None,
    date_to:   Optional[str] = None,
    sort: str = "recent",
) -> list[dict[str, Any]]:
    """Lista sessoes do indice com filtros opcionais."""
    index = _load_index()
    if movement:
        index = [s for s in index if s.get("movement") == movement]
    if athlete:
        q = athlete.lower()
        index = [s for s in index if q in s.get("athlete", "").lower()]
    if date_from:
        index = [s for s in index if s.get("recorded_at", "") >= date_from]
    if date_to:
        index = [s for s in index if s.get("recorded_at", "")[:10] <= date_to]
    if sort == "velocity_desc":
        index.sort(key=lambda s: s.get("peak_velocity", 0), reverse=True)
    elif sort == "reps_desc":
        index.sort(key=lambda s: s.get("reps", 0), reverse=True)
    else:
        index.sort(key=lambda s: s.get("recorded_at", ""), reverse=True)
    return index


def delete_session(session_id: str) -> bool:
    """Move pasta da sessao para lixeira."""
    src = SESSIONS_DIR / session_id
    if not src.exists():
        return False
    dst = TRASH_DIR / session_id
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.move(str(src), str(dst))
    _index_remove(session_id)
    logger.info("Sessao movida para lixeira: %s", session_id)
    return True


def export_csv_from_dict(data: dict[str, Any], output_path: Optional[Path] = None) -> Path:
    """Exporta sessao (dict) para CSV."""
    if output_path is None:
        sdir = get_session_dir(data.get("id", "unknown"))
        output_path = sdir / "exports" / "session.csv"
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with open(output_path, "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow([
            "id", "movimento", "peso_kg", "atleta", "rep",
            "vel_pico_ms", "vel_media_ms", "vel_concentrica_ms",
            "vel_excentrica_ms", "amplitude_m", "duracao_s", "desvio_lateral_mm",
        ])
        for r in data.get("reps", []):
            writer.writerow([
                data.get("id", ""), data.get("movement", ""),
                data.get("weight_kg", 0), data.get("athlete", ""),
                r.get("rep_number"), r.get("peak_velocity"), r.get("mean_velocity"),
                r.get("concentric_vel"), r.get("eccentric_vel"),
                r.get("range_of_motion"), r.get("duration_s"), r.get("path_deviation"),
            ])
    logger.info("CSV exportado: %s", output_path)
    return output_path


def global_stats() -> dict[str, Any]:
    """Estatisticas globais para a API."""
    index = _load_index()
    pr_by_movement: dict[str, dict[str, Any]] = {}
    for s in index:
        mv = s.get("movement", "")
        pv = s.get("peak_velocity", 0)
        if mv not in pr_by_movement or pv > pr_by_movement[mv]["peak_velocity"]:
            pr_by_movement[mv] = {
                "peak_velocity": pv,
                "weight_kg":     s.get("weight_kg", 0),
                "recorded_at":   s.get("recorded_at", ""),
                "session_id":    s.get("id", ""),
            }
    return {
        "total_sessions": len(index),
        "total_reps":     sum(s.get("reps", 0) for s in index),
        "pr_by_movement": pr_by_movement,
    }


# ── Compatibilidade CLI ────────────────────────────────────────────────────────

def export_csv(session: Session, output_path: Optional[str] = None) -> Path:
    """Wrapper de compatibilidade para o CLI (run.py)."""
    ts   = datetime.now().strftime("%Y%m%d_%H%M%S")
    path = Path(output_path) if output_path else SESSIONS_DIR / f"export_{ts}.csv"
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow([
            "movimento", "peso_kg", "rep", "vel_pico_ms", "vel_media_ms",
            "vel_concentrica_ms", "vel_excentrica_ms",
            "amplitude_m", "duracao_s", "desvio_lateral_mm",
        ])
        for r in session.reps:
            writer.writerow([
                session.movement, session.weight_kg, r.rep_number,
                r.peak_velocity, r.mean_velocity, r.concentric_vel,
                r.eccentric_vel, r.range_of_motion, r.duration_s, r.path_deviation,
            ])
    return path
