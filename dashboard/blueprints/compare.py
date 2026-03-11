"""
bartrack/dashboard/blueprints/compare.py
Blueprint para comparação de sessões (/compare).
"""

import logging
import sys
from pathlib import Path

from flask import Blueprint, jsonify, render_template, request

sys.path.insert(0, str(Path(__file__).parent.parent.parent))

import config as cfg
from core.storage import list_sessions, load_session

logger = logging.getLogger(__name__)

compare_bp = Blueprint(
    "compare",
    __name__,
    url_prefix="/compare",
    template_folder="../templates",
)


def _movement_group(movement: str) -> str:
    for group, moves in cfg.MOVEMENTS.items():
        if movement in moves:
            if "Olímpico" in group or "LPO" in group:
                return "lpo"
            elif "Força" in group:
                return "forca"
    return "cf"


@compare_bp.route("/", methods=["GET"])
def index() -> str:
    """Página de comparação de sessões."""
    selected_ids = request.args.getlist("ids")
    filter_movement = request.args.get("movement", "")

    all_sessions = list_sessions()
    for s in all_sessions:
        s["movement_group"] = _movement_group(s.get("movement", ""))

    # Filtra por movimento se solicitado
    if filter_movement:
        filtered = [s for s in all_sessions if s.get("movement") == filter_movement]
    else:
        filtered = all_sessions

    # Carrega dados completos das sessões selecionadas
    selected_data = []
    for sid in selected_ids[:6]:  # máx 6
        data = load_session(sid)
        if data:
            selected_data.append(data)

    # Movimentos únicos para filtro
    all_movements = sorted({s.get("movement", "") for s in all_sessions if s.get("movement")})

    return render_template(
        "compare.html",
        all_sessions=filtered,
        selected_ids=selected_ids,
        selected_data=selected_data,
        all_movements=all_movements,
        filter_movement=filter_movement,
    )


@compare_bp.route("/api/data", methods=["GET"])
def api_data():
    """
    Retorna dados de múltiplas sessões para os gráficos de comparação.
    Query param: ids (repetível) — ex: ?ids=uuid1&ids=uuid2
    """
    ids = request.args.getlist("ids")
    result = []
    for sid in ids[:6]:
        data = load_session(sid)
        if data:
            reps = data.get("reps", [])
            result.append({
                "id":            data.get("id"),
                "movement":      data.get("movement"),
                "weight_kg":     data.get("weight_kg"),
                "athlete":       data.get("athlete", ""),
                "recorded_at":   data.get("recorded_at", ""),
                "reps":          len(reps),
                "peak_velocity": max((r.get("peak_velocity", 0) for r in reps), default=0),
                "mean_velocity": (sum(r.get("mean_velocity", 0) for r in reps) / len(reps)) if reps else 0,
                "mean_rom":      (sum(r.get("range_of_motion", 0) for r in reps) / len(reps) * 100) if reps else 0,
                "mean_deviation":(sum(r.get("path_deviation", 0) for r in reps) / len(reps)) if reps else 0,
                "per_rep_velocity": [r.get("peak_velocity", 0) for r in reps],
                "per_rep_path": [
                    {
                        "x": [p["x_m"] * 100 for p in r.get("points", [])],
                        "y": [-p["y_m"] * 100 for p in r.get("points", [])],
                    }
                    for r in reps
                ],
            })
    return jsonify(result)
