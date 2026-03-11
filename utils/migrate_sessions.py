"""
bartrack/utils/migrate_sessions.py
Migra sessões no formato antigo (data/sessions/<name>.json) para o novo
formato UUID por subpasta (data/sessions/<uuid>/session.json).

Uso:
    python utils/migrate_sessions.py [--dry-run]
"""

import argparse
import json
import shutil
import sys
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from config import SESSIONS_DIR

INDEX_FILE = SESSIONS_DIR / "index.json"


def _load_index() -> list[dict]:
    if not INDEX_FILE.exists():
        return []
    try:
        with open(INDEX_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return []


def _save_index(index: list[dict]) -> None:
    with open(INDEX_FILE, "w", encoding="utf-8") as f:
        json.dump(index, f, indent=2, ensure_ascii=False)


def migrate(dry_run: bool = False) -> None:
    # Encontra arquivos .json que são sessões antigas (não estão em subpastas)
    old_files = [
        p for p in SESSIONS_DIR.glob("*.json")
        if p.name != "index.json"
    ]

    if not old_files:
        print("Nenhuma sessão antiga encontrada. Nada a migrar.")
        return

    print(f"Encontradas {len(old_files)} sessão(ões) antiga(s) para migrar.")
    index = _load_index()
    migrated_ids = {entry.get("id") for entry in index}

    for old_path in old_files:
        try:
            with open(old_path, "r", encoding="utf-8") as f:
                data = json.load(f)
        except Exception as e:
            print(f"  ERRO ao ler {old_path.name}: {e}")
            continue

        # Gera novo UUID para a sessão
        new_id = str(uuid.uuid4())
        data["id"] = new_id  # injeta campo id se não existia

        new_dir  = SESSIONS_DIR / new_id
        new_file = new_dir / "session.json"

        print(f"  {old_path.name} → {new_id}/session.json", end="")

        if dry_run:
            print("  [DRY-RUN]")
            continue

        new_dir.mkdir(parents=True, exist_ok=True)
        with open(new_file, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2, ensure_ascii=False)

        # Atualiza índice
        reps = data.get("reps", [])
        peak = max((r.get("peak_velocity", 0) for r in reps), default=0.0)
        entry = {
            "id":            new_id,
            "movement":      data.get("movement", ""),
            "weight_kg":     data.get("weight_kg", 0),
            "recorded_at":   data.get("recorded_at", ""),
            "reps":          len(reps),
            "peak_velocity": round(peak, 3),
            "athlete":       data.get("athlete", ""),
            "is_pr":         data.get("is_pr", False),
        }
        if new_id not in migrated_ids:
            index.insert(0, entry)
            migrated_ids.add(new_id)

        # Arquiva o arquivo original (não apaga imediatamente)
        archive_path = old_path.with_suffix(".json.migrated")
        old_path.rename(archive_path)
        print(f"  OK (original renomeado para {archive_path.name})")

    if not dry_run:
        index.sort(key=lambda s: s.get("recorded_at", ""), reverse=True)
        _save_index(index)
        print(f"\nÍndice atualizado com {len(index)} sessão(ões).")
        print("Migração concluída. Arquivos .json.migrated podem ser removidos manualmente.")
    else:
        print("\n[DRY-RUN] Nenhuma alteração foi feita.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Migra sessões antigas para o formato UUID/subpasta.")
    parser.add_argument("--dry-run", action="store_true", help="Simula a migração sem alterar arquivos.")
    args = parser.parse_args()
    migrate(dry_run=args.dry_run)
