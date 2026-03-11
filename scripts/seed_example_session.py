"""
scripts/seed_example_session.py
Gera uma sessao ficticia de Back Squat com 8 reps para testar o dashboard.
Executar: python scripts/seed_example_session.py
"""

import json
import math
import sys
import uuid
from datetime import datetime, timedelta
from pathlib import Path

# Adiciona raiz do projeto ao path
ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT))

from config import SESSIONS_DIR

# ── Parametros da sessao de exemplo ───────────────────────────────────────────

ATHLETE     = "Atleta Exemplo"
MOVEMENT    = "Back Squat"
WEIGHT_KG   = 100.0
FPS         = 30.0
RECORDED_AT = (datetime.now() - timedelta(hours=1)).isoformat()

# Velocidades de pico por rep (m/s) — degradacao tipica de fadiga
PEAK_VELS = [0.82, 0.79, 0.75, 0.72, 0.68, 0.63, 0.59, 0.55]

# Amplitude de movimento por rep (m) — ligeira reducao com fadiga
ROMS_CM   = [0.62, 0.61, 0.60, 0.59, 0.58, 0.57, 0.56, 0.55]

# Desvio lateral (mm) — aumenta com fadiga
DEVIATIONS = [3.2, 3.5, 3.8, 4.1, 4.5, 5.0, 5.6, 6.2]

# Duracao de cada rep (s)
DURATIONS  = [1.8, 1.9, 2.0, 2.1, 2.2, 2.3, 2.4, 2.5]


# ── Geracao de pontos sinusoidais por rep ─────────────────────────────────────

def generate_rep_points(rep_num, peak_vel, rom_m, deviation_mm, duration_s, fps,
                         start_frame, start_time, start_x_m=0.0):
    """
    Gera pontos sinusoidais para uma rep.
    Fase descendente: y sobe (em pixels y cresce para baixo -> y_m fica mais positivo)
    Fase ascendente: y volta ao inicio
    """
    n_frames = int(duration_s * fps)
    points = []

    for i in range(n_frames):
        t_local = i / fps
        # Sinusoide completa: 0 -> pi -> 0 (descida e subida)
        phase = math.pi * t_local / duration_s

        # Posicao y: vai ate rom_m no fundo e volta
        y_m = rom_m * math.sin(phase)

        # Velocidade: derivada da sinusoide suavizada por peak_vel
        raw_vel = peak_vel * abs(math.cos(phase - math.pi / 2))
        velocity = max(0.02, raw_vel)

        # Desvio lateral gaussiano leve
        x_m = start_x_m + (deviation_mm / 1000.0) * math.sin(phase * 2 + rep_num * 0.3)

        # Pixels fictícios (escala 200 px/m, origem 320x480)
        PX_PER_M = 200.0
        ORIGIN_X  = 320.0
        ORIGIN_Y  = 200.0
        x_px = ORIGIN_X + x_m * PX_PER_M
        y_px = ORIGIN_Y + y_m * PX_PER_M

        points.append({
            "frame":    start_frame + i,
            "t":        round(start_time + t_local, 4),
            "x_m":      round(x_m, 4),
            "y_m":      round(y_m, 4),
            "x_px":     round(x_px, 1),
            "y_px":     round(y_px, 1),
            "velocity": round(velocity, 4),
        })

    return points


# ── Montagem da sessao ────────────────────────────────────────────────────────

def build_session():
    reps = []
    start_frame = 0
    start_time  = 0.0
    REST_S      = 3.0  # descanso entre reps (frames nao gravados na rep)
    rest_frames = int(REST_S * FPS)

    for idx, (peak_vel, rom_m, dev_mm, dur_s) in enumerate(
        zip(PEAK_VELS, ROMS_CM, DEVIATIONS, DURATIONS), start=1
    ):
        n_frames = int(dur_s * FPS)
        pts = generate_rep_points(
            rep_num    = idx,
            peak_vel   = peak_vel,
            rom_m      = rom_m,
            deviation_mm = dev_mm,
            duration_s = dur_s,
            fps        = FPS,
            start_frame= start_frame,
            start_time = start_time,
        )

        vels = [p["velocity"] for p in pts if p["velocity"] > 0]
        mid  = int(len(vels) * 0.6)

        rep = {
            "rep_number":      idx,
            "start_frame":     start_frame,
            "end_frame":       start_frame + n_frames,
            "peak_velocity":   round(peak_vel, 3),
            "mean_velocity":   round(sum(vels) / len(vels) if vels else 0, 3),
            "concentric_vel":  round(sum(vels[:mid]) / mid if mid else 0, 3),
            "eccentric_vel":   round(sum(vels[mid:]) / len(vels[mid:]) if vels[mid:] else 0, 3),
            "range_of_motion": round(rom_m, 3),
            "duration_s":      round(dur_s, 3),
            "path_deviation":  round(dev_mm, 2),
            "points":          pts,
        }
        reps.append(rep)

        start_frame += n_frames + rest_frames
        start_time  += dur_s + REST_S

    peak_all = max(r["peak_velocity"] for r in reps)

    return {
        "id":           str(uuid.uuid4()),
        "movement":     MOVEMENT,
        "weight_kg":    WEIGHT_KG,
        "fps":          FPS,
        "px_per_meter": 200.0,
        "recorded_at":  RECORDED_AT,
        "athlete":      ATHLETE,
        "notes":        "Sessao de exemplo gerada pelo seed script.",
        "is_pr":        False,
        "reps":         reps,
        "_peak_all":    peak_all,
    }


# ── Salvar no formato UUID/subfolder ─────────────────────────────────────────

def save(data: dict):
    session_id = data["id"]
    peak       = data.pop("_peak_all")

    sdir = SESSIONS_DIR / session_id
    sdir.mkdir(parents=True, exist_ok=True)

    session_file = sdir / "session.json"
    with open(session_file, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)

    # Atualiza index.json
    index_file = SESSIONS_DIR / "index.json"
    if index_file.exists():
        with open(index_file, "r", encoding="utf-8") as f:
            index = json.load(f)
    else:
        index = []

    entry = {
        "id":            session_id,
        "movement":      data["movement"],
        "weight_kg":     data["weight_kg"],
        "recorded_at":   data["recorded_at"],
        "reps":          len(data["reps"]),
        "peak_velocity": round(peak, 3),
        "athlete":       data["athlete"],
        "is_pr":         data["is_pr"],
    }
    index = [i for i in index if i.get("id") != session_id]
    index.insert(0, entry)

    with open(index_file, "w", encoding="utf-8") as f:
        json.dump(index, f, indent=2, ensure_ascii=False)

    return session_id, session_file


# ── Entry point ───────────────────────────────────────────────────────────────

if __name__ == "__main__":
    print("[seed] Gerando sessao de exemplo...")
    data = build_session()
    session_id, path = save(data)
    print(f"[seed] Sessao salva:")
    print(f"       ID   : {session_id}")
    print(f"       Path : {path}")
    print(f"       Reps : {len(data['reps'])} x {MOVEMENT} @ {WEIGHT_KG}kg")
    print(f"[seed] Abra http://127.0.0.1:5000/sessions/{session_id} para visualizar.")
