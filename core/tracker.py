"""
bartrack/core/tracker.py
Motor principal de tracking — ArUco detection + bar velocity/path analysis.
"""

import cv2
import cv2.aruco as aruco
import numpy as np
import time
from dataclasses import dataclass, field
from typing import Optional
from collections import deque

from core.utils import get_safe_fps


# ── Configuração ─────────────────────────────────────────────────────────────

ARUCO_DICT   = aruco.DICT_4X4_50   # menor dict = detecção mais rápida
DEFAULT_FPS  = 30
SMOOTHING_W  = 5                    # janela para média móvel de velocidade


# ── Estruturas de dados ───────────────────────────────────────────────────────

@dataclass
class BarPoint:
    frame_idx: int
    timestamp: float          # segundos desde início da sessão
    x: float                  # pixels (centro do marcador, frame completo)
    y: float                  # pixels (frame completo)
    x_m: float = 0.0          # metros (após calibração)
    y_m: float = 0.0
    velocity: float = 0.0     # m/s
    x_px: float = 0.0         # coordenada bruta em pixels (frame completo)
    y_px: float = 0.0         # coordenada bruta em pixels (frame completo)


@dataclass
class Rep:
    rep_number: int
    start_frame: int
    end_frame: int
    points: list[BarPoint] = field(default_factory=list)

    # Métricas calculadas
    peak_velocity: float   = 0.0   # m/s
    mean_velocity: float   = 0.0   # m/s
    concentric_vel: float  = 0.0   # m/s fase concêntrica
    eccentric_vel: float   = 0.0   # m/s fase excêntrica
    range_of_motion: float = 0.0   # metros
    duration_s: float      = 0.0   # segundos
    path_deviation: float  = 0.0   # desvio lateral em mm


@dataclass
class Session:
    movement: str
    weight_kg: float
    fps: float
    px_per_meter: float = 0.0
    reps: list[Rep] = field(default_factory=list)


# ── Calibração ────────────────────────────────────────────────────────────────

def calibrate_scale(marker_real_size_m: float, marker_pixel_size: float) -> float:
    """
    Retorna px_per_meter a partir do tamanho real e em pixels do ArUco tag.
    marker_real_size_m: lado do marcador em metros (ex: 0.05 para 5cm)
    marker_pixel_size : lado detectado em pixels
    """
    return marker_pixel_size / marker_real_size_m


# ── Detector principal ────────────────────────────────────────────────────────

class BarTracker:
    """
    Processa um vídeo (arquivo ou webcam) e retorna uma Session com todas as reps.
    """

    def __init__(
        self,
        source,                         # str (path) ou int (webcam idx)
        movement: str,
        weight_kg: float,
        marker_real_size_m: float = 0.05,
        target_marker_id: int = 0,
        show_preview: bool = True,
        progress_callback=None,   # callable(frame_idx, msg) | None
        frame_callback=None,      # callable(frame_idx, total, frame, point_dict|None, rep_count)
        roi_x: Optional[float] = None,
        roi_y: Optional[float] = None,
        roi_radius: float = 0.15,
    ):
        self.source              = source
        self.movement            = movement
        self.weight_kg           = weight_kg
        self.marker_size_m       = marker_real_size_m
        self.target_id           = target_marker_id
        self.show_preview        = show_preview
        self._progress_cb        = progress_callback
        self._frame_cb           = frame_callback
        self._roi_x              = roi_x
        self._roi_y              = roi_y
        self._roi_radius         = roi_radius
        self._last_known_pos: Optional[tuple[float, float]] = None

        # ArUco
        self._aruco_dict         = aruco.getPredefinedDictionary(ARUCO_DICT)
        self._aruco_params       = aruco.DetectorParameters()
        self._detector           = aruco.ArucoDetector(self._aruco_dict, self._aruco_params)

        # Estado
        self._positions: list[BarPoint] = []
        self._px_per_meter: float       = 0.0
        self._calibrated: bool          = False
        self._vel_buffer                = deque(maxlen=SMOOTHING_W)

    # ── Helpers ───────────────────────────────────────────────────────────────

    def _run_aruco_detection(self, gray) -> Optional[tuple[float, float, float]]:
        """Detecta o marcador alvo em uma imagem grayscale. Retorna (cx, cy, side_px) ou None."""
        corners, ids, _ = self._detector.detectMarkers(gray)
        if ids is None:
            return None
        for i, mid in enumerate(ids.flatten()):
            if mid == self.target_id:
                c = corners[i][0]
                cx   = float(np.mean(c[:, 0]))
                cy   = float(np.mean(c[:, 1]))
                side = float(np.linalg.norm(c[0] - c[1]))
                return cx, cy, side
        return None

    def _detect_marker(self, frame) -> Optional[tuple[float, float, float]]:
        """
        Detecta o marcador no frame completo, opcionalmente usando crop de ROI.
        Retorna (cx, cy, side_px) em coordenadas do frame completo, ou None.
        """
        h, w = frame.shape[:2]
        gray_full = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)

        # Tentativa 1: ROI crop para detecção mais rápida/confiável
        if self._roi_x is not None and self._roi_y is not None:
            # Usa última posição conhecida como centro do crop (adapta ao movimento)
            cx_norm = self._last_known_pos[0] / w if self._last_known_pos else self._roi_x
            cy_norm = self._last_known_pos[1] / h if self._last_known_pos else self._roi_y

            r   = self._roi_radius
            x1  = max(0, int((cx_norm - r) * w))
            y1  = max(0, int((cy_norm - r) * h))
            x2  = min(w, int((cx_norm + r) * w))
            y2  = min(h, int((cy_norm + r) * h))

            if x2 > x1 and y2 > y1:
                crop = gray_full[y1:y2, x1:x2]
                result = self._run_aruco_detection(crop)
                if result is not None:
                    # Ajusta coordenadas de volta ao frame completo
                    rcx, rcy, side = result
                    self._last_known_pos = (rcx + x1, rcy + y1)
                    return rcx + x1, rcy + y1, side

        # Tentativa 2: frame completo (fallback ou sem ROI definida)
        result = self._run_aruco_detection(gray_full)
        if result is not None:
            self._last_known_pos = (result[0], result[1])
        return result

    def _smooth_velocity(self, raw_vel: float) -> float:
        self._vel_buffer.append(raw_vel)
        return float(np.mean(self._vel_buffer))

    @staticmethod
    def _draw_realtime_overlay(frame, trail: list, velocity: float, rep_count: int):
        """Overlay leve para preview em tempo real (sem HUD pesado)."""
        from core.video_renderer import velocity_to_bgr
        if len(trail) > 1:
            for i in range(1, len(trail)):
                p1 = trail[i - 1]
                p2 = trail[i]
                color = velocity_to_bgr(p2.velocity)
                x1, y1 = int(p1.x_px), int(p1.y_px)
                x2, y2 = int(p2.x_px), int(p2.y_px)
                if all(0 <= v < 99999 for v in (x1, y1, x2, y2)):
                    cv2.line(frame, (x1, y1), (x2, y2), color, 2, cv2.LINE_AA)
        if trail:
            last = trail[-1]
            cx, cy = int(last.x_px), int(last.y_px)
            color  = velocity_to_bgr(velocity)
            cv2.circle(frame, (cx, cy), 10, (255, 255, 255), -1)
            cv2.circle(frame, (cx, cy),  7, color, -1)
            cv2.putText(frame, f"{velocity:.2f} m/s  REP {rep_count}",
                        (12, 30), cv2.FONT_HERSHEY_SIMPLEX, 0.7, color, 2, cv2.LINE_AA)
        return frame

    @staticmethod
    def _draw_overlay(frame, point: BarPoint, path: list[BarPoint], rep_count: int):
        h, w = frame.shape[:2]

        # Trajetória
        if len(path) > 1:
            for i in range(1, len(path)):
                pt1 = (int(path[i-1].x), int(path[i-1].y))
                pt2 = (int(path[i].x),   int(path[i].y))
                cv2.line(frame, pt1, pt2, (0, 255, 180), 2)

        # Ponto atual
        cv2.circle(frame, (int(point.x), int(point.y)), 8, (0, 220, 255), -1)

        # HUD
        hud_lines = [
            f"VEL: {point.velocity:5.2f} m/s",
            f"POS: ({point.x_m*100:.1f}, {point.y_m*100:.1f}) cm",
            f"REP: {rep_count}",
        ]
        for i, line in enumerate(hud_lines):
            cv2.putText(frame, line, (12, 34 + i * 28),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.75, (0, 255, 180), 2)

    # ── Segmentação de reps ───────────────────────────────────────────────────

    @staticmethod
    def _segment_reps(positions: list[BarPoint], fps: float) -> list[Rep]:
        """
        Detecta reps via inversão de direção vertical (concave up = início de rep).
        """
        if len(positions) < 10:
            return []

        ys     = np.array([p.y for p in positions])
        # Inverte pois y cresce para baixo
        smooth = np.convolve(ys, np.ones(7)/7, mode='same')
        dy     = np.diff(smooth)

        reps: list[Rep] = []
        in_rep   = False
        rep_start = 0
        rep_num   = 0

        MIN_FRAMES = int(fps * 0.4)   # rep mínima de 0.4s

        for i in range(1, len(dy)):
            if not in_rep and dy[i-1] < -0.5 and dy[i] < -0.5:
                in_rep    = True
                rep_start = i
            elif in_rep and dy[i] > 0.5:
                if i - rep_start >= MIN_FRAMES:
                    rep_num += 1
                    reps.append(Rep(
                        rep_number  = rep_num,
                        start_frame = rep_start,
                        end_frame   = i,
                        points      = positions[rep_start:i+1],
                    ))
                in_rep = False

        return reps

    # ── Métricas por rep ──────────────────────────────────────────────────────

    @staticmethod
    def _compute_rep_metrics(rep: Rep, fps: float):
        pts = rep.points
        if not pts:
            return

        vels = [p.velocity for p in pts if p.velocity > 0]
        ys   = [p.y_m for p in pts]
        xs   = [p.x_m for p in pts]

        rep.peak_velocity  = max(vels) if vels else 0.0
        rep.mean_velocity  = float(np.mean(vels)) if vels else 0.0
        rep.range_of_motion = abs(max(ys) - min(ys))
        rep.duration_s      = len(pts) / fps
        rep.path_deviation  = float(np.std(xs)) * 1000  # mm

        # Fase concêntrica = primeiros 60%, excêntrica = últimos 40%
        mid = int(len(vels) * 0.6)
        rep.concentric_vel = float(np.mean(vels[:mid])) if mid else 0.0
        rep.eccentric_vel  = float(np.mean(vels[mid:])) if vels[mid:] else 0.0

    # ── Loop principal ────────────────────────────────────────────────────────

    def process(self) -> Session:
        cap = cv2.VideoCapture(self.source)
        if not cap.isOpened():
            raise RuntimeError(f"Não foi possível abrir a fonte: {self.source}")

        fps = get_safe_fps(cap, fallback=DEFAULT_FPS)
        session = Session(
            movement  = self.movement,
            weight_kg = self.weight_kg,
            fps       = fps,
        )

        frame_idx  = 0
        t0         = time.time()
        prev_point: Optional[BarPoint] = None

        print(f"[BarTrack] Iniciando processamento — FPS: {fps:.1f}")

        while True:
            ret, frame = cap.read()
            if not ret:
                break

            timestamp = frame_idx / fps
            detected  = self._detect_marker(frame)

            if detected:
                cx, cy, side_px = detected

                # Calibração automática no primeiro frame
                if not self._calibrated:
                    self._px_per_meter = calibrate_scale(self.marker_size_m, side_px)
                    session.px_per_meter = self._px_per_meter
                    self._calibrated = True
                    print(f"[BarTrack] Calibrado: {self._px_per_meter:.1f} px/m")

                # Origem = posição inicial da barra
                origin = self._positions[0] if self._positions else None
                ox = origin.x if origin else cx
                oy = origin.y if origin else cy

                x_m = (cx - ox) / self._px_per_meter
                y_m = (cy - oy) / self._px_per_meter

                # Velocidade
                velocity = 0.0
                if prev_point is not None and self._px_per_meter > 0:
                    dx_m = x_m - prev_point.x_m
                    dy_m = y_m - prev_point.y_m
                    dt   = timestamp - prev_point.timestamp
                    if dt > 0:
                        raw_vel  = np.sqrt(dx_m**2 + dy_m**2) / dt
                        velocity = self._smooth_velocity(raw_vel)

                bp = BarPoint(
                    frame_idx = frame_idx,
                    timestamp = timestamp,
                    x=cx, y=cy,
                    x_m=x_m, y_m=y_m,
                    velocity=velocity,
                    x_px=cx, y_px=cy,
                )
                self._positions.append(bp)
                prev_point = bp

                if self.show_preview:
                    self._draw_overlay(frame, bp, self._positions[-60:], 0)

            if self.show_preview:
                cv2.imshow("BarTrack — pressione Q para sair", frame)
                if cv2.waitKey(1) & 0xFF == ord('q'):
                    break

            # Callback de progresso (para SSE no dashboard)
            if self._progress_cb and frame_idx % 10 == 0:
                total_frames_count = cap.get(cv2.CAP_PROP_FRAME_COUNT)
                total_str = f"/{int(total_frames_count)}" if total_frames_count > 0 else ""
                self._progress_cb(frame_idx, f"Frame {frame_idx}{total_str}...")

            # Callback de frame com preview (para preview em tempo real)
            if self._frame_cb and frame_idx % 5 == 0:
                total_n = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
                bp_now  = self._positions[-1] if self._positions else None
                frame_overlay = frame.copy()
                if bp_now:
                    frame_overlay = self._draw_realtime_overlay(
                        frame_overlay, self._positions[-90:],
                        bp_now.velocity, len(self._positions)
                    )
                pt_dict = None
                if bp_now:
                    pt_dict = {
                        'frame'   : bp_now.frame_idx,
                        't'       : bp_now.timestamp,
                        'x_m'     : bp_now.x_m,
                        'y_m'     : bp_now.y_m,
                        'x_px'    : bp_now.x_px,
                        'y_px'    : bp_now.y_px,
                        'velocity': bp_now.velocity,
                    }
                self._frame_cb(
                    frame_idx, total_n, frame_overlay,
                    pt_dict, len(self._positions)
                )

            frame_idx += 1

        cap.release()
        if self.show_preview:
            cv2.destroyAllWindows()

        # Segmenta reps e calcula métricas
        reps = self._segment_reps(self._positions, fps)
        for rep in reps:
            self._compute_rep_metrics(rep, fps)
        session.reps = reps

        print(f"[BarTrack] Concluído — {len(reps)} reps detectadas em {frame_idx} frames")
        return session
