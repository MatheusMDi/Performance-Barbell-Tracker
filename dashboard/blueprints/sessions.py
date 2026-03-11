"""
bartrack/dashboard/blueprints/sessions.py
Blueprint para listagem e detalhe de sessões (/sessions).
"""

import io
import json
import logging
import sys
from pathlib import Path

from flask import (
    Blueprint,
    Response,
    jsonify,
    render_template,
    request,
    send_file,
)

sys.path.insert(0, str(Path(__file__).parent.parent.parent))

import config as cfg
from core.metrics import (
    consistency_score,
    estimate_1rm_brzycki,
    estimate_force,
    estimate_power,
    velocity_zone,
)
from core.storage import (
    delete_session,
    export_csv_from_dict,
    global_stats,
    list_sessions,
    load_session,
)

logger = logging.getLogger(__name__)

sessions_bp = Blueprint(
    "sessions",
    __name__,
    url_prefix="/sessions",
    template_folder="../templates",
)


# ── Helpers ────────────────────────────────────────────────────────────────────

def _movement_group(movement: str) -> str:
    """Retorna o grupo do movimento para badge CSS."""
    for group, moves in cfg.MOVEMENTS.items():
        if movement in moves:
            if "Olímpico" in group or "LPO" in group:
                return "lpo"
            elif "Força" in group:
                return "forca"
    return "cf"


def _enrich_session(data: dict) -> dict:
    """Adiciona métricas extras (força, potência, 1RM, zonas) ao dict de sessão."""
    fps = data.get("fps", 30)
    weight = data.get("weight_kg", 0)
    movement = data.get("movement", "")

    peak_velocities = []
    for rep in data.get("reps", []):
        vels = [p["velocity"] for p in rep.get("points", []) if p.get("velocity", 0) > 0]
        forces = estimate_force(weight, vels, fps)
        powers = estimate_power(forces, vels)

        rep["forces"] = forces[:50]  # limita para não inflar JSON
        rep["powers"] = powers[:50]
        rep["peak_force"] = round(max(forces), 1) if forces else 0
        rep["peak_power"] = round(max(powers), 1) if powers else 0

        pv = rep.get("peak_velocity", 0)
        peak_velocities.append(pv)
        rep["velocity_zone"] = velocity_zone(pv)
        rep["estimated_1rm"] = estimate_1rm_brzycki(weight, pv, movement)

        # Timestamps e velocidades para chart de velocidade no tempo
        rep["timestamps"] = [p["t"] for p in rep.get("points", [])[:100]]
        rep["vel_series"]  = [p["velocity"] for p in rep.get("points", [])[:100]]

    data["consistency"] = consistency_score(peak_velocities) if peak_velocities else 0
    data["movement_group"] = _movement_group(movement)

    # Velocidade pico da sessão e zona
    if peak_velocities:
        session_peak = max(peak_velocities)
        data["session_peak_velocity"] = round(session_peak, 3)
        data["session_velocity_zone"] = velocity_zone(session_peak)
        data["session_mean_velocity"] = round(
            sum(r.get("mean_velocity", 0) for r in data["reps"]) / len(data["reps"]), 3
        )
        data["session_mean_rom"] = round(
            sum(r.get("range_of_motion", 0) for r in data["reps"]) / len(data["reps"]) * 100, 1
        )
        data["session_mean_deviation"] = round(
            sum(r.get("path_deviation", 0) for r in data["reps"]) / len(data["reps"]), 1
        )

    return data


# ── Rotas de página ────────────────────────────────────────────────────────────

@sessions_bp.route("/", methods=["GET"])
def index() -> str:
    """Lista de sessões com filtros."""
    movement  = request.args.get("movement", "")
    athlete   = request.args.get("athlete", "")
    date_from = request.args.get("date_from", "")
    date_to   = request.args.get("date_to", "")
    sort      = request.args.get("sort", "recent")

    sessions = list_sessions(
        movement=movement or None,
        athlete=athlete or None,
        date_from=date_from or None,
        date_to=date_to or None,
        sort=sort,
    )

    stats = global_stats()

    # Adiciona grupo de movimento para badge
    for s in sessions:
        s["movement_group"] = _movement_group(s.get("movement", ""))

    # Lista única de movimentos e atletas para filtros
    all_sessions = list_sessions()
    all_movements = sorted({s.get("movement", "") for s in all_sessions if s.get("movement")})
    all_athletes  = sorted({s.get("athlete", "") for s in all_sessions if s.get("athlete")})

    return render_template(
        "sessions.html",
        sessions=sessions,
        stats=stats,
        all_movements=all_movements,
        all_athletes=all_athletes,
        filters={"movement": movement, "athlete": athlete,
                 "date_from": date_from, "date_to": date_to, "sort": sort},
    )


@sessions_bp.route("/<session_id>", methods=["GET"])
def detail(session_id: str) -> str:
    """Detalhe de uma sessão."""
    data = load_session(session_id)
    if data is None:
        return render_template("sessions.html",
                               sessions=[], stats={}, all_movements=[],
                               all_athletes=[], filters={},
                               error="Sessão não encontrada."), 404

    data = _enrich_session(data)
    return render_template("session_detail.html", session=data)


# ── API ────────────────────────────────────────────────────────────────────────

@sessions_bp.route("/api/list", methods=["GET"])
def api_list() -> Response:
    """API: lista sessões com filtros."""
    sessions = list_sessions(
        movement=request.args.get("movement") or None,
        athlete=request.args.get("athlete") or None,
        date_from=request.args.get("date_from") or None,
        date_to=request.args.get("date_to") or None,
        sort=request.args.get("sort", "recent"),
    )
    return jsonify(sessions)


@sessions_bp.route("/api/<session_id>", methods=["GET"])
def api_detail(session_id: str) -> Response:
    """API: detalhe de uma sessão (JSON completo, com métricas enriquecidas)."""
    data = load_session(session_id)
    if data is None:
        return jsonify({"error": "Sessão não encontrada"}), 404
    data = _enrich_session(data)
    return jsonify(data)


@sessions_bp.route("/api/<session_id>/debug", methods=["GET"])
def api_debug(session_id: str) -> Response:
    """API: diagnóstico — contagem de pontos por rep e amostra dos primeiros 3 pontos."""
    data = load_session(session_id)
    if data is None:
        return jsonify({"error": "Sessão não encontrada"}), 404

    reps_info = []
    for r in data.get("reps", []):
        pts = r.get("points", [])
        reps_info.append({
            "rep_number":    r.get("rep_number"),
            "peak_velocity": r.get("peak_velocity"),
            "points_count":  len(pts),
            "sample_points": pts[:3],
        })

    return jsonify({
        "id":         data.get("id"),
        "movement":   data.get("movement"),
        "weight_kg":  data.get("weight_kg"),
        "fps":        data.get("fps"),
        "reps_count": len(data.get("reps", [])),
        "reps":       reps_info,
    })


@sessions_bp.route("/api/<session_id>", methods=["DELETE"])
def api_delete(session_id: str) -> Response:
    """API: exclui (move para lixeira) uma sessão."""
    ok = delete_session(session_id)
    if not ok:
        return jsonify({"error": "Sessão não encontrada"}), 404
    return jsonify({"ok": True})


@sessions_bp.route("/<session_id>/export/csv", methods=["GET"])
def export_csv(session_id: str) -> Response:
    """Download CSV da sessão."""
    data = load_session(session_id)
    if data is None:
        return jsonify({"error": "Sessão não encontrada"}), 404

    tmp = cfg.SESSIONS_DIR / f"export_{session_id}.csv"
    export_csv_from_dict(data, tmp)
    return send_file(str(tmp), as_attachment=True,
                     download_name=f"bartrack_{session_id[:8]}.csv",
                     mimetype="text/csv")


@sessions_bp.route("/<session_id>/export/json", methods=["GET"])
def export_json(session_id: str) -> Response:
    """Download JSON da sessão."""
    data = load_session(session_id)
    if data is None:
        return jsonify({"error": "Sessão não encontrada"}), 404

    buf = io.BytesIO(json.dumps(data, indent=2, ensure_ascii=False).encode("utf-8"))
    return send_file(buf, as_attachment=True,
                     download_name=f"bartrack_{session_id[:8]}.json",
                     mimetype="application/json")


@sessions_bp.route("/<session_id>/export/pdf", methods=["GET"])
def export_pdf(session_id: str) -> Response:
    """Download PDF de relatório da sessão."""
    data = load_session(session_id)
    if data is None:
        return jsonify({"error": "Sessão não encontrada"}), 404

    try:
        from core.report_generator import generate_session_report
        pdf_path = generate_session_report(data)
        return send_file(str(pdf_path), as_attachment=True,
                         download_name=f"bartrack_report_{session_id[:8]}.pdf",
                         mimetype="application/pdf")
    except RuntimeError as e:
        return jsonify({"error": str(e)}), 503
    except Exception as e:
        logger.exception("Erro ao gerar PDF para sessão %s", session_id)
        return jsonify({"error": "Erro ao gerar relatório PDF."}), 500


def _convert_to_h264(src: Path, dst: Path) -> bool:
    """Converte vídeo para MP4 H.264 via ffmpeg ou OpenCV fallback."""
    import shutil, subprocess
    if shutil.which("ffmpeg"):
        r = subprocess.run(
            ["ffmpeg", "-y", "-i", str(src),
             "-vcodec", "libx264", "-preset", "fast", "-crf", "23",
             "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(dst)],
            capture_output=True,
        )
        return r.returncode == 0 and dst.exists() and dst.stat().st_size > 1024
    # Fallback OpenCV
    try:
        import cv2, numpy as np
        cap = cv2.VideoCapture(str(src))
        fps = int(cap.get(cv2.CAP_PROP_FPS)) or 30
        w   = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
        h   = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
        out = cv2.VideoWriter(str(dst), cv2.VideoWriter_fourcc(*"avc1"), fps, (w, h))
        while True:
            ret, frame = cap.read()
            if not ret:
                break
            out.write(frame)
        cap.release()
        out.release()
        return dst.exists() and dst.stat().st_size > 1024
    except Exception:
        return False


@sessions_bp.route("/<session_id>/video/<video_type>", methods=["GET"])
def stream_video(session_id: str, video_type: str) -> Response:
    """Serve vídeo original ou de análise da sessão com suporte a Range requests."""
    from core.storage import get_session_dir
    if video_type not in ("original", "analysis"):
        return jsonify({"error": "Tipo inválido. Use 'original' ou 'analysis'."}), 400

    sdir = get_session_dir(session_id)

    if video_type == "original":
        vpath = next(sdir.glob("video_original.*"), None)
        if not vpath or not vpath.exists():
            return jsonify({"error": "Vídeo não encontrado."}), 404
        return send_file(str(vpath), mimetype="video/mp4", conditional=True)

    # analysis — buscar por extensão; converter .avi → .mp4 H.264 se necessário
    mp4_path = sdir / "video_analysis.mp4"
    if mp4_path.exists() and mp4_path.stat().st_size > 1024:
        return send_file(str(mp4_path), mimetype="video/mp4", conditional=True)

    for ext in ("avi", "webm"):
        fallback = sdir / f"video_analysis.{ext}"
        if fallback.exists():
            converted = sdir / "video_analysis.mp4"
            if _convert_to_h264(fallback, converted):
                return send_file(str(converted), mimetype="video/mp4", conditional=True)
            # Serve o arquivo original mesmo assim
            return send_file(str(fallback), mimetype="video/mp4", conditional=True)

    return jsonify({"error": "Vídeo de análise não encontrado."}), 404
