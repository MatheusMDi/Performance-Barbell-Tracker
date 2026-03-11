"""
bartrack/run.py
Ponto de entrada CLI.

Uso:
    # Arquivo de vídeo
    python run.py --source videos/squat.mp4 --movement "Back Squat" --weight 100

    # Webcam ao vivo
    python run.py --source webcam --movement "Deadlift" --weight 140

    # Só exibir sessões salvas
    python run.py --list
"""

import argparse
import sys
from pathlib import Path

# Garante imports relativos corretos
sys.path.insert(0, str(Path(__file__).parent))

from core.tracker import BarTracker
from core.storage import save_session, export_csv, list_sessions


def parse_args():
    p = argparse.ArgumentParser(
        description="BarTrack — Análise de velocidade e trajetória de barra"
    )
    p.add_argument("--source",    type=str,   help="Caminho do vídeo ou 'webcam'")
    p.add_argument("--movement",  type=str,   default="Squat", help="Nome do movimento")
    p.add_argument("--weight",    type=float, default=0.0,     help="Peso na barra (kg)")
    p.add_argument("--marker-id", type=int,   default=0,       help="ID do marcador ArUco")
    p.add_argument("--marker-size", type=float, default=0.05,  help="Lado do marcador em metros")
    p.add_argument("--no-preview", action="store_true",        help="Desativa janela de preview")
    p.add_argument("--export-csv", action="store_true",        help="Exporta CSV após análise")
    p.add_argument("--list",      action="store_true",         help="Lista sessões salvas")
    return p.parse_args()


def main():
    args = parse_args()

    # ── Listar sessões ────────────────────────────────────────────────────────
    if args.list:
        sessions = list_sessions()
        if not sessions:
            print("Nenhuma sessão salva ainda.")
            return
        print(f"\n{'Data':<22} {'Movimento':<18} {'Peso':>6} {'Reps':>5}")
        print("─" * 56)
        for s in sessions:
            print(f"{s['recorded_at'][:19]:<22} {s['movement']:<18} {s['weight_kg']:>5}kg {s['reps']:>4} reps")
        return

    # ── Processar vídeo ───────────────────────────────────────────────────────
    if not args.source:
        print("Informe --source (caminho do vídeo ou 'webcam'). Use --help para ajuda.")
        sys.exit(1)

    source = 0 if args.source.lower() == "webcam" else args.source

    tracker = BarTracker(
        source              = source,
        movement            = args.movement,
        weight_kg           = args.weight,
        marker_real_size_m  = args.marker_size,
        target_marker_id    = args.marker_id,
        show_preview        = not args.no_preview,
    )

    print(f"\n🏋️  BarTrack | {args.movement} @ {args.weight}kg")
    print("─" * 40)

    session = tracker.process()

    # ── Resumo no terminal ────────────────────────────────────────────────────
    if session.reps:
        print(f"\n{'Rep':<5} {'V.Pico':>8} {'V.Média':>8} {'Amplitude':>10} {'Desvio':>8} {'Dur.':>6}")
        print("─" * 52)
        for r in session.reps:
            print(
                f"{r.rep_number:<5}"
                f"{r.peak_velocity:>7.2f}m/s"
                f"{r.mean_velocity:>7.2f}m/s"
                f"{r.range_of_motion*100:>9.1f}cm"
                f"{r.path_deviation:>7.1f}mm"
                f"{r.duration_s:>5.1f}s"
            )
        peak = max(r.peak_velocity for r in session.reps)
        print(f"\n  Velocidade pico da sessão: {peak:.2f} m/s")
    else:
        print("Nenhuma rep detectada. Verifique o marcador e o vídeo.")

    # ── Salvar ────────────────────────────────────────────────────────────────
    save_session(session)

    if args.export_csv:
        export_csv(session)


if __name__ == "__main__":
    main()
