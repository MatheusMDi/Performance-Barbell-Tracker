"""
bartrack/dashboard/blueprints/capture.py
Blueprint para a página de nova sessão (/capture).
"""

import base64
import logging
import os
import sys
import json
import queue
import threading
import time
import uuid
from pathlib import Path
from typing import Generator

from flask import (
    Blueprint,
    Response,
    current_app,
    jsonify,
    redirect,
    render_template,
    request,
    stream_with_context,
    url_for,
)

sys.path.insert(0, str(Path(__file__).parent.parent.parent))

import config as cfg
from core.storage import save_session

logger = logging.getLogger(__name__)

capture_bp = Blueprint(
    "capture",
    __name__,
    url_prefix="/capture",
    template_folder="../templates",
)

# Fila de progresso por job_id (SSE)
_progress_queues: dict[str, queue.Queue] = {}


# ── Conversão webm → mp4 ───────────────────────────────────────────────────────

def _convert_with_opencv(input_path: str, output_path: str) -> str:
    """Fallback: reescreve frames via OpenCV quando ffmpeg não está disponível."""
    import cv2
    from core.utils import get_safe_fps, get_video_writer
    cap    = cv2.VideoCapture(input_path)
    fps    = get_safe_fps(cap, fallback=30.0)
    w      = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    h      = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    writer, actual_path = get_video_writer(output_path, fps, w, h)
    while True:
        ret, frame = cap.read()
        if not ret:
            break
        writer.write(frame)
    cap.release()
    writer.release()
    return actual_path


def convert_to_mp4_if_needed(input_path: str) -> str:
    """
    Se o arquivo for .webm (ou outro formato não-mp4), converte para .mp4.
    Tenta ffmpeg primeiro; cai para re-encode via OpenCV como fallback.
    Retorna o path do arquivo (possivelmente convertido).
    """
    if not input_path.lower().endswith(".webm"):
        return input_path

    output_path = input_path.replace(".webm", ".mp4")

    # Tentativa 1: ffmpeg via subprocess
    try:
        import subprocess
        result = subprocess.run(
            ["ffmpeg", "-y", "-i", input_path,
             "-c:v", "libx264", "-preset", "fast", "-an", output_path],
            capture_output=True, text=True, timeout=300,
        )
        if result.returncode == 0 and Path(output_path).exists():
            logger.info("ffmpeg converteu %s → %s", input_path, output_path)
            return output_path
        logger.warning("ffmpeg falhou (rc=%d): %s", result.returncode, result.stderr[:200])
    except (FileNotFoundError, subprocess.TimeoutExpired) as exc:
        logger.warning("ffmpeg não disponível (%s) — usando fallback OpenCV", exc)

    # Tentativa 2: OpenCV frame-by-frame
    try:
        actual = _convert_with_opencv(input_path, output_path)
        logger.info("OpenCV converteu %s → %s", input_path, actual)
        return actual
    except Exception as exc:
        logger.error("Conversão OpenCV falhou: %s — usando arquivo original", exc)
        return input_path


# ── Helpers ────────────────────────────────────────────────────────────────────

def _list_cameras() -> list[dict]:
    """Detecta câmeras disponíveis testando índices 0..MAX_CAMERA_INDEX."""
    import cv2
    cameras = []
    for i in range(cfg.MAX_CAMERA_INDEX + 1):
        cap = cv2.VideoCapture(i)
        if cap.isOpened():
            cameras.append({"id": i, "name": f"Câmera {i}"})
            cap.release()
    return cameras


def _run_analysis(
    job_id: str,
    source,  # int (camera) or str (file path)
    movement: str,
    weight_kg: float,
    fps_override: int,
    marker_size_m: float,
    marker_id: int,
    athlete: str,
    notes: str,
    roi_x: float | None = None,
    roi_y: float | None = None,
    roi_radius: float = 0.15,
    original_video_path: str | None = None,  # path do arquivo original para salvar na sessão
) -> None:
    """Roda o BarTracker em thread separada e enfileira progresso via SSE."""
    import cv2
    from core.tracker import BarTracker
    from core.storage import save_video_original

    q = _progress_queues.get(job_id)
    if q is None:
        return

    def _send(progress: int, msg: str, **extra) -> None:
        payload = {"progress": progress, "msg": msg, **extra}
        q.put(payload)

    try:
        _send(2, "Abrindo fonte de vídeo...")

        # Conta frames para progresso
        if isinstance(source, str):
            cap_probe = cv2.VideoCapture(source)
            total_frames = int(cap_probe.get(cv2.CAP_PROP_FRAME_COUNT))
            cap_probe.release()
        else:
            total_frames = 0  # webcam: desconhecido

        def progress_cb(frame_idx: int, msg: str) -> None:
            if total_frames > 0:
                pct = min(90, int(5 + 85 * frame_idx / total_frames))
            else:
                pct = 50
            _send(pct, msg)

        def frame_cb(frame_idx: int, total: int, frame_overlay,
                     point_dict, rep_count: int) -> None:
            """Enfileira preview de frame para SSE (a cada 5 frames)."""
            import cv2 as _cv2
            import numpy as _np
            try:
                h, w = frame_overlay.shape[:2]
                scale = min(1.0, 640 / w)
                small = _cv2.resize(frame_overlay, (int(w * scale), int(h * scale)))
                _, buf = _cv2.imencode('.jpg', small, [_cv2.IMWRITE_JPEG_QUALITY, 65])
                b64 = base64.b64encode(buf).decode()
                pct = min(90, int(5 + 85 * frame_idx / max(total, 1)))
                q.put({
                    'type'      : 'frame',
                    'progress'  : pct,
                    'frame_b64' : b64,
                    'points'    : [point_dict] if point_dict else [],
                    'reps'      : rep_count,
                    'frame_idx' : frame_idx,
                    'msg'       : f'Frame {frame_idx}...',
                })
            except Exception:
                pass  # preview falhou — análise continua

        tracker = BarTracker(
            source=source,
            movement=movement,
            weight_kg=weight_kg,
            marker_real_size_m=marker_size_m,
            target_marker_id=marker_id,
            show_preview=False,
            progress_callback=progress_cb,
            frame_callback=frame_cb,
            roi_x=roi_x,
            roi_y=roi_y,
            roi_radius=roi_radius,
        )

        _send(5, "Tracker inicializado. Processando frames...")
        session = tracker.process()

        if not session.reps:
            _send(100, "Nenhuma rep detectada.", error=True,
                  suggestion="Verifique se o marcador ArUco está visível em todo o vídeo.")
            return

        _send(95, f"{len(session.reps)} rep(s) detectada(s). Salvando...")
        _, session_id = save_session(session, athlete=athlete, notes=notes)

        # Copia vídeo original para a pasta da sessão
        video_src = original_video_path or (source if isinstance(source, str) else None)
        if video_src:
            try:
                ext = Path(video_src).suffix.lstrip(".")
                save_video_original(session_id, video_src, ext=ext or "mp4")
                _send(97, "Vídeo original salvo.")
            except Exception as vid_exc:
                logger.warning("Não foi possível salvar vídeo original: %s", vid_exc)

            # Renderiza vídeo de análise com trail + HUD
            try:
                from core.video_renderer import render_analysis_video
                from core.storage import save_video_analysis, get_session_dir

                _send(98, "Renderizando vídeo de análise...")
                tmp_analysis = cfg.UPLOADS_DIR / f"{session_id}_analysis.mp4"
                actual_analysis = render_analysis_video(video_src, tmp_analysis, session)
                save_video_analysis(session_id, actual_analysis)
                actual_analysis.unlink(missing_ok=True)
                _send(99, "Vídeo de análise salvo.")
            except Exception as render_exc:
                logger.warning("Renderização de vídeo falhou: %s", render_exc)

        _send(100, "Análise concluída!", done=True, session_id=session_id,
              redirect=f"/sessions/{session_id}")

    except Exception as exc:
        logger.exception("Erro na análise job=%s", job_id)
        _send(100, str(exc), error=True,
              suggestion="Verifique os logs para mais detalhes.")
    finally:
        # Sinaliza encerramento após delay para o cliente receber a última mensagem
        time.sleep(0.5)
        q.put(None)  # sentinela


# ── Rotas ──────────────────────────────────────────────────────────────────────

@capture_bp.route("/", methods=["GET"])
def index() -> str:
    """Página principal de nova sessão."""
    return render_template(
        "capture.html",
        movements=cfg.MOVEMENTS,
        no_bar_movements=list(cfg.NO_BAR_MOVEMENTS),
        plates=cfg.PLATE_OPTIONS,
        default_bar_weight=cfg.DEFAULT_BAR_WEIGHT_KG,
    )


@capture_bp.route("/stream/<job_id>")
def stream(job_id: str) -> Response:
    """SSE endpoint — emite progresso da análise em tempo real."""

    @stream_with_context
    def generate() -> Generator[str, None, None]:
        q = _progress_queues.get(job_id)
        if q is None:
            yield f"data: {json.dumps({'error': 'job não encontrado'})}\n\n"
            return

        while True:
            try:
                msg = q.get(timeout=30)
            except queue.Empty:
                yield f"data: {json.dumps({'error': 'timeout'})}\n\n"
                break

            if msg is None:  # sentinela — análise encerrada
                break

            yield f"data: {json.dumps(msg)}\n\n"

        # Cleanup
        _progress_queues.pop(job_id, None)

    return Response(
        generate(),
        mimetype="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
        },
    )


# ── API: iniciar análise ───────────────────────────────────────────────────────

@capture_bp.route("/api/start", methods=["POST"])
def api_start() -> Response:
    """
    Inicia análise assíncrona.

    Form fields:
      source_type   : "webcam" | "file"
      camera_id     : int (se webcam)
      video_file    : file (se file)
      movement      : str
      weight_kg     : float
      fps           : int
      marker_size_cm: float
      marker_id     : int
      athlete       : str
      notes         : str
      roi_x         : float normalizado [0,1] (opcional)
      roi_y         : float normalizado [0,1] (opcional)
      roi_radius    : float normalizado [0,1] (opcional, default 0.15)

    Returns JSON: {"job_id": str}
    """
    source_type    = request.form.get("source_type", "file")
    movement       = request.form.get("movement", "")
    weight_kg      = float(request.form.get("weight_kg", 0))
    fps_override   = int(request.form.get("fps", cfg.DEFAULT_FPS))
    marker_size_cm = float(request.form.get("marker_size_cm", 5.0))
    marker_id_val  = int(request.form.get("marker_id", cfg.DEFAULT_MARKER_ID))
    athlete        = request.form.get("athlete", "")
    notes          = request.form.get("notes", "")

    # ROI (opcional — vazio se usuário pulou a seleção)
    _roi_x_raw = request.form.get("roi_x", "").strip()
    _roi_y_raw = request.form.get("roi_y", "").strip()
    roi_x      = float(_roi_x_raw) if _roi_x_raw else None
    roi_y      = float(_roi_y_raw) if _roi_y_raw else None
    roi_radius = float(request.form.get("roi_radius", 0.15) or 0.15)

    if not movement:
        return jsonify({"error": "Movimento obrigatório."}), 400
    if weight_kg <= 0:
        return jsonify({"error": "Peso deve ser maior que zero."}), 400

    # Determina source
    if source_type == "webcam":
        camera_id = int(request.form.get("camera_id", 0))
        source = camera_id
    else:
        video = request.files.get("video_file")
        if not video or not video.filename:
            return jsonify({"error": "Arquivo de vídeo não enviado."}), 400

        ext = Path(video.filename).suffix.lower()
        if ext not in cfg.ALLOWED_VIDEO_EXTENSIONS:
            return jsonify({"error": f"Formato não suportado: {ext}"}), 400

        # Salva temporariamente
        cfg.UPLOADS_DIR.mkdir(parents=True, exist_ok=True)
        tmp_name = f"{uuid.uuid4()}{ext}"
        tmp_path = cfg.UPLOADS_DIR / tmp_name
        video.save(str(tmp_path))
        # Converte webm → mp4 se necessário (gravações de navegador)
        source = convert_to_mp4_if_needed(str(tmp_path))

    job_id = str(uuid.uuid4())
    _progress_queues[job_id] = queue.Queue()

    # Determina path original para cópia na sessão (só arquivos)
    original_video_path = source if isinstance(source, str) else None

    thread = threading.Thread(
        target=_run_analysis,
        args=(job_id, source, movement, weight_kg, fps_override,
              marker_size_cm / 100.0, marker_id_val, athlete, notes),
        kwargs=dict(
            roi_x=roi_x,
            roi_y=roi_y,
            roi_radius=roi_radius,
            original_video_path=original_video_path,
        ),
        daemon=True,
    )
    thread.start()

    return jsonify({"job_id": job_id})


@capture_bp.route("/api/ffmpeg-check", methods=["GET"])
def api_ffmpeg_check() -> Response:
    """Verifica disponibilidade do ffmpeg no PATH."""
    import shutil
    path = shutil.which('ffmpeg')
    return jsonify({"available": path is not None, "path": path})
