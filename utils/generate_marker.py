"""
bartrack/utils/generate_marker.py
Gera e salva marcadores ArUco prontos para imprimir.

Uso:
    python utils/generate_marker.py --id 0 --size 200
"""

import sys
import argparse
from pathlib import Path

import cv2
import cv2.aruco as aruco
import numpy as np


def generate_marker(marker_id: int = 0, size_px: int = 200, output_dir: str = ".") -> Path:
    aruco_dict = aruco.getPredefinedDictionary(aruco.DICT_4X4_50)
    img        = np.zeros((size_px, size_px), dtype=np.uint8)
    marker_img = aruco.generateImageMarker(aruco_dict, marker_id, size_px, img, 1)

    # Adiciona borda branca (facilita detecção)
    border     = size_px // 8
    final      = cv2.copyMakeBorder(marker_img, border, border, border, border,
                                     cv2.BORDER_CONSTANT, value=255)

    out_path   = Path(output_dir) / f"aruco_4x4_id{marker_id}.png"
    cv2.imwrite(str(out_path), final)
    print(f"✅ Marcador ID {marker_id} salvo em: {out_path}")
    print(f"   Imprima em tamanho real. Recomendado: 5cm x 5cm")
    print(f"   Cole na barra paralelo ao chão.")
    return out_path


if __name__ == "__main__":
    p = argparse.ArgumentParser(description="Gera marcador ArUco para impressão")
    p.add_argument("--id",   type=int, default=0,   help="ID do marcador (0-49)")
    p.add_argument("--size", type=int, default=300,  help="Tamanho em pixels da imagem gerada")
    p.add_argument("--out",  type=str, default=".",  help="Diretório de saída")
    args = p.parse_args()
    generate_marker(args.id, args.size, args.out)
