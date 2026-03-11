"""
core/video_renderer.py
Gera vídeo MP4 com trajetória e métricas sobrepostas.
Estratégia: frames BGR → pipe para ffmpeg (melhor) ou cv2.VideoWriter (fallback).
"""

import cv2
import subprocess
import shutil
import numpy as np
from collections import deque
from pathlib import Path


# ── Zonas de velocidade (BGR) ─────────────────────────────────────────────────

def velocity_to_bgr(v: float) -> tuple:
    if v > 1.00: return (0, 255, 232)    # amarelo-ciano: potência máx
    if v > 0.75: return (255, 200,   0)  # azul claro: potência
    if v > 0.50: return (0,  165, 245)   # laranja: força-vel
    if v > 0.35: return (0,  100, 255)   # vermelho-laranja: força
    return              (50,  45, 255)   # vermelho: fadiga


def hex_to_bgr(hex_color: str) -> tuple:
    h = hex_color.lstrip('#')
    r, g, b = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
    return (b, g, r)


def check_ffmpeg() -> bool:
    return shutil.which('ffmpeg') is not None


# ── Desenho de overlay ────────────────────────────────────────────────────────

def _draw_hud(frame: np.ndarray, velocity: float, rep_num: int,
              frame_idx: int, total_frames: int):
    overlay = frame.copy()
    cv2.rectangle(overlay, (8, 8), (300, 124), (0, 0, 0), -1)
    cv2.addWeighted(overlay, 0.55, frame, 0.45, 0, frame)

    color = velocity_to_bgr(velocity)
    cv2.putText(frame, f"{velocity:.2f} m/s",
                (18, 68), cv2.FONT_HERSHEY_DUPLEX, 1.9, color, 3, cv2.LINE_AA)

    progress_pct = int((frame_idx / max(total_frames, 1)) * 100)
    cv2.putText(frame, f"REP {rep_num}   [{progress_pct}%]",
                (18, 100), cv2.FONT_HERSHEY_SIMPLEX, 0.55,
                (180, 180, 180), 1, cv2.LINE_AA)

    bar_x1, bar_y, bar_w = 18, 112, 270
    cv2.rectangle(frame, (bar_x1, bar_y), (bar_x1 + bar_w, bar_y + 4), (40, 40, 40), -1)
    fill_w = int(bar_w * frame_idx / max(total_frames, 1))
    if fill_w > 0:
        cv2.rectangle(frame, (bar_x1, bar_y), (bar_x1 + fill_w, bar_y + 4), color, -1)


def _draw_frame_overlay(frame: np.ndarray, frame_map: dict,
                         trail: deque, frame_idx: int,
                         total_frames: int) -> np.ndarray:
    pt = frame_map.get(frame_idx)
    if pt:
        trail.append(pt)

    if len(trail) > 1:
        pts_list = list(trail)
        for i in range(1, len(pts_list)):
            p1, p2 = pts_list[i - 1], pts_list[i]
            alpha_factor = i / len(pts_list)
            color     = velocity_to_bgr(p2['velocity'])
            thickness = max(1, int(3 * alpha_factor))
            x1, y1 = int(p1['x_px']), int(p1['y_px'])
            x2, y2 = int(p2['x_px']), int(p2['y_px'])
            if all(0 <= v < 99999 for v in (x1, y1, x2, y2)):
                cv2.line(frame, (x1, y1), (x2, y2), color, thickness, cv2.LINE_AA)

    if trail:
        last  = trail[-1]
        cx, cy = int(last['x_px']), int(last['y_px'])
        vel, rep = last['velocity'], last['rep']
        color = velocity_to_bgr(vel)
        cv2.circle(frame, (cx, cy), 12, (255, 255, 255), -1)
        cv2.circle(frame, (cx, cy),  8, color, -1)
        _draw_hud(frame, vel, rep, frame_idx, total_frames)

    return frame


# ── Estratégias de render ─────────────────────────────────────────────────────

def _render_via_ffmpeg_pipe(cap, frame_map, trail, fps, w, h,
                             total_frames, output_path) -> str:
    cmd = [
        'ffmpeg', '-y',
        '-f', 'rawvideo', '-vcodec', 'rawvideo',
        '-s', f'{w}x{h}', '-pix_fmt', 'bgr24',
        '-r', str(fps), '-i', 'pipe:0',
        '-vcodec', 'libx264', '-preset', 'fast',
        '-crf', '23', '-pix_fmt', 'yuv420p',
        '-movflags', '+faststart',
        output_path,
    ]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=subprocess.PIPE)
    frame_idx = 0
    try:
        while True:
            ret, frame = cap.read()
            if not ret:
                break
            frame = _draw_frame_overlay(frame, frame_map, trail, frame_idx, total_frames)
            proc.stdin.write(frame.tobytes())
            frame_idx += 1
    finally:
        proc.stdin.close()

    proc.wait()
    if proc.returncode != 0:
        err = proc.stderr.read().decode(errors='replace')
        raise RuntimeError(f"ffmpeg retornou {proc.returncode}: {err[-300:]}")

    print(f"[VideoRenderer] Vídeo gerado via ffmpeg pipe: {output_path}")
    return output_path


def _render_via_opencv(cap, frame_map, trail, fps, w, h,
                        total_frames, output_path) -> str:
    """Fallback usando cv2.VideoWriter com FPS inteiro."""
    safe_fps    = int(round(fps))
    # avc1/H264 first — only codecs browsers can play natively
    codecs_exts = [('avc1', '.mp4'), ('H264', '.mp4'), ('mp4v', '.mp4'), ('XVID', '.avi')]
    writer      = None
    actual_path = output_path

    for codec, ext in codecs_exts:
        p      = str(Path(output_path).with_suffix(ext))
        fourcc = cv2.VideoWriter_fourcc(*codec)
        wr     = cv2.VideoWriter(p, fourcc, float(safe_fps), (w, h))
        if wr.isOpened():
            test = np.zeros((h, w, 3), dtype='uint8')
            wr.write(test)
            wr.release()
            ppath = Path(p)
            if ppath.exists() and ppath.stat().st_size > 1024:
                writer = cv2.VideoWriter(p, fourcc, float(safe_fps), (w, h))
                actual_path = p
                print(f"[VideoRenderer] Codec '{codec}' validado (fallback OpenCV)")
                break
            ppath.unlink(missing_ok=True)
        else:
            wr.release()

    if writer is None:
        raise RuntimeError("Nenhum codec disponível para VideoWriter.")

    frame_idx = 0
    while True:
        ret, frame = cap.read()
        if not ret:
            break
        frame = _draw_frame_overlay(frame, frame_map, trail, frame_idx, total_frames)
        writer.write(frame)
        frame_idx += 1

    writer.release()
    cap.release()
    print(f"[VideoRenderer] Vídeo gerado via OpenCV: {actual_path}")
    return actual_path


# ── API pública ───────────────────────────────────────────────────────────────

def render_analysis_video(
    input_path: "str | Path",
    output_path: "str | Path",
    session,  # Session dataclass ou dict serializado
    trail_len: int = 90,
) -> Path:
    """
    Gera vídeo MP4 com trail colorido e HUD.
    Aceita Session (dataclass) ou dict serializado.
    Retorna Path do arquivo gerado.
    """
    input_path  = Path(input_path)
    output_path = str(Path(output_path).with_suffix('.mp4'))

    cap = cv2.VideoCapture(str(input_path))
    if not cap.isOpened():
        raise RuntimeError(f"Não foi possível abrir: {input_path}")

    raw_fps      = cap.get(cv2.CAP_PROP_FPS)
    safe_fps     = int(round(raw_fps)) if 1 < raw_fps < 300 else 30
    width        = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    height       = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))

    # Construir frame_map a partir de Session dataclass ou dict
    frame_map: dict[int, dict] = {}
    reps_source = getattr(session, 'reps', None) or session.get('reps', [])
    for rep in reps_source:
        rep_num = getattr(rep, 'rep_number', None) or rep.get('rep_number', 0)
        pts     = getattr(rep, 'points', None) or rep.get('points', [])
        for pt in pts:
            if hasattr(pt, 'frame_idx'):
                fidx = pt.frame_idx
                frame_map[fidx] = {
                    'x_px'    : getattr(pt, 'x_px', pt.x),
                    'y_px'    : getattr(pt, 'y_px', pt.y),
                    'velocity': pt.velocity,
                    'rep'     : rep_num,
                }
            else:
                fidx = pt.get('frame', pt.get('frame_idx', 0))
                frame_map[fidx] = {
                    'x_px'    : pt.get('x_px', 0),
                    'y_px'    : pt.get('y_px', 0),
                    'velocity': pt.get('velocity', 0.0),
                    'rep'     : rep_num,
                }

    trail: deque = deque(maxlen=trail_len)

    # Estratégia 1: ffmpeg pipe
    if check_ffmpeg():
        try:
            result = _render_via_ffmpeg_pipe(
                cap, frame_map, trail, safe_fps, width, height,
                total_frames, output_path
            )
            cap.release()
            return Path(result)
        except Exception as e:
            print(f"[VideoRenderer] ffmpeg pipe falhou: {e} — usando fallback OpenCV")
            cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
            trail.clear()

    # Estratégia 2: cv2.VideoWriter (fallback)
    result = _render_via_opencv(
        cap, frame_map, trail, safe_fps, width, height,
        total_frames, output_path
    )
    return Path(result)
