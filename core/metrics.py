"""
bartrack/core/metrics.py
Cálculos de métricas VBT: força estimada, potência, 1RM e zonas de velocidade.
"""

import logging
import math
from typing import Optional

logger = logging.getLogger(__name__)

# Gravidade padrão (m/s²)
_G = 9.81

# Coeficientes carga-velocidade por movimento (literatura VBT)
# v1RM = velocidade a 1RM, v0 = velocidade a carga zero (extrapolada)
_LOAD_VELOCITY_COEFFS: dict[str, dict[str, float]] = {
    "Back Squat":    {"v1RM": 0.30, "v0": 1.30},
    "Front Squat":   {"v1RM": 0.30, "v0": 1.30},
    "Overhead Squat":{"v1RM": 0.30, "v0": 1.30},
    "Deadlift":      {"v1RM": 0.25, "v0": 1.10},
    "Romanian Deadlift (RDL)": {"v1RM": 0.25, "v0": 1.10},
    "Sumo Deadlift": {"v1RM": 0.25, "v0": 1.10},
    "Clean":         {"v1RM": 0.65, "v0": 1.40},
    "Power Clean":   {"v1RM": 0.65, "v0": 1.40},
    "Hang Clean":    {"v1RM": 0.65, "v0": 1.40},
    "Hang Power Clean": {"v1RM": 0.65, "v0": 1.40},
    "Snatch":        {"v1RM": 0.70, "v0": 1.50},
    "Power Snatch":  {"v1RM": 0.70, "v0": 1.50},
    "Hang Snatch":   {"v1RM": 0.70, "v0": 1.50},
    "Hang Power Snatch": {"v1RM": 0.70, "v0": 1.50},
    "Clean & Jerk":  {"v1RM": 0.65, "v0": 1.40},
    "Push Jerk":     {"v1RM": 0.55, "v0": 1.35},
    "Split Jerk":    {"v1RM": 0.55, "v0": 1.35},
    "Push Press":    {"v1RM": 0.45, "v0": 1.25},
    "Strict Press":  {"v1RM": 0.20, "v0": 1.05},
    "Bench Press":   {"v1RM": 0.17, "v0": 1.00},
    "Thruster":      {"v1RM": 0.50, "v0": 1.35},
}

# Coeficientes padrão para movimentos não mapeados
_DEFAULT_COEFFS: dict[str, float] = {"v1RM": 0.30, "v0": 1.20}


def estimate_force(
    mass_kg: float,
    velocities: list[float],
    fps: float,
) -> list[float]:
    """
    Estima força em Newtons usando F = m × a + m × g.

    A aceleração é calculada por diferenciação numérica das velocidades
    (derivada central). O componente gravitacional (m × g) representa a
    força necessária para vencer a gravidade.

    Args:
        mass_kg:    Massa total em kg (barra + anilhas).
        velocities: Lista de velocidades em m/s, uma por frame.
        fps:        Taxa de frames por segundo do vídeo.

    Returns:
        Lista de forças estimadas em Newtons, mesmo comprimento que
        ``velocities``.
    """
    if not velocities:
        return []

    n = len(velocities)
    dt = 1.0 / fps
    forces: list[float] = []

    for i in range(n):
        # Derivada central quando possível; forward/backward nas bordas
        if i == 0:
            accel = (velocities[1] - velocities[0]) / dt if n > 1 else 0.0
        elif i == n - 1:
            accel = (velocities[-1] - velocities[-2]) / dt
        else:
            accel = (velocities[i + 1] - velocities[i - 1]) / (2 * dt)

        force = mass_kg * (accel + _G)
        forces.append(round(force, 2))

    return forces


def estimate_power(
    forces: list[float],
    velocities: list[float],
) -> list[float]:
    """
    Estima potência em Watts: P = F × v.

    Args:
        forces:     Lista de forças em Newtons.
        velocities: Lista de velocidades em m/s (mesmo comprimento).

    Returns:
        Lista de potências em Watts.
    """
    if len(forces) != len(velocities):
        logger.warning(
            "estimate_power: comprimentos diferentes (%d vs %d)",
            len(forces),
            len(velocities),
        )
    return [
        round(f * v, 2)
        for f, v in zip(forces, velocities)
    ]


def estimate_1rm_brzycki(
    weight_kg: float,
    peak_velocity: float,
    movement: str,
) -> float:
    """
    Estimativa de 1RM baseada na curva carga-velocidade (Brzycki adaptado VBT).

    Fórmula:
        1RM = peso × (v0 - v1RM) / (v0 - peak_velocity)

    Args:
        weight_kg:     Peso utilizado na série (kg).
        peak_velocity: Velocidade pico da série (m/s).
        movement:      Nome do movimento (chave em _LOAD_VELOCITY_COEFFS).

    Returns:
        1RM estimado em kg, arredondado em 0.5 kg.
        Retorna 0.0 se peak_velocity >= v0 (evita divisão por zero).
    """
    coeffs = _LOAD_VELOCITY_COEFFS.get(movement, _DEFAULT_COEFFS)
    v0   = coeffs["v0"]
    v1rm = coeffs["v1RM"]

    if peak_velocity >= v0:
        logger.debug(
            "estimate_1rm_brzycki: peak_velocity (%.3f) >= v0 (%.3f) para %s",
            peak_velocity, v0, movement,
        )
        return 0.0

    denominator = v0 - peak_velocity
    if denominator <= 0:
        return 0.0

    raw = weight_kg * (v0 - v1rm) / denominator
    # Arredonda ao 0.5 kg mais próximo
    return round(raw * 2) / 2


def velocity_zone(velocity: float) -> dict[str, str]:
    """
    Classifica uma velocidade em zona de treinamento VBT.

    Args:
        velocity: Velocidade em m/s.

    Returns:
        Dicionário com chaves ``zone``, ``color`` e ``description``.
    """
    if velocity > 1.00:
        return {
            "zone":        "Potência Máxima",
            "color":       "#e8ff00",
            "description": "Exercícios balísticos, 30-45% 1RM",
        }
    elif velocity >= 0.75:
        return {
            "zone":        "Potência",
            "color":       "#00c8ff",
            "description": "Speed-strength, 45-55% 1RM",
        }
    elif velocity >= 0.50:
        return {
            "zone":        "Força-Velocidade",
            "color":       "#f5a623",
            "description": "55-70% 1RM",
        }
    elif velocity >= 0.35:
        return {
            "zone":        "Força Máxima",
            "color":       "#ff8c00",
            "description": "70-90% 1RM",
        }
    else:
        return {
            "zone":        "Força Absoluta",
            "color":       "#ff2d2d",
            "description": ">90% 1RM — próximo de falha",
        }


def consistency_score(velocities: list[float]) -> float:
    """
    Calcula score de consistência de 0 a 100 baseado no CV das velocidades.

    CV (coeficiente de variação) = desvio padrão / média.
    Score 100 = CV = 0% (reps idênticas).
    Score 0   = CV >= 30%.

    Args:
        velocities: Lista de velocidades pico por rep (m/s).

    Returns:
        Float no intervalo [0, 100].
    """
    if len(velocities) < 2:
        return 100.0

    mean = sum(velocities) / len(velocities)
    if mean == 0:
        return 0.0

    variance = sum((v - mean) ** 2 for v in velocities) / len(velocities)
    std = math.sqrt(variance)
    cv = std / mean  # 0 a ∞

    # Mapeia CV para [0, 100]: CV=0 → 100, CV≥0.30 → 0
    score = max(0.0, 100.0 * (1 - cv / 0.30))
    return round(score, 1)
