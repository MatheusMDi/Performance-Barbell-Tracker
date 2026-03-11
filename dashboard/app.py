"""
bartrack/dashboard/app.py
Aplicação Flask principal com Blueprints.

Rodar: python dashboard/app.py
Acesse: http://localhost:5000
"""

import logging
import sys
from pathlib import Path

# Garante que a raiz do projeto está no path
sys.path.insert(0, str(Path(__file__).parent.parent))

import cv2
from flask import Flask, jsonify, redirect, request, url_for

import config as cfg
from core.storage import global_stats, list_sessions, load_session, delete_session
from dashboard.blueprints.capture  import capture_bp
from dashboard.blueprints.sessions import sessions_bp
from dashboard.blueprints.compare  import compare_bp
from dashboard.blueprints.guide    import guide_bp

# ── Logging ────────────────────────────────────────────────────────────────────
logging.basicConfig(
    level=logging.DEBUG if cfg.FLASK_DEBUG else logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger(__name__)

# ── App ────────────────────────────────────────────────────────────────────────
app = Flask(
    __name__,
    static_folder="static",
    template_folder="templates",
)
app.secret_key = cfg.SECRET_KEY
app.config["MAX_CONTENT_LENGTH"] = cfg.MAX_UPLOAD_MB * 1024 * 1024

# ── Blueprints ─────────────────────────────────────────────────────────────────
app.register_blueprint(capture_bp)
app.register_blueprint(sessions_bp)
app.register_blueprint(compare_bp)
app.register_blueprint(guide_bp)

# ── Rotas Raiz ─────────────────────────────────────────────────────────────────

@app.route("/")
def index():
    """Redireciona para /sessions."""
    return redirect(url_for("sessions.index"))


# ── API Global ─────────────────────────────────────────────────────────────────

@app.route("/api/cameras", methods=["GET"])
def api_cameras():
    """Lista câmeras disponíveis (testa cv2.VideoCapture de 0 a MAX_CAMERA_INDEX)."""
    cameras = []
    for i in range(cfg.MAX_CAMERA_INDEX + 1):
        cap = cv2.VideoCapture(i)
        if cap.isOpened():
            cameras.append({"id": i, "name": f"Câmera {i}"})
            cap.release()
    return jsonify(cameras)


@app.route("/api/sessions", methods=["GET"])
def api_sessions():
    """Lista sessões com filtros."""
    sessions = list_sessions(
        movement=_req_arg("movement"),
        athlete=_req_arg("athlete"),
        date_from=_req_arg("date_from"),
        date_to=_req_arg("date_to"),
        sort=_req_arg("sort") or "recent",
    )
    return jsonify(sessions)


@app.route("/api/sessions/<session_id>", methods=["GET"])
def api_session_detail(session_id: str):
    """Retorna sessão completa em JSON."""
    data = load_session(session_id)
    if data is None:
        return jsonify({"error": "Sessão não encontrada"}), 404
    return jsonify(data)


@app.route("/api/sessions/<session_id>", methods=["DELETE"])
def api_session_delete(session_id: str):
    """Exclui sessão (move para lixeira)."""
    ok = delete_session(session_id)
    if not ok:
        return jsonify({"error": "Sessão não encontrada"}), 404
    return jsonify({"ok": True})


@app.route("/api/stats/global", methods=["GET"])
def api_stats_global():
    """Estatísticas globais."""
    return jsonify(global_stats())


@app.route("/api/marker/download", methods=["GET"])
def api_marker_download():
    """Redireciona para o endpoint do guide blueprint."""
    marker_id = request.args.get("id", "0")
    size      = request.args.get("size", "300")
    return redirect(url_for("guide.download_marker", id=marker_id, size=size))


# ── Helpers ────────────────────────────────────────────────────────────────────

def _req_arg(key: str, default=None):
    """Lê query arg retornando None quando vazio."""
    val = request.args.get(key, default)
    return val if val else default


# ── Tratamento de erros ────────────────────────────────────────────────────────

@app.errorhandler(404)
def not_found(e):
    if request.path.startswith("/api/"):
        return jsonify({"error": "Endpoint não encontrado"}), 404
    return redirect(url_for("sessions.index"))


@app.errorhandler(413)
def too_large(e):
    return jsonify({
        "error": f"Arquivo muito grande. Máximo: {cfg.MAX_UPLOAD_MB}MB.",
        "suggestion": "Comprima o vídeo ou divida em partes menores.",
    }), 413


@app.errorhandler(500)
def server_error(e):
    logger.exception("Erro interno: %s", e)
    if request.path.startswith("/api/"):
        return jsonify({"error": "Erro interno do servidor", "suggestion": "Veja os logs."}), 500
    return redirect(url_for("sessions.index"))


# ── Entry point ────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    print("\n  BarTrack Dashboard v2.0")
    print(f"  Acesse: http://{cfg.FLASK_HOST}:{cfg.FLASK_PORT}\n")
    app.run(
        host=cfg.FLASK_HOST,
        port=cfg.FLASK_PORT,
        debug=cfg.FLASK_DEBUG,
        threaded=True,
    )
