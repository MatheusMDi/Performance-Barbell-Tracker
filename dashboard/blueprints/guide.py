"""
bartrack/dashboard/blueprints/guide.py
Blueprint para o guia de uso (/guide).
"""

import logging
import sys
from pathlib import Path

from flask import Blueprint, render_template, send_file, request
import cv2
import cv2.aruco as aruco
import numpy as np
import io

sys.path.insert(0, str(Path(__file__).parent.parent.parent))

logger = logging.getLogger(__name__)

guide_bp = Blueprint(
    "guide",
    __name__,
    url_prefix="/guide",
    template_folder="../templates",
)


@guide_bp.route("/", methods=["GET"])
def index() -> str:
    """Página do guia de uso."""
    return render_template("guide.html")


@guide_bp.route("/api/marker/download", methods=["GET"])
def download_marker():
    """
    Gera e faz download do marcador ArUco como PNG.
    Query params: id (int, default 0), size (int px, default 300)
    """
    marker_id  = int(request.args.get("id", 0))
    size_px    = min(int(request.args.get("size", 300)), 1000)

    aruco_dict = aruco.getPredefinedDictionary(aruco.DICT_4X4_50)
    img        = np.zeros((size_px, size_px), dtype=np.uint8)
    marker_img = aruco.generateImageMarker(aruco_dict, marker_id, size_px, img, 1)

    border    = size_px // 8
    final     = cv2.copyMakeBorder(
        marker_img, border, border, border, border,
        cv2.BORDER_CONSTANT, value=255,
    )

    _, buf = cv2.imencode(".png", final)
    buf_io = io.BytesIO(buf.tobytes())
    buf_io.seek(0)

    return send_file(
        buf_io,
        mimetype="image/png",
        as_attachment=True,
        download_name=f"aruco_4x4_id{marker_id}.png",
    )
