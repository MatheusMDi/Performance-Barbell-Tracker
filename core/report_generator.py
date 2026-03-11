"""
bartrack/core/report_generator.py
Geração de relatórios PDF com ReportLab.
- generate_session_report(session_id) → PDF individual de 4 páginas
- generate_athlete_report(athlete, movement, session_ids) → PDF de progressão
"""

import io
import logging
import sys
from datetime import datetime
from pathlib import Path
from typing import Any, Optional

sys.path.insert(0, str(Path(__file__).parent.parent))

logger = logging.getLogger(__name__)

# Importações opcionais — falham graciosamente se ReportLab não instalado
try:
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
    from reportlab.lib.units import cm, mm
    from reportlab.platypus import (
        BaseDocTemplate, Frame, PageTemplate, Paragraph,
        Spacer, Table, TableStyle, HRFlowable, KeepTogether,
    )
    from reportlab.platypus import Image as RLImage
    from reportlab.graphics.shapes import Drawing, Rect, String
    from reportlab.graphics import renderPDF
    _REPORTLAB_OK = True
except ImportError:
    _REPORTLAB_OK = False
    logger.warning("ReportLab não instalado — geração de PDF desativada.")


# ── Paleta ────────────────────────────────────────────────────────────────────

_BG      = colors.HexColor("#1c1c1f")
_ACCENT  = colors.HexColor("#e8ff00")
_SUCCESS = colors.HexColor("#39ff14")
_RED     = colors.HexColor("#ff2d2d")
_DIM     = colors.HexColor("#888899")
_WHITE   = colors.white
_PANEL   = colors.HexColor("#26262c")

W, H = A4   # 595 × 842 pt


# ── Estilos ───────────────────────────────────────────────────────────────────

def _make_styles():
    base = getSampleStyleSheet()
    styles = {
        "title": ParagraphStyle(
            "title", fontName="Helvetica-Bold", fontSize=22,
            textColor=_ACCENT, spaceAfter=4,
        ),
        "subtitle": ParagraphStyle(
            "subtitle", fontName="Helvetica", fontSize=11,
            textColor=_DIM, spaceAfter=12,
        ),
        "section": ParagraphStyle(
            "section", fontName="Helvetica-Bold", fontSize=13,
            textColor=_ACCENT, spaceBefore=14, spaceAfter=6,
        ),
        "body": ParagraphStyle(
            "body", fontName="Helvetica", fontSize=9,
            textColor=_WHITE, leading=13,
        ),
        "kpi_val": ParagraphStyle(
            "kpi_val", fontName="Helvetica-Bold", fontSize=20,
            textColor=_ACCENT, alignment=1,
        ),
        "kpi_lbl": ParagraphStyle(
            "kpi_lbl", fontName="Helvetica", fontSize=8,
            textColor=_DIM, alignment=1,
        ),
        "footer": ParagraphStyle(
            "footer", fontName="Helvetica", fontSize=7,
            textColor=_DIM, alignment=1,
        ),
    }
    return styles


# ── Helpers ───────────────────────────────────────────────────────────────────

def _dark_table_style(header: bool = True) -> TableStyle:
    cmds = [
        ("BACKGROUND", (0, 0), (-1, -1), _PANEL),
        ("TEXTCOLOR",  (0, 0), (-1, -1), _WHITE),
        ("FONTNAME",   (0, 0), (-1, -1), "Helvetica"),
        ("FONTSIZE",   (0, 0), (-1, -1), 8),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [_PANEL, colors.HexColor("#1e1e22")]),
        ("GRID",       (0, 0), (-1, -1), 0.25, colors.HexColor("#3a3a44")),
        ("VALIGN",     (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
        ("LEFTPADDING",   (0, 0), (-1, -1), 6),
    ]
    if header:
        cmds += [
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#2e2e36")),
            ("TEXTCOLOR",  (0, 0), (-1, 0), _ACCENT),
            ("FONTNAME",   (0, 0), (-1, 0), "Helvetica-Bold"),
        ]
    return TableStyle(cmds)


def _page_background(canvas, doc):
    """Fundo escuro + rodapé em todas as páginas."""
    canvas.saveState()
    canvas.setFillColor(_BG)
    canvas.rect(0, 0, W, H, fill=1, stroke=0)
    # Linha de rodapé
    canvas.setStrokeColor(_ACCENT)
    canvas.setLineWidth(0.5)
    canvas.line(2*cm, 1.8*cm, W - 2*cm, 1.8*cm)
    canvas.setFillColor(_DIM)
    canvas.setFont("Helvetica", 7)
    canvas.drawCentredString(
        W / 2, 1.2*cm,
        f"BarTrack VBT · Matheus Diniz – MD DataOps · CNPJ 64.754.714/0001-78 · "
        f"Página {doc.page}"
    )
    canvas.restoreState()


def _kpi_row(kpis: list[tuple[str, str]], styles) -> Table:
    """Linha de cards KPI horizontais."""
    cells = [[
        [Paragraph(val, styles["kpi_val"]), Paragraph(lbl, styles["kpi_lbl"])]
        for val, lbl in kpis
    ]]
    col_w = (W - 4*cm) / len(kpis)
    t = Table(cells, colWidths=[col_w] * len(kpis), rowHeights=[50])
    t.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), _PANEL),
        ("BOX",        (0, 0), (-1, -1), 0.5, colors.HexColor("#3a3a44")),
        ("INNERGRID",  (0, 0), (-1, -1), 0.5, colors.HexColor("#3a3a44")),
        ("VALIGN",     (0, 0), (-1, -1), "MIDDLE"),
        ("ALIGN",      (0, 0), (-1, -1), "CENTER"),
    ]))
    return t


def _velocity_zone_label(v: float) -> str:
    if v >= 1.00: return "Potência Máxima"
    if v >= 0.75: return "Potência"
    if v >= 0.50: return "Força-Velocidade"
    if v >= 0.35: return "Força Máxima"
    return "Força Absoluta"


def _dynamic_analysis(session_data: dict[str, Any]) -> str:
    """Gera parágrafo de análise automática com base nos dados da sessão."""
    reps = session_data.get("reps", [])
    if not reps:
        return "Nenhuma rep detectada nesta sessão."

    peak   = max(r.get("peak_velocity", 0) for r in reps)
    mean   = sum(r.get("mean_velocity", 0) for r in reps) / len(reps)
    zone   = _velocity_zone_label(peak)
    is_pr  = session_data.get("is_pr", False)
    mv     = session_data.get("movement", "")
    wt     = session_data.get("weight_kg", 0)

    vels = [r.get("peak_velocity", 0) for r in reps]
    fatigue = ""
    if len(vels) >= 3:
        drop = (vels[0] - vels[-1]) / (vels[0] or 1) * 100
        if drop > 15:
            fatigue = (f" Houve queda de {drop:.0f}% na velocidade pico entre a 1ª e a "
                       f"última rep, indicando fadiga acumulada.")
        elif drop < -5:
            fatigue = " O atleta apresentou aceleração progressiva ao longo do set — ótima ativação neuromuscular."

    pr_note = " **NOVO RECORDE PESSOAL** neste movimento!" if is_pr else ""

    return (
        f"Sessão de {mv} com {wt} kg. Velocidade pico de {peak:.3f} m/s — zona "
        f"<b>{zone}</b>. Média das reps: {mean:.3f} m/s.{fatigue}{pr_note}"
    )


# ── Relatório individual de sessão ────────────────────────────────────────────

def generate_session_report(session_data: dict[str, Any], output_path: Optional[Path] = None) -> Path:
    """
    Gera PDF de 4 páginas para uma sessão.
    Retorna o Path do arquivo gerado.
    """
    if not _REPORTLAB_OK:
        raise RuntimeError("ReportLab não está instalado. Execute: pip install reportlab")

    session_id = session_data.get("id", "unknown")
    if output_path is None:
        from config import SESSIONS_DIR
        output_path = SESSIONS_DIR / session_id / "exports" / "session_report.pdf"
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)

    styles  = _make_styles()
    reps    = session_data.get("reps", [])
    peak    = max((r.get("peak_velocity", 0) for r in reps), default=0.0)
    mean_v  = sum(r.get("mean_velocity", 0) for r in reps) / len(reps) if reps else 0.0
    mean_rom = sum(r.get("range_of_motion", 0) for r in reps) / len(reps) if reps else 0.0
    mean_dev = sum(r.get("path_deviation", 0) for r in reps) / len(reps) if reps else 0.0

    # Documento
    doc = BaseDocTemplate(
        str(output_path),
        pagesize=A4,
        leftMargin=2*cm, rightMargin=2*cm,
        topMargin=2.5*cm, bottomMargin=2.5*cm,
    )
    frame  = Frame(doc.leftMargin, doc.bottomMargin,
                   doc.width, doc.height, id="main")
    tmpl   = PageTemplate(id="dark", frames=[frame], onPage=_page_background)
    doc.addPageTemplates([tmpl])

    story = []

    # ── Capa / Página 1 ────────────────────────────────────────────────────────
    recorded = session_data.get("recorded_at", "")[:19].replace("T", " ")
    story.append(Paragraph("BARTRACK VBT", styles["title"]))
    story.append(Paragraph(
        f"{session_data.get('movement', '')} · {session_data.get('weight_kg', 0)} kg · "
        f"{recorded} · {session_data.get('athlete', 'Atleta')}",
        styles["subtitle"],
    ))
    story.append(HRFlowable(width="100%", thickness=0.5, color=_ACCENT, spaceAfter=12))

    story.append(_kpi_row([
        (f"{peak:.3f}", "Velocidade Pico (m/s)"),
        (f"{mean_v:.3f}", "Velocidade Média (m/s)"),
        (f"{mean_rom*100:.1f}", "Amplitude Média (cm)"),
        (f"{mean_dev:.1f}", "Desvio Lateral (mm)"),
    ], styles))
    story.append(Spacer(1, 14))

    story.append(Paragraph("Análise Automática", styles["section"]))
    story.append(Paragraph(_dynamic_analysis(session_data), styles["body"]))
    story.append(Spacer(1, 10))

    # Zona VBT
    zone_label = _velocity_zone_label(peak)
    story.append(Paragraph(f"Zona VBT: <b>{zone_label}</b>", styles["body"]))
    story.append(Spacer(1, 14))

    # ── Tabela de reps ─────────────────────────────────────────────────────────
    story.append(Paragraph("Dados por Rep", styles["section"]))
    headers = ["Rep", "V.Pico (m/s)", "V.Média (m/s)", "V.Conc. (m/s)",
               "V.Exc. (m/s)", "ROM (cm)", "Duração (s)", "Desvio (mm)"]
    rows = [headers]
    for r in reps:
        rows.append([
            str(r.get("rep_number", "")),
            f"{r.get('peak_velocity', 0):.3f}",
            f"{r.get('mean_velocity', 0):.3f}",
            f"{r.get('concentric_vel', 0):.3f}",
            f"{r.get('eccentric_vel', 0):.3f}",
            f"{r.get('range_of_motion', 0)*100:.1f}",
            f"{r.get('duration_s', 0):.2f}",
            f"{r.get('path_deviation', 0):.1f}",
        ])
    col_w = (W - 4*cm) / len(headers)
    tbl = Table(rows, colWidths=[col_w] * len(headers))
    tbl.setStyle(_dark_table_style())
    story.append(tbl)
    story.append(Spacer(1, 20))

    # ── Notas ─────────────────────────────────────────────────────────────────
    notes = session_data.get("notes", "")
    if notes:
        story.append(Paragraph("Notas", styles["section"]))
        story.append(Paragraph(notes, styles["body"]))

    doc.build(story)
    logger.info("Relatório de sessão gerado: %s", output_path)
    return output_path


# ── Relatório de progressão do atleta ────────────────────────────────────────

def generate_athlete_report(
    sessions: list[dict[str, Any]],
    athlete: str,
    movement: str,
    output_path: Optional[Path] = None,
) -> Path:
    """
    Gera PDF de progressão para atleta + movimento ao longo de múltiplas sessões.
    sessions deve estar ordenada cronologicamente.
    """
    if not _REPORTLAB_OK:
        raise RuntimeError("ReportLab não está instalado. Execute: pip install reportlab")

    if output_path is None:
        from config import SESSIONS_DIR
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        output_path = SESSIONS_DIR / f"report_{athlete}_{movement}_{ts}.pdf"
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)

    styles = _make_styles()

    doc = BaseDocTemplate(
        str(output_path),
        pagesize=A4,
        leftMargin=2*cm, rightMargin=2*cm,
        topMargin=2.5*cm, bottomMargin=2.5*cm,
    )
    frame = Frame(doc.leftMargin, doc.bottomMargin, doc.width, doc.height, id="main")
    tmpl  = PageTemplate(id="dark", frames=[frame], onPage=_page_background)
    doc.addPageTemplates([tmpl])

    story = []

    story.append(Paragraph("BARTRACK VBT — Progressão", styles["title"]))
    story.append(Paragraph(
        f"Atleta: {athlete} · Movimento: {movement} · {len(sessions)} sessões",
        styles["subtitle"],
    ))
    story.append(HRFlowable(width="100%", thickness=0.5, color=_ACCENT, spaceAfter=12))

    if sessions:
        # KPIs gerais
        all_peaks = [max((r.get("peak_velocity", 0) for r in s.get("reps", [])), default=0.0)
                     for s in sessions]
        best_peak = max(all_peaks) if all_peaks else 0.0
        first_wt  = sessions[0].get("weight_kg", 0)
        last_wt   = sessions[-1].get("weight_kg", 0)
        total_reps = sum(len(s.get("reps", [])) for s in sessions)

        story.append(_kpi_row([
            (f"{best_peak:.3f}", "Melhor V.Pico (m/s)"),
            (f"{len(sessions)}",  "Sessões"),
            (f"{total_reps}",    "Total de Reps"),
            (f"{last_wt} kg",    "Peso Atual"),
        ], styles))
        story.append(Spacer(1, 14))

        # Tabela de evolução por sessão
        story.append(Paragraph("Evolução por Sessão", styles["section"]))
        headers = ["Data", "Peso (kg)", "Reps", "V.Pico (m/s)", "V.Média (m/s)", "PR"]
        rows = [headers]
        for s, pv in zip(sessions, all_peaks):
            reps = s.get("reps", [])
            mean_v = sum(r.get("mean_velocity", 0) for r in reps) / len(reps) if reps else 0.0
            rows.append([
                s.get("recorded_at", "")[:10],
                str(s.get("weight_kg", "")),
                str(len(reps)),
                f"{pv:.3f}",
                f"{mean_v:.3f}",
                "★" if s.get("is_pr") else "",
            ])
        col_w = (W - 4*cm) / len(headers)
        tbl = Table(rows, colWidths=[col_w] * len(headers))
        tbl.setStyle(_dark_table_style())
        story.append(tbl)
        story.append(Spacer(1, 14))

        # Análise de tendência
        if len(all_peaks) >= 2:
            delta = all_peaks[-1] - all_peaks[0]
            trend = "melhora" if delta > 0 else "queda"
            story.append(Paragraph("Tendência de Desempenho", styles["section"]))
            story.append(Paragraph(
                f"Entre a 1ª e a última sessão houve uma <b>{trend} de {abs(delta):.3f} m/s</b> "
                f"na velocidade pico ({all_peaks[0]:.3f} → {all_peaks[-1]:.3f} m/s). "
                f"Carga progressou de {first_wt} kg para {last_wt} kg.",
                styles["body"],
            ))

    doc.build(story)
    logger.info("Relatório de atleta gerado: %s", output_path)
    return output_path
