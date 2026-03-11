"""
bartrack/core/utils.py
Utilitários de vídeo compartilhados — FPS seguro e VideoWriter robusto.
"""

import math
from fractions import Fraction
from pathlib import Path
from typing import Optional

import cv2

# FPS padrões aceitos por MPEG4 / H264 (denominador de timebase <= 65535)
STANDARD_FPS = [24, 25, 29.97, 30, 48, 50, 59.94, 60, 90, 120, 240]


def get_safe_fps(cap: cv2.VideoCapture, fallback: float = 30.0) -> float:
    """
    Lê o FPS do VideoCapture e arredonda para o padrão mais próximo.
    Garante denominador de timebase <= 65535 (requisito MPEG4).
    """
    raw_fps = cap.get(cv2.CAP_PROP_FPS)
    if raw_fps <= 0 or math.isnan(raw_fps) or math.isinf(raw_fps):
        return fallback

    # Arredondar para FPS padrão mais próximo
    closest = min(STANDARD_FPS, key=lambda f: abs(f - raw_fps))

    # Verificar se o denominador do timebase está dentro do limite
    tb = Fraction(1, 1) / Fraction(closest).limit_denominator(65535)
    if tb.denominator <= 65535:
        return float(closest)

    return fallback


def get_video_writer(
    output_path: "str | Path",
    fps: float,
    width: int,
    height: int,
    try_codecs: Optional[list[str]] = None,
) -> tuple[cv2.VideoWriter, str]:
    """
    Cria um VideoWriter tentando múltiplos codecs em ordem de preferência.
    Usa FPS inteiro arredondado para garantir compatibilidade.

    Retorna (writer, actual_output_path) — o path pode ter extensão ajustada
    se o codec escolhido exigir .avi em vez de .mp4.
    """
    output_path = Path(output_path)
    safe_fps    = int(round(fps))  # inteiro — mais compatível com todos os codecs
    codecs      = try_codecs or ["avc1", "H264", "mp4v", "XVID", "MJPG"]
    extensions  = {
        "avc1": ".mp4",
        "H264": ".mp4",
        "mp4v": ".mp4",
        "XVID": ".avi",
        "MJPG": ".avi",
    }

    base = str(output_path.with_suffix(""))

    for codec in codecs:
        ext    = extensions.get(codec, ".mp4")
        path   = base + ext
        fourcc = cv2.VideoWriter_fourcc(*codec)
        writer = cv2.VideoWriter(path, fourcc, safe_fps, (width, height))

        if not writer.isOpened():
            writer.release()
            continue

        # isOpened() pode retornar True mesmo com codec quebrado (libopenh264).
        # Validar escrevendo um frame preto de teste e verificando o arquivo.
        test_frame = __import__('numpy').zeros((height, width, 3), dtype='uint8')
        writer.write(test_frame)
        writer.release()

        # Confirmar que o arquivo foi criado e tem dados reais
        p = Path(path)
        if p.exists() and p.stat().st_size > 1024:
            # Re-abrir para uso real
            writer = cv2.VideoWriter(path, fourcc, safe_fps, (width, height))
            if writer.isOpened():
                print(f"[VideoWriter] Codec '{codec}' validado — {safe_fps} fps — {path}")
                return writer, path
            writer.release()

        # Arquivo vazio ou inválido — codec falhou silenciosamente
        p.unlink(missing_ok=True)

    raise RuntimeError(
        "Nenhum codec funcionou para criar o vídeo de saída. "
        "Instale o ffmpeg: https://ffmpeg.org/download.html"
    )
