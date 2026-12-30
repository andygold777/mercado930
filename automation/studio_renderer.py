#!/usr/bin/env python3
"""
Mercado 930 / Andrew Trades Daily — Studio Shorts Renderer (ES & EN).

Renders 1080x1920 @ 30fps studio-quality vertical Shorts using Andres's real
5-second likeness clips (never generic AI-generated people), followed by a
candle-by-candle animated SPX 9:30 NY Open chart, 1% risk formula card,
word-by-word kinetic captions synced to Edge-TTS WordBoundary timings,
studio audio mix normalized to -14.0 LUFS, and an editorial cover PNG.

Usage:
  python3 automation/studio_renderer.py --lang es --out-dir output/shorts
  python3 automation/studio_renderer.py --lang en --out-dir output/shorts
"""
from __future__ import annotations

import argparse
import asyncio
import datetime as dt
import json
import math
import os
import re
import shutil
import subprocess
import sys
import wave
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import numpy as np
from PIL import Image, ImageDraw, ImageFont

HERE = Path(__file__).resolve().parent
REPO = HERE.parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import documentary_craft as dc

AST_TZ = ZoneInfo("America/Puerto_Rico")

W, H = 1080, 1920
FPS = 30
SR = 48000
MAX_HOOK_CLIP_S = 4.65

ANDRES_CLIP_NAMES = (
    "loop_office_focus.mp4",
    "loop_confident.mp4",
    "loop_hook.mp4",
    "loop_analytical.mp4",
)
DEFAULT_REPO_CLIPS_DIR = REPO / "assets" / "andres_clips"
FALLBACK_WORKSPACE_CLIPS_DIR = Path("/workspace/andres-reference/clips_5s")

# Colors (Obsidian & French Vintage Art Deco Gold)
C_GOLD = (218, 179, 72)
C_GOLD_HI = (245, 206, 88)
C_WHITE = (248, 250, 252)
C_MUTED = (156, 168, 188)
C_GREEN = (34, 197, 94)
C_GREEN_HI = (74, 222, 128)
C_RED = (239, 68, 68)
C_RED_HI = (248, 113, 113)

# SPX 9:30 NY Open candle geometry (open, high, low, close, phase, phase_pos)
# phase in {"spike", "pullback", "risk"} and phase_pos in [0.0, 1.0]
RAW_CANDLES: tuple[tuple[float, float, float, float, str, float], ...] = (
    # Opening build + initial 9:30 spike
    (5921.0, 5923.2, 5919.8, 5922.4, "spike", 0.00),
    (5922.4, 5923.8, 5920.6, 5921.5, "spike", 0.05),
    (5921.5, 5924.1, 5920.9, 5923.3, "spike", 0.10),
    (5923.3, 5925.0, 5922.2, 5924.4, "spike", 0.15),
    (5924.4, 5930.8, 5924.0, 5930.0, "spike", 0.21),
    (5930.0, 5936.5, 5929.4, 5935.6, "spike", 0.28),
    (5935.6, 5941.8, 5934.8, 5940.9, "spike", 0.35),
    (5940.9, 5946.4, 5940.2, 5945.2, "spike", 0.42),
    (5945.2, 5948.4, 5944.0, 5946.8, "spike", 0.49),
    (5946.8, 5949.2, 5941.2, 5942.0, "spike", 0.58),
    # Controlled pullback into ATM zone + confirmation
    (5942.0, 5943.1, 5937.4, 5938.2, "pullback", 0.02),
    (5938.2, 5939.5, 5934.5, 5935.4, "pullback", 0.10),
    (5935.4, 5936.8, 5931.6, 5932.5, "pullback", 0.18),
    (5932.5, 5933.9, 5928.8, 5929.6, "pullback", 0.27),
    (5929.6, 5930.8, 5926.4, 5927.5, "pullback", 0.37),
    (5927.5, 5929.8, 5924.8, 5929.2, "pullback", 0.48),
    (5929.2, 5935.8, 5928.7, 5935.1, "pullback", 0.62),
    # Continuation while 1% risk formula card slides in
    (5935.1, 5940.2, 5934.2, 5939.4, "risk", 0.00),
    (5939.4, 5943.6, 5938.5, 5942.8, "risk", 0.10),
    (5942.8, 5946.9, 5941.8, 5946.2, "risk", 0.22),
    (5946.2, 5950.4, 5945.5, 5949.6, "risk", 0.35),
    (5949.6, 5953.2, 5948.4, 5952.4, "risk", 0.50),
    (5952.4, 5955.8, 5951.2, 5954.8, "risk", 0.66),
    (5954.8, 5957.2, 5953.6, 5956.4, "risk", 0.82),
)

CHART_X0, CHART_Y0 = 56, 264
CHART_W, CHART_H = 968, 868
PLOT_X0, PLOT_X1 = CHART_X0 + 36, CHART_X0 + CHART_W - 118
PLOT_Y0, PLOT_Y1 = CHART_Y0 + 62, CHART_Y0 + CHART_H - 64
P_MIN, P_MAX = 5915.0, 5959.0

STUDIO_CONFIG: dict[str, dict[str, Any]] = {
    "es": {
        "lang": "es",
        "voice": "es-MX-JorgeNeural",
        "rate": "+7%",
        "series_label": "RECAP 9:30 NY",
        "handle": "@mercado930",
        "chart_pill_left": "SPX · 9:30 NY",
        "chart_pill_right_early": "NAS100 CONFIRMADO",
        "chart_pill_right_late": "NAS100 · US30 ALINEADOS",
        "trap_pill": "NO PERSIGAS LA PRIMERA VELA",
        "atm_pill": "ZONA ATM DE RETROCESO",
        "stop_pill": "STOP BAJO ESTRUCTURA",
        "entry_pill": "ENTRADA LIMPIA",
        "risk_eyebrow": "GESTIÓN DE RIESGO DISCIPLINADA",
        "risk_big": "RIESGO MÁX: 1.0%",
        "risk_formula": "LOTAJE = RIESGO ($) / DISTANCIA STOP",
        "cta_title_1": "CALCULA",
        "cta_title_2": "TU 1%",
        "cta_sub": "SPX  ·  NAS100  ·  US30  ·  RIESGO MÁX 1%",
        "cta_button": "EN EL PERFIL · @mercado930",
        "disclaimer": "Solo educativo.",
        "cover_sub": "SPX 9:30 NY  ·  ZONA ATM  ·  RIESGO MÁX 1%",
        "episodes": [
            {
                "id": "es_ep01_retroceso",
                "topic": "spx_pairing",
                "hook_id": "studio_es_retroceso_930",
                "cover_h1": "ESPERA EL",
                "cover_h2": "RETROCESO",
                "summary_bullets": [
                    "No persigas la primera vela de las 9:30 NY en SPX.",
                    "Espera el retroceso a zona ATM con NAS100 y US30 alineados.",
                    "Calcula el lotaje antes del clic: LOTAJE = RIESGO ($) / DISTANCIA STOP (máximo 1%).",
                ],
                "scenes": [
                    {
                        "id": "hook",
                        "text": "Si persigues la primera vela de las nueve y media, entregas liquidez.",
                        "pause_after": 0.20,
                    },
                    {
                        "id": "spike",
                        "text": "En SPX la campana barre niveles rápidos y atrapa a quien entra por impulso.",
                        "pause_after": 0.22,
                    },
                    {
                        "id": "pullback",
                        "text": "Espera el retroceso a zona ATM y confirma con NAS100 y US30 antes de entrar.",
                        "pause_after": 0.22,
                    },
                    {
                        "id": "risk",
                        "text": "Define tu stop bajo estructura y limita el riesgo al uno por ciento con la fórmula de lotaje.",
                        "pause_after": 0.24,
                    },
                    {
                        "id": "cta",
                        "text": "La calculadora del uno por ciento está en el perfil de Mercado 930. Solo educativo.",
                        "pause_after": 0.35,
                    },
                ],
            },
            {
                "id": "es_ep02_emparejamiento",
                "topic": "spx_pairing",
                "hook_id": "studio_es_emparejamiento_indices",
                "cover_h1": "CONFIRMA CON",
                "cover_h2": "NAS100 Y US30",
                "summary_bullets": [
                    "Leer SPX aislado en la apertura de las 9:30 NY expone a barridas falsas.",
                    "Confirma dirección con NAS100 y US30 antes de ejecutar en zona ATM.",
                    "Aplica la regla del 1%: LOTAJE = RIESGO ($) / DISTANCIA STOP.",
                ],
                "scenes": [
                    {
                        "id": "hook",
                        "text": "Operar SPX solo a las nueve y media es caminar a ciegas en la apertura.",
                        "pause_after": 0.20,
                    },
                    {
                        "id": "spike",
                        "text": "El primer impulso suele ser un barrido para limpiar órdenes mal ubicadas.",
                        "pause_after": 0.22,
                    },
                    {
                        "id": "pullback",
                        "text": "Cuando SPX retrocede a zona ATM y NAS100 con US30 acompañan, la lectura es limpia.",
                        "pause_after": 0.22,
                    },
                    {
                        "id": "risk",
                        "text": "Ajusta tu lotaje dividiendo el uno por ciento de riesgo entre la distancia al stop.",
                        "pause_after": 0.24,
                    },
                    {
                        "id": "cta",
                        "text": "Abre la calculadora en el perfil y sigue el mapa diario en Mercado 930. Solo educativo.",
                        "pause_after": 0.35,
                    },
                ],
            },
            {
                "id": "es_ep03_regla_1_porciento",
                "topic": "risk_1pct",
                "hook_id": "studio_es_regla_uno_porciento",
                "cover_h1": "REGLA DEL",
                "cover_h2": "1% EN SPX",
                "summary_bullets": [
                    "Un lote fijo en la apertura de las 9:30 NY destruye la consistencia.",
                    "Espera estructura en zona ATM y coloca el stop donde invalida la idea.",
                    "Usa LOTAJE = RIESGO ($) / DISTANCIA STOP para limitar cada sesión al 1%.",
                ],
                "scenes": [
                    {
                        "id": "hook",
                        "text": "El error que más cuentas quema a las nueve y media es usar lote fijo.",
                        "pause_after": 0.20,
                    },
                    {
                        "id": "spike",
                        "text": "En la primera vela la volatilidad crece y un stop normal cuesta el triple.",
                        "pause_after": 0.22,
                    },
                    {
                        "id": "pullback",
                        "text": "Deja pasar el barrido, espera el retroceso ATM y confirma con NAS100 y US30.",
                        "pause_after": 0.22,
                    },
                    {
                        "id": "risk",
                        "text": "Mide tu stop bajo estructura y calcula tu lotaje para arriesgar máximo uno por ciento.",
                        "pause_after": 0.24,
                    },
                    {
                        "id": "cta",
                        "text": "Tienes la calculadora gratuita en el perfil de Mercado 930. Solo educativo.",
                        "pause_after": 0.35,
                    },
                ],
            },
            {
                "id": "es_ep04_trampa_apertura",
                "topic": "opening_trap",
                "hook_id": "studio_es_trampa_930",
                "cover_h1": "EVITA LA",
                "cover_h2": "TRAMPA 9:30",
                "summary_bullets": [
                    "La primera vela de las 9:30 NY busca liquidez antes de marcar tendencia real.",
                    "La confirmación limpia llega tras el retroceso a zona ATM con NAS100 y US30.",
                    "Protege tu capital con stop bajo estructura y riesgo máximo del 1%.",
                ],
                "scenes": [
                    {
                        "id": "hook",
                        "text": "La apertura de las nueve y media no premia al más rápido, premia al paciente.",
                        "pause_after": 0.20,
                    },
                    {
                        "id": "spike",
                        "text": "Primero llega el impulso que atrapa entradas tardías en el extremo de la vela.",
                        "pause_after": 0.22,
                    },
                    {
                        "id": "pullback",
                        "text": "Después el precio regresa a zona ATM y ahí NAS100 con US30 confirman la dirección.",
                        "pause_after": 0.22,
                    },
                    {
                        "id": "risk",
                        "text": "Con el stop claro y el uno por ciento medido, operas con plan y sin ansiedad.",
                        "pause_after": 0.24,
                    },
                    {
                        "id": "cta",
                        "text": "Usa la calculadora del uno por ciento en el perfil de Mercado 930. Solo educativo.",
                        "pause_after": 0.35,
                    },
                ],
            },
            {
                "id": "es_ep04_paradoja_apertura",
                "topic": "spx_pairing",
                "hook_id": "studio_es_paradoja_930",
                "narrative_arc": "contradiction_question_90w",
                "cover_h1": "LA PARADOJA",
                "cover_h2": "DE LAS 9:30",
                "summary_bullets": [
                    "La primera vela de las 9:30 NY suele parecer la más clara y es la que más cuentas drena.",
                    "Espera el retroceso a zona ATM con NAS100 y US30 confirmando antes de arriesgar el 1%.",
                    "Calcula el lotaje exacto: LOTAJE = RIESGO ($) / DISTANCIA STOP.",
                ],
                "scenes": [
                    {
                        "id": "hook",
                        "text": "A las nueve y media la vela más grande parece la más segura, pero es la que más stops barre.",
                        "pause_after": 0.20,
                    },
                    {
                        "id": "spike",
                        "text": "¿Por qué tantos entran justo en el extremo cuando el precio ya corrió?",
                        "pause_after": 0.22,
                    },
                    {
                        "id": "pullback",
                        "text": "El mercado primero limpia liquidez y después regresa a zona ATM con NAS100 y US30 alineados.",
                        "pause_after": 0.22,
                    },
                    {
                        "id": "risk",
                        "text": "Con tu stop bajo estructura y el uno por ciento medido, dejas de perseguir impulsos.",
                        "pause_after": 0.24,
                    },
                    {
                        "id": "cta",
                        "text": "¿Esperas el retroceso o persigues la campana? Calculadora en el perfil. Solo educativo.",
                        "pause_after": 0.35,
                    },
                ],
            },
        ],
    },
    "en": {
        "lang": "en",
        "voice": "en-US-AndrewNeural",
        "rate": "+8%",
        "series_label": "NY OPEN PLAYBOOK",
        "handle": "@andrewtradesdaily",
        "chart_pill_left": "SPX · 9:30 NY OPEN",
        "chart_pill_right_early": "NAS100 CONFIRMED",
        "chart_pill_right_late": "NAS100 · US30 ALIGNED",
        "trap_pill": "DON'T CHASE THE FIRST SPIKE",
        "atm_pill": "ATM PULLBACK ZONE",
        "stop_pill": "STOP BELOW STRUCTURE",
        "entry_pill": "CLEAN ENTRY",
        "risk_eyebrow": "DISCIPLINED POSITION SIZING",
        "risk_big": "MAX RISK: 1.0%",
        "risk_formula": "LOT SIZE = RISK ($) / STOP DISTANCE",
        "cta_title_1": "CALCULATE",
        "cta_title_2": "YOUR 1%",
        "cta_sub": "SPX  ·  NAS100  ·  US30  ·  1% MAX RISK",
        "cta_button": "LINK IN BIO · @andrewtradesdaily",
        "disclaimer": "Educational only.",
        "cover_sub": "SPX 9:30 NY OPEN  ·  ATM ZONE  ·  1% MAX RISK",
        "episodes": [
            {
                "id": "en_ep01_pullback",
                "topic": "spx_pairing",
                "hook_id": "studio_en_wait_pullback",
                "cover_h1": "WAIT FOR THE",
                "cover_h2": "PULLBACK",
                "summary_bullets": [
                    "Don't chase the first 9:30 NY spike on SPX.",
                    "Wait for the ATM pullback zone with NAS100 and US30 aligned.",
                    "Size every trade before clicking: LOT SIZE = RISK ($) / STOP DISTANCE (1% max).",
                ],
                "scenes": [
                    {
                        "id": "hook",
                        "text": "Stop chasing the first 9:30 candle on SPX.",
                        "pause_after": 0.22,
                    },
                    {
                        "id": "spike",
                        "text": "At the New York open, the first burst sweeps liquidity and traps late buyers.",
                        "pause_after": 0.22,
                    },
                    {
                        "id": "pullback",
                        "text": "Wait for price to pull back into the ATM zone while NAS100 and US30 confirm.",
                        "pause_after": 0.22,
                    },
                    {
                        "id": "risk",
                        "text": "Place your stop below structure and cap risk at one percent with exact lot sizing.",
                        "pause_after": 0.24,
                    },
                    {
                        "id": "cta",
                        "text": "Grab the free 1% calculator in my bio and follow for daily NY open breakdowns. Educational only.",
                        "pause_after": 0.35,
                    },
                ],
            },
            {
                "id": "en_ep02_pairing",
                "topic": "spx_pairing",
                "hook_id": "studio_en_pair_indices",
                "cover_h1": "PAIR SPX WITH",
                "cover_h2": "NAS100 · US30",
                "summary_bullets": [
                    "Trading SPX alone at 9:30 NY hides early divergence.",
                    "Confirm the ATM pullback with NAS100 and US30 moving in sync.",
                    "Cap every setup at 1%: LOT SIZE = RISK ($) / STOP DISTANCE.",
                ],
                "scenes": [
                    {
                        "id": "hook",
                        "text": "Trading SPX alone at 9:30 is why fake breakouts catch you.",
                        "pause_after": 0.22,
                    },
                    {
                        "id": "spike",
                        "text": "The opening bell spikes fast, sweeping stops before real direction settles.",
                        "pause_after": 0.22,
                    },
                    {
                        "id": "pullback",
                        "text": "Let SPX pull back to the ATM zone and check that NAS100 and US30 align.",
                        "pause_after": 0.22,
                    },
                    {
                        "id": "risk",
                        "text": "Set your stop under structure and divide one percent risk by stop distance.",
                        "pause_after": 0.24,
                    },
                    {
                        "id": "cta",
                        "text": "Use the free 1% risk calculator linked in bio. Educational only.",
                        "pause_after": 0.35,
                    },
                ],
            },
            {
                "id": "en_ep03_one_percent",
                "topic": "risk_1pct",
                "hook_id": "studio_en_one_percent_rule",
                "cover_h1": "THE 1% RULE",
                "cover_h2": "FOR NY OPEN",
                "summary_bullets": [
                    "Fixed lot sizes break accounts when 9:30 volatility expands.",
                    "Wait for the ATM pullback structure and define invalidation first.",
                    "Apply LOT SIZE = RISK ($) / STOP DISTANCE on SPX, NAS100, and US30.",
                ],
                "scenes": [
                    {
                        "id": "hook",
                        "text": "Fixed lot sizes at the 9:30 open quietly wreck good setups.",
                        "pause_after": 0.22,
                    },
                    {
                        "id": "spike",
                        "text": "Opening volatility widens candles fast, turning a normal stop into an oversized loss.",
                        "pause_after": 0.22,
                    },
                    {
                        "id": "pullback",
                        "text": "Skip the first spike, wait for the ATM pullback, and confirm with NAS100 and US30.",
                        "pause_after": 0.22,
                    },
                    {
                        "id": "risk",
                        "text": "Measure stop distance below structure and size every trade to one percent max risk.",
                        "pause_after": 0.24,
                    },
                    {
                        "id": "cta",
                        "text": "The free 1% lot-size calculator is in my bio. Educational only.",
                        "pause_after": 0.35,
                    },
                ],
            },
            {
                "id": "en_ep04_opening_trap",
                "topic": "opening_trap",
                "hook_id": "studio_en_avoid_930_trap",
                "cover_h1": "AVOID THE",
                "cover_h2": "9:30 TRAP",
                "summary_bullets": [
                    "The 9:30 NY open rewards patience, not the fastest click.",
                    "Let the initial sweep finish, then look for a clean ATM pullback entry.",
                    "Protect capital with structure stops and a strict 1% risk cap.",
                ],
                "scenes": [
                    {
                        "id": "hook",
                        "text": "The 9:30 open does not pay the fastest click. It pays patience.",
                        "pause_after": 0.22,
                    },
                    {
                        "id": "spike",
                        "text": "The first push clears liquidity at the highs and punishes impulse entries.",
                        "pause_after": 0.22,
                    },
                    {
                        "id": "pullback",
                        "text": "Wait for the retest into the ATM zone with NAS100 and US30 confirming.",
                        "pause_after": 0.22,
                    },
                    {
                        "id": "risk",
                        "text": "Keep your stop below structure and calculate lot size for one percent max risk.",
                        "pause_after": 0.24,
                    },
                    {
                        "id": "cta",
                        "text": "Grab the 1% calculator in my bio before tomorrow's open. Educational only.",
                        "pause_after": 0.35,
                    },
                ],
            },
            {
                "id": "en_ep04_open_paradox",
                "topic": "spx_pairing",
                "hook_id": "studio_en_paradox_930",
                "narrative_arc": "contradiction_question_90w",
                "cover_h1": "THE 9:30",
                "cover_h2": "PARADOX",
                "summary_bullets": [
                    "The biggest candle at 9:30 NY looks safest yet sweeps the most impulsive stops.",
                    "Wait for the ATM pullback with NAS100 and US30 aligned before risking 1%.",
                    "Size every trade first: LOT SIZE = RISK ($) / STOP DISTANCE.",
                ],
                "scenes": [
                    {
                        "id": "hook",
                        "text": "The biggest candle at nine thirty looks like the safest entry, yet it sweeps the most stops.",
                        "pause_after": 0.20,
                    },
                    {
                        "id": "spike",
                        "text": "Why do impatient traders keep clicking right at the extreme?",
                        "pause_after": 0.22,
                    },
                    {
                        "id": "pullback",
                        "text": "SPX clears liquidity first, then pulls back into the ATM zone while NAS100 and US30 confirm.",
                        "pause_after": 0.22,
                    },
                    {
                        "id": "risk",
                        "text": "Place your stop below structure and cap risk at one percent with exact lot sizing.",
                        "pause_after": 0.24,
                    },
                    {
                        "id": "cta",
                        "text": "Do you chase the bell or wait for the pullback? Calculator in bio. Educational only.",
                        "pause_after": 0.35,
                    },
                ],
            },
        ],
    },
}


# ---------------------------------------------------------------------------
# Clip discovery & deterministic rotation
# ---------------------------------------------------------------------------

def candidate_clip_dirs(clips_dir: str | Path | None = None) -> list[Path]:
    dirs: list[Path] = []
    if clips_dir:
        dirs.append(Path(clips_dir))
    env_dir = (os.environ.get("MERCADO930_CLIPS_DIR") or "").strip()
    if env_dir:
        dirs.append(Path(env_dir))
    dirs.append(DEFAULT_REPO_CLIPS_DIR)
    dirs.append(FALLBACK_WORKSPACE_CLIPS_DIR)
    seen: set[str] = set()
    unique: list[Path] = []
    for d in dirs:
        key = str(d)
        if key not in seen:
            seen.add(key)
            unique.append(d)
    return unique


def discover_andres_clips(clips_dir: str | Path | None = None) -> list[Path]:
    """Return Andres's real 5-second clips from the first available directory."""
    for d in candidate_clip_dirs(clips_dir):
        if not d.is_dir():
            continue
        found: list[Path] = []
        seen_names: set[str] = set()
        for name in ANDRES_CLIP_NAMES:
            p = d / name
            if p.is_file() and p.stat().st_size > 0:
                found.append(p)
                seen_names.add(name)
        for p in sorted(d.glob("*.mp4")):
            if p.name not in seen_names and p.is_file() and p.stat().st_size > 0:
                found.append(p)
                seen_names.add(p.name)
        if found:
            return found
    return []


def _date_ordinal(date_key: str) -> int:
    try:
        return dt.date.fromisoformat(date_key[:10]).toordinal()
    except Exception:
        return dt.datetime.now(AST_TZ).date().toordinal()


def select_andres_clip(
    date_key: str,
    episode: int = 1,
    clips_dir: str | Path | None = None,
) -> Path | None:
    """Deterministically rotate across Andres's 4 real clips by date + episode."""
    clips = discover_andres_clips(clips_dir)
    if not clips:
        return None
    idx = (_date_ordinal(date_key) + max(0, int(episode) - 1)) % len(clips)
    return clips[idx]


def select_studio_episode(
    lang: str,
    date_key: str,
    episode_override: int | str | None = None,
) -> tuple[dict[str, Any], int]:
    """Return (episode_dict, 1-based episode_number) deterministically by date."""
    cfg = get_studio_config(lang)
    episodes = cfg["episodes"]
    if episode_override not in (None, ""):
        try:
            n = int(episode_override)
            idx = (max(1, n) - 1) % len(episodes)
            return episodes[idx], idx + 1
        except (TypeError, ValueError):
            for i, ep in enumerate(episodes):
                if ep["id"] == str(episode_override):
                    return ep, i + 1
    idx = _date_ordinal(date_key) % len(episodes)
    return episodes[idx], idx + 1


def get_studio_config(lang: str) -> dict[str, Any]:
    return STUDIO_CONFIG["en" if str(lang).lower() == "en" else "es"]


# ---------------------------------------------------------------------------
# Portable fonts
# ---------------------------------------------------------------------------

def _first_font(paths: list[str | Path]) -> str:
    for p in paths:
        if Path(p).is_file():
            return str(p)
    raise RuntimeError("No usable TrueType font found for studio_renderer")


def _load_fonts() -> dict[str, ImageFont.FreeTypeFont]:
    sans_black = _first_font([
        "/usr/share/fonts/truetype/sand-box/custom/Open Sauce Sans/OpenSauceSans-Black.ttf",
        HERE / "assets" / "fonts" / "ArchivoBlack-Regular.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
    ])
    sans_xbold = _first_font([
        "/usr/share/fonts/truetype/sand-box/custom/Open Sauce Sans/OpenSauceSans-ExtraBold.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
        HERE / "assets" / "fonts" / "ArchivoBlack-Regular.ttf",
    ])
    sans_bold = _first_font([
        "/usr/share/fonts/truetype/sand-box/custom/Open Sauce Sans/OpenSauceSans-Bold.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
    ])
    sans_semi = _first_font([
        "/usr/share/fonts/truetype/sand-box/custom/Open Sauce Sans/OpenSauceSans-SemiBold.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
    ])
    sans_med = _first_font([
        "/usr/share/fonts/truetype/sand-box/custom/Open Sauce Sans/OpenSauceSans-Medium.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
    ])
    mono_bold = _first_font([
        "/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationMono-Bold.ttf",
        sans_bold,
    ])
    pill_bold = _first_font([
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
        sans_bold,
    ])
    return {
        "cap": ImageFont.truetype(sans_xbold, 54),
        "pill": ImageFont.truetype(pill_bold, 25),
        "pill_sm": ImageFont.truetype(pill_bold, 21),
        "eyebrow": ImageFont.truetype(sans_bold, 25),
        "label": ImageFont.truetype(sans_bold, 26),
        "mono_sm": ImageFont.truetype(mono_bold, 22),
        "risk_big": ImageFont.truetype(sans_black, 60),
        "risk_sub": ImageFont.truetype(sans_semi, 25),
        "cta_title": ImageFont.truetype(sans_black, 72),
        "cta_btn": ImageFont.truetype(sans_xbold, 32),
        "disc": ImageFont.truetype(sans_med, 26),
        "handle": ImageFont.truetype(sans_semi, 26),
        "cover_h1": ImageFont.truetype(sans_black, 84),
        "cover_h2": ImageFont.truetype(sans_black, 108),
        "fallback_h1": ImageFont.truetype(sans_black, 86),
        "fallback_h2": ImageFont.truetype(sans_black, 104),
    }


# ---------------------------------------------------------------------------
# Voice generation (Edge-TTS with WordBoundary)
# ---------------------------------------------------------------------------

def normalize_ticker_words(words: list[dict[str, Any]]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    i = 0
    while i < len(words):
        w = words[i]
        txt = str(w["text"]).strip()
        core = txt.rstrip(".,!?;:")
        punct = txt[len(core):]
        low = core.lower()
        if low == "nas" and i + 1 < len(words):
            nxt_txt = str(words[i + 1]["text"]).strip()
            if nxt_txt.rstrip(".,!?;:") == "100":
                p2 = nxt_txt[3:]
                out.append({"text": "NAS100" + p2, "start": w["start"], "end": words[i + 1]["end"]})
                i += 2
                continue
        if low in ("u.s.", "u.s", "us") and i + 1 < len(words):
            nxt_txt = str(words[i + 1]["text"]).strip()
            if nxt_txt.rstrip(".,!?;:") == "30":
                p2 = nxt_txt[2:]
                out.append({"text": "US30" + p2, "start": w["start"], "end": words[i + 1]["end"]})
                i += 2
                continue
        if low == "spx":
            txt = "SPX" + punct
        elif low == "nas100":
            txt = "NAS100" + punct
        elif low == "us30":
            txt = "US30" + punct
        elif low == "atm":
            txt = "ATM" + punct
        elif low == "1%":
            txt = "1%" + punct
        out.append({"text": txt, "start": w["start"], "end": w["end"]})
        i += 1
    return out


def _probe_duration(path: Path) -> float:
    res = subprocess.run(
        [
            "ffprobe", "-v", "error",
            "-show_entries", "format=duration",
            "-of", "default=noprint_wrappers=1:nokey=1",
            str(path),
        ],
        capture_output=True, text=True, check=True,
    )
    return float(res.stdout.strip())


async def _gen_voice_async(
    scenes: list[dict[str, Any]],
    voice: str,
    rate: str,
    work: Path,
) -> tuple[Path, dict[str, Any]]:
    import edge_tts

    work.mkdir(parents=True, exist_ok=True)
    lead_in = 0.12
    sil_lead = work / "sil_lead.wav"
    subprocess.run(
        ["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", f"anullsrc=r={SR}:cl=stereo", "-t", f"{lead_in:.3f}", str(sil_lead)],
        check=True,
    )

    concat_inputs: list[Path] = [sil_lead]
    all_words: list[dict[str, Any]] = []
    timeline_scenes: list[dict[str, Any]] = []
    cursor = lead_in

    for idx, sc in enumerate(scenes):
        sc_id = sc["id"]
        mp3_path = work / f"vo_{sc_id}.mp3"
        wav_path = work / f"vo_{sc_id}.wav"
        from tts_retry import with_tts_retry

        async def _synthesize_scene() -> list[dict[str, Any]]:
            comm = edge_tts.Communicate(sc["text"], voice, rate=rate, boundary="WordBoundary")
            raw_words: list[dict[str, Any]] = []
            with open(mp3_path, "wb") as f:
                async for chunk in comm.stream():
                    if chunk["type"] == "audio":
                        f.write(chunk["data"])
                    elif chunk["type"] == "WordBoundary":
                        start_s = chunk["offset"] / 1e7
                        dur_s = chunk["duration"] / 1e7
                        raw_words.append({
                            "text": chunk["text"],
                            "start": start_s,
                            "end": start_s + dur_s,
                        })
            return raw_words

        raw_words = await with_tts_retry(_synthesize_scene)
        subprocess.run(
            ["ffmpeg", "-y", "-v", "error", "-i", str(mp3_path), "-ar", str(SR), "-ac", "2", str(wav_path)],
            check=True,
        )
        dur = _probe_duration(wav_path)
        words = normalize_ticker_words(raw_words)
        if not words:
            tokens = [tok for tok in sc["text"].split() if tok]
            step = dur / max(1, len(tokens))
            words = [
                {"text": tok, "start": i * step, "end": (i + 1) * step}
                for i, tok in enumerate(tokens)
            ]

        sc_start = cursor
        pause_after = float(sc.get("pause_after", 0.22))
        sc_end = sc_start + dur + pause_after
        # Cap hook scene safely inside the 5-second likeness clip
        if sc_id == "hook" and sc_end > MAX_HOOK_CLIP_S:
            pause_after = max(0.08, MAX_HOOK_CLIP_S - (sc_start + dur))
            sc_end = sc_start + dur + pause_after

        shifted_words = [
            {
                "text": w["text"],
                "start": round(sc_start + float(w["start"]), 3),
                "end": round(sc_start + float(w["end"]), 3),
                "scene": sc_id,
            }
            for w in words
        ]
        all_words.extend(shifted_words)
        timeline_scenes.append({
            "id": sc_id,
            "start": round(sc_start if idx > 0 else 0.0, 3),
            "voice_start": round(sc_start, 3),
            "voice_end": round(sc_start + dur, 3),
            "end": round(sc_end, 3),
            "duration": round(sc_end - (sc_start if idx > 0 else 0.0), 3),
            "text": sc["text"],
            "word_count": len(shifted_words),
        })
        concat_inputs.append(wav_path)
        sil_wav = work / f"sil_{sc_id}.wav"
        subprocess.run(
            ["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", f"anullsrc=r={SR}:cl=stereo", "-t", f"{pause_after:.3f}", str(sil_wav)],
            check=True,
        )
        concat_inputs.append(sil_wav)
        cursor = sc_end

    list_txt = work / "vo_concat.txt"
    list_txt.write_text("\n".join(f"file '{p.resolve()}'" for p in concat_inputs) + "\n", encoding="utf-8")
    master_wav = work / "voice_master.wav"
    subprocess.run(
        ["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(list_txt), "-ar", str(SR), "-ac", "2", str(master_wav)],
        check=True,
    )
    total_dur = _probe_duration(master_wav)
    timeline = {
        "total_duration": round(total_dur, 3),
        "scenes": timeline_scenes,
        "words": all_words,
    }
    (work / "timeline.json").write_text(json.dumps(timeline, indent=2, ensure_ascii=False), encoding="utf-8")
    return master_wav, timeline


# ---------------------------------------------------------------------------
# Studio audio mix (-14.0 LUFS, -1.5 dBTP)
# ---------------------------------------------------------------------------

def _read_wav_stereo(path: Path) -> tuple[np.ndarray, int]:
    with wave.open(str(path), "rb") as wf:
        ch = wf.getnchannels()
        sr = wf.getframerate()
        n = wf.getnframes()
        raw = wf.readframes(n)
    arr = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
    if ch == 2:
        arr = arr.reshape(-1, 2)
    else:
        arr = np.column_stack([arr, arr])
    return arr, sr


def _write_wav_stereo(path: Path, arr: np.ndarray, sr: int = SR) -> None:
    arr = np.clip(arr, -0.99, 0.99)
    pcm = (arr * 32767.0).astype(np.int16)
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(pcm.tobytes())


def _lowpass_fft(sig: np.ndarray, cutoff_hz: float, sr: int = SR) -> np.ndarray:
    n = sig.shape[0]
    freqs = np.fft.rfftfreq(n, d=1.0 / sr)
    filt = 1.0 / (1.0 + (freqs / cutoff_hz) ** 4)
    out = np.zeros_like(sig)
    for c in range(sig.shape[1]):
        out[:, c] = np.fft.irfft(np.fft.rfft(sig[:, c]) * filt, n=n)
    return out


def _make_whoosh(dur: float = 0.28, sr: int = SR) -> np.ndarray:
    n = int(dur * sr)
    rng = np.random.default_rng(42)
    t = np.linspace(0.0, dur, n, endpoint=False)
    env = np.sin(np.pi * t / dur) ** 1.6
    noise_l = rng.standard_normal(n).astype(np.float32)
    noise_r = rng.standard_normal(n).astype(np.float32)
    win, hop = 1024, 256
    out = np.zeros((n, 2), dtype=np.float32)
    hann = np.hanning(win).astype(np.float32)
    freqs = np.fft.rfftfreq(win, d=1.0 / sr)
    for pos in range(0, max(1, n - win), hop):
        frac = pos / max(1, n - win)
        fc = 250.0 * ((1800.0 / 250.0) ** frac)
        bw = fc * 0.65
        bp = np.exp(-0.5 * ((freqs - fc) / bw) ** 2)
        for ch, src in enumerate((noise_l, noise_r)):
            seg = src[pos:pos + win] * hann
            out[pos:pos + win, ch] += np.fft.irfft(np.fft.rfft(seg) * bp, n=win) * hann
    mx = float(np.max(np.abs(out))) + 1e-6
    return (out / mx) * env[:, None] * 0.16


def _make_chime(dur: float = 0.45, freqs: tuple[float, ...] = (587.33, 880.0, 1174.66), amp: float = 0.11, sr: int = SR) -> np.ndarray:
    n = int(dur * sr)
    t = np.linspace(0.0, dur, n, endpoint=False)
    env = (1.0 - np.exp(-t / 0.008)) * np.exp(-t / 0.13)
    sig = np.zeros(n, dtype=np.float32)
    for i, f in enumerate(freqs):
        sig += (1.0 / (i + 1) ** 1.1) * np.sin(2.0 * np.pi * f * t)
    sig = sig / (float(np.max(np.abs(sig))) + 1e-6) * env * amp
    return np.column_stack([sig, sig * 0.96])


def _make_ambient_pad(total_samples: int, sr: int = SR) -> np.ndarray:
    t = np.arange(total_samples, dtype=np.float32) / sr
    chords = [
        [146.83, 220.00, 261.63, 329.63],
        [116.54, 174.61, 220.00, 293.66],
        [98.00, 174.61, 233.08, 293.66],
        [110.00, 164.81, 220.00, 293.66],
    ]
    chord_dur = 8.0
    pad_l = np.zeros(total_samples, dtype=np.float32)
    pad_r = np.zeros(total_samples, dtype=np.float32)
    total_dur = total_samples / sr
    n_segs = int(math.ceil(total_dur / chord_dur)) + 1
    for seg_idx in range(n_segs):
        t0 = seg_idx * chord_dur
        t1 = min(total_dur, (seg_idx + 1) * chord_dur + 1.2)
        i0 = int(round(t0 * sr))
        i1 = min(total_samples, int(round(t1 * sr)))
        if i1 <= i0:
            continue
        lt = np.arange(i1 - i0, dtype=np.float32) / sr
        dur_seg = (i1 - i0) / sr
        fade_in = np.clip(lt / 1.2, 0.0, 1.0)
        fade_out = np.clip((dur_seg - lt) / 1.2, 0.0, 1.0)
        env = (fade_in * fade_out) ** 0.8
        seg_l = np.zeros(i1 - i0, dtype=np.float32)
        seg_r = np.zeros(i1 - i0, dtype=np.float32)
        for f in chords[seg_idx % len(chords)]:
            seg_l += np.sin(2.0 * np.pi * (f * 0.9992) * lt) + 0.25 * np.sin(2.0 * np.pi * (f * 2.0) * lt)
            seg_r += np.sin(2.0 * np.pi * (f * 1.0008) * lt) + 0.25 * np.sin(2.0 * np.pi * (f * 2.0) * lt)
        pad_l[i0:i1] += seg_l * env
        pad_r[i0:i1] += seg_r * env

    pad = _lowpass_fft(np.column_stack([pad_l, pad_r]), 600.0, sr=sr)
    lfo = 0.88 + 0.12 * np.sin(2.0 * np.pi * 0.15 * t)
    pad *= lfo[:, None]
    fin = np.clip(t / 0.8, 0.0, 1.0)
    fout = np.clip((total_dur - t) / 1.2, 0.0, 1.0)
    pad *= (fin * fout)[:, None]
    rms = float(np.sqrt(np.mean(pad ** 2))) + 1e-6
    return pad / rms


def _add_at(mix: np.ndarray, clip: np.ndarray, start_s: float) -> None:
    i0 = int(round(start_s * SR))
    i1 = min(mix.shape[0], i0 + clip.shape[0])
    if i0 < 0 or i0 >= mix.shape[0]:
        return
    mix[i0:i1] += clip[:i1 - i0]


def build_studio_audio(voice_wav: Path, timeline: dict[str, Any], work: Path) -> tuple[Path, dict[str, str]]:
    total_dur = float(timeline["total_duration"])
    n_total = int(math.ceil(total_dur * SR))
    vo, _ = _read_wav_stereo(voice_wav)
    if vo.shape[0] < n_total:
        vo = np.pad(vo, ((0, n_total - vo.shape[0]), (0, 0)))
    else:
        vo = vo[:n_total]

    active = vo[np.abs(vo[:, 0]) > 0.01]
    vo_rms = float(np.sqrt(np.mean(active ** 2))) + 1e-6 if active.size else 0.08

    duck_env = dc.compute_voice_ducking_gain(vo, SR, duck_db=-6.0)
    pad = _make_ambient_pad(n_total, SR) * (vo_rms * (10.0 ** (-21.0 / 20.0))) * duck_env
    sfx = np.zeros((n_total, 2), dtype=np.float32)
    whoosh = _make_whoosh(0.28, SR)
    chime_atm = _make_chime(0.45, (587.33, 880.0, 1174.66), amp=0.10, sr=SR)
    chime_risk = _make_chime(0.48, (659.25, 987.77, 1318.51), amp=0.11, sr=SR)
    tick_trap = _make_chime(0.20, (440.0, 659.25), amp=0.07, sr=SR)

    scenes = {s["id"]: s for s in timeline["scenes"]}
    for sc in timeline["scenes"][1:]:
        _add_at(sfx, whoosh, float(sc["start"]) - 0.10)
    if "spike" in scenes:
        _add_at(sfx, tick_trap, float(scenes["spike"]["start"]) + 0.45 * float(scenes["spike"]["duration"]))
    if "pullback" in scenes:
        _add_at(sfx, chime_atm, float(scenes["pullback"]["start"]) + 0.20 * float(scenes["pullback"]["duration"]))
    if "risk" in scenes:
        _add_at(sfx, chime_risk, float(scenes["risk"]["start"]) + 0.12)

    pre_path = work / "audio_premix.wav"
    _write_wav_stereo(pre_path, vo + pad + sfx, SR)

    pass1 = subprocess.run(
        ["ffmpeg", "-y", "-i", str(pre_path), "-af", "highpass=f=75,loudnorm=I=-14.0:TP=-1.5:LRA=7:print_format=json", "-f", "null", "-"],
        capture_output=True, text=True, check=True,
    )
    js = pass1.stderr.rfind("{")
    je = pass1.stderr.rfind("}") + 1
    m = json.loads(pass1.stderr[js:je])

    final_wav = work / "audio_studio.wav"
    subprocess.run(
        [
            "ffmpeg", "-y", "-v", "error", "-i", str(pre_path),
            "-af", (
                f"highpass=f=75,loudnorm=I=-14.0:TP=-1.5:LRA=7:linear=true:"
                f"measured_I={m['input_i']}:measured_TP={m['input_tp']}:"
                f"measured_LRA={m['input_lra']}:measured_thresh={m['input_thresh']}:"
                f"offset={m['target_offset']}"
            ),
            "-ar", str(SR), "-ac", "2", str(final_wav),
        ],
        check=True,
    )

    ver = subprocess.run(
        ["ffmpeg", "-y", "-i", str(final_wav), "-af", "loudnorm=I=-14.0:TP=-1.5:LRA=7:print_format=json", "-f", "null", "-"],
        capture_output=True, text=True, check=True,
    )
    vjs = ver.stderr.rfind("{")
    vje = ver.stderr.rfind("}") + 1
    mv = json.loads(ver.stderr[vjs:vje])
    return final_wav, {
        "integrated_lufs": str(mv.get("input_i", "")),
        "true_peak_dbtp": str(mv.get("input_tp", "")),
        "lra_lu": str(mv.get("input_lra", "")),
    }


# ---------------------------------------------------------------------------
# Visual primitives & scene renderers
# ---------------------------------------------------------------------------

def _clamp(x: float, a: float = 0.0, b: float = 1.0) -> float:
    return max(a, min(b, x))


def _ease_out(t: float) -> float:
    return dc.cubic_bezier_ease(_clamp(t))


def _ease_in_out(t: float) -> float:
    t = _clamp(t)
    return 3.0 * t * t - 2.0 * t * t * t


def _composite_layer(base_rgba: Image.Image, draw_fn) -> Image.Image:
    layer = Image.new("RGBA", base_rgba.size, (0, 0, 0, 0))
    draw_fn(ImageDraw.Draw(layer, "RGBA"))
    return Image.alpha_composite(base_rgba, layer)


def _make_obsidian_bg() -> Image.Image:
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    nx = (xx - W * 0.5) / (W * 0.65)
    ny = (yy - H * 0.42) / (H * 0.55)
    r2 = np.clip(nx * nx + ny * ny, 0.0, 2.2)
    glow = np.exp(-r2 * 1.15)
    r = np.clip(10.0 + 18.0 * glow, 0, 255).astype(np.uint8)
    g = np.clip(13.0 + 22.0 * glow, 0, 255).astype(np.uint8)
    b = np.clip(19.0 + 30.0 * glow, 0, 255).astype(np.uint8)
    img = Image.fromarray(np.dstack([r, g, b]), mode="RGB").convert("RGBA")

    def deco(d):
        d.rounded_rectangle([26, 26, W - 26, H - 26], radius=48, outline=(212, 175, 55, 95), width=2)
        d.rounded_rectangle([36, 36, W - 36, H - 36], radius=42, outline=(212, 175, 55, 40), width=1)
        cx, cy = W // 2, 76
        d.line([(cx - 120, cy), (cx - 18, cy)], fill=(212, 175, 55, 110), width=2)
        d.line([(cx + 18, cy), (cx + 120, cy)], fill=(212, 175, 55, 110), width=2)
        d.polygon([(cx, cy - 8), (cx + 10, cy), (cx, cy + 8), (cx - 10, cy)], fill=(218, 179, 72, 195))

    return _composite_layer(img, deco)


def _make_hook_vignette() -> Image.Image:
    arr = np.zeros((H, W, 4), dtype=np.uint8)
    for y in range(0, 320):
        arr[y, :, 3] = int(130 * ((1.0 - y / 320.0) ** 1.6))
    for y in range(1120, H):
        frac = (y - 1120) / (H - 1120)
        arr[y, :, 3] = np.maximum(arr[y, :, 3], int(210 * (frac ** 1.25)))
    arr[:, :, 0] = 8
    arr[:, :, 1] = 11
    arr[:, :, 2] = 16
    img = Image.fromarray(arr, mode="RGBA")
    return _composite_layer(
        img,
        lambda d: d.rounded_rectangle([26, 26, W - 26, H - 26], radius=48, outline=(212, 175, 55, 110), width=2),
    )


def _price_to_y(p: float) -> float:
    return PLOT_Y1 - ((p - P_MIN) / (P_MAX - P_MIN)) * (PLOT_Y1 - PLOT_Y0)


def _candle_x(idx: int) -> float:
    step = (PLOT_X1 - PLOT_X0) / len(RAW_CANDLES)
    return PLOT_X0 + (idx + 0.5) * step


def _draw_dashed_h(draw: ImageDraw.ImageDraw, x0: int, x1: int, y: int, color, dash: int = 14, gap: int = 10, width: int = 2) -> None:
    x = x0
    while x < x1:
        draw.line([(x, y), (min(x + dash, x1), y)], fill=color, width=width)
        x += dash + gap


def _draw_pill(draw: ImageDraw.ImageDraw, x: int, y: int, text: str, font, bg, border, text_color, px: int = 22, py: int = 12, radius: int = 24, dot_color=None) -> tuple[int, int]:
    bb = draw.textbbox((0, 0), text, font=font)
    tw, th = bb[2] - bb[0], bb[3] - bb[1]
    extra = 26 if dot_color else 0
    w = tw + px * 2 + extra
    h = th + py * 2
    draw.rounded_rectangle([x, y, x + w, y + h], radius=radius, fill=bg, outline=border, width=2)
    tx = x + px
    if dot_color:
        r = 7
        cy = y + h // 2
        draw.ellipse([tx, cy - r, tx + 2 * r, cy + r], fill=dot_color)
        tx += 24
    draw.text((tx, y + py - bb[1]), text, font=font, fill=text_color)
    return w, h


def _draw_centered_pill(draw: ImageDraw.ImageDraw, cx: int, y: int, text: str, font, bg, border, text_color, px: int = 26, py: int = 13, radius: int = 26) -> tuple[int, int, int, int]:
    bb = draw.textbbox((0, 0), text, font=font)
    tw, th = bb[2] - bb[0], bb[3] - bb[1]
    w = tw + px * 2
    h = th + py * 2
    x = int(cx - w / 2)
    draw.rounded_rectangle([x, y, x + w, y + h], radius=radius, fill=bg, outline=border, width=2)
    draw.text((x + px, y + py - bb[1]), text, font=font, fill=text_color)
    return x, y, w, h


def _build_caption_chunks(words: list[dict[str, Any]]) -> list[dict[str, Any]]:
    chunks: list[list[dict[str, Any]]] = []
    cur: list[dict[str, Any]] = []
    for w in words:
        cur.append(w)
        chars = sum(len(x["text"]) for x in cur) + len(cur) - 1
        ends_sent = str(w["text"]).endswith((".", "!", "?"))
        if (len(cur) >= 3 and (chars >= 18 or len(cur) >= 4)) or ends_sent:
            chunks.append(cur)
            cur = []
    if cur:
        chunks.append(cur)
    out: list[dict[str, Any]] = []
    for i, ch in enumerate(chunks):
        st = float(ch[0]["start"])
        en = float(ch[-1]["end"]) + 0.14
        if i + 1 < len(chunks):
            en = min(en, float(chunks[i + 1][0]["start"]) - 0.02)
        out.append({"start": st, "end": en, "words": ch})
    return out


def _resolve_timed_candles(scenes: dict[str, dict[str, Any]]) -> list[tuple[float, float, float, float, float]]:
    out: list[tuple[float, float, float, float, float]] = []
    for op, hi, lo, cl, phase, pos in RAW_CANDLES:
        sc = scenes[phase]
        t0 = float(sc["start"]) + pos * max(0.5, float(sc["duration"]) * 0.85)
        out.append((op, hi, lo, cl, t0))
    return out


def _load_hook_frames(clip_path: Path, n_frames: int) -> list[np.ndarray]:
    cmd = [
        "ffmpeg", "-v", "error", "-i", str(clip_path),
        "-vf", f"fps={FPS},scale={W}:{H}:force_original_aspect_ratio=increase:flags=lanczos,crop={W}:{H},eq=brightness=0.04:contrast=1.05:saturation=1.06",
        "-frames:v", str(n_frames),
        "-f", "rawvideo", "-pix_fmt", "rgb24", "-",
    ]
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE)
    assert proc.stdout is not None
    raw = proc.stdout.read()
    proc.wait()
    frame_bytes = W * H * 3
    return [
        np.frombuffer(raw[i * frame_bytes:(i + 1) * frame_bytes], dtype=np.uint8).reshape((H, W, 3))
        for i in range(len(raw) // frame_bytes)
    ]


def generate_studio_cover(
    out_png: Path,
    cfg: dict[str, Any],
    episode: dict[str, Any],
    episode_number: int,
    *,
    fonts: dict[str, ImageFont.FreeTypeFont] | None = None,
    base_bg: Image.Image | None = None,
) -> Path:
    fonts = fonts or _load_fonts()
    img = (base_bg or _make_obsidian_bg()).copy()
    cx = W // 2
    cx0, cy0, cw, ch = 68, 618, W - 136, 740
    px0, px1 = cx0 + 44, cx0 + cw - 44
    py0, py1 = cy0 + 60, cy0 + ch - 60

    def cp_y(p: float) -> float:
        return py1 - ((p - 5918.0) / (5958.0 - 5918.0)) * (py1 - py0)

    badge_text = f"{cfg['series_label']} · #{episode_number:02d}"

    def cover_base(draw):
        _draw_centered_pill(
            draw, cx, 168, badge_text, fonts["pill"],
            bg=(20, 24, 34, 235), border=(235, 198, 86, 205),
            text_color=C_GOLD_HI, px=30, py=14, radius=28,
        )
        t1, t2 = episode["cover_h1"], episode["cover_h2"]
        b1 = draw.textbbox((0, 0), t1, font=fonts["cover_h1"])
        b2 = draw.textbbox((0, 0), t2, font=fonts["cover_h2"])
        draw.text((cx - (b1[2] - b1[0]) // 2, 286), t1, font=fonts["cover_h1"], fill=C_WHITE)
        draw.text((cx - (b2[2] - b2[0]) // 2, 392), t2, font=fonts["cover_h2"], fill=C_GOLD_HI)
        sub = cfg["cover_sub"]
        bs = draw.textbbox((0, 0), sub, font=fonts["eyebrow"])
        draw.text((cx - (bs[2] - bs[0]) // 2, 542), sub, font=fonts["eyebrow"], fill=C_MUTED)
        draw.rounded_rectangle([cx0, cy0, cx0 + cw, cy0 + ch], radius=40, fill=(14, 19, 30, 240), outline=(235, 198, 86, 155), width=2)
        for p in (5925, 5935, 5945, 5955):
            gy = int(cp_y(p))
            draw.line([(px0, gy), (px1, gy)], fill=(255, 255, 255, 22), width=1)
        _draw_centered_pill(
            draw, cx, 1440, f"{cfg['handle']}  ·  SPX  ·  NAS100  ·  US30", fonts["pill"],
            bg=(18, 24, 36, 235), border=(235, 198, 86, 185),
            text_color=C_GOLD_HI, px=34, py=16, radius=30,
        )
        bd = draw.textbbox((0, 0), cfg["disclaimer"], font=fonts["disc"])
        draw.text((cx - (bd[2] - bd[0]) // 2, 1554), cfg["disclaimer"], font=fonts["disc"], fill=C_MUTED)

    img = _composite_layer(img, cover_base)
    zy_t, zy_b = int(cp_y(5930.2)), int(cp_y(5924.4))
    img = _composite_layer(
        img,
        lambda d: d.rounded_rectangle([px0, zy_t, px1, zy_b], radius=16, fill=(218, 179, 72, 46), outline=(245, 206, 88, 205), width=2),
    )

    def cover_candles(draw):
        step = (px1 - px0) / len(RAW_CANDLES)
        for idx, (op, hi, lo, cl, _, _) in enumerate(RAW_CANDLES):
            x = int(px0 + (idx + 0.5) * step)
            yo, yc, yh, yl = cp_y(op), cp_y(cl), cp_y(hi), cp_y(lo)
            bull = cl >= op
            col, col_hi = (C_GREEN, C_GREEN_HI) if bull else (C_RED, C_RED_HI)
            draw.line([(x, int(yh)), (x, int(yl))], fill=col_hi, width=3)
            by0, by1 = int(min(yo, yc)), int(max(yo, yc))
            if by1 - by0 < 4:
                by1 = by0 + 4
            draw.rounded_rectangle([x - 10, by0, x + 10, by1], radius=5, fill=col, outline=col_hi, width=1)

    img = _composite_layer(img, cover_candles)

    def cover_pills(draw):
        _draw_pill(
            draw, px0 + 16, cy0 + 34, cfg["trap_pill"], fonts["pill_sm"],
            bg=(46, 14, 18, 238), border=(239, 68, 68, 225),
            text_color=(254, 226, 226), px=20, py=10, radius=18,
        )
        bb = draw.textbbox((0, 0), cfg["atm_pill"], font=fonts["pill_sm"])
        aw = (bb[2] - bb[0]) + 36
        _draw_pill(
            draw, px1 - aw - 8, zy_t + 14, cfg["atm_pill"], fonts["pill_sm"],
            bg=(20, 18, 14, 238), border=(245, 206, 88, 225),
            text_color=C_GOLD_HI, px=18, py=8, radius=16,
        )

    img = _composite_layer(img, cover_pills)
    out_png.parent.mkdir(parents=True, exist_ok=True)
    img.convert("RGB").save(str(out_png), "PNG")
    return out_png


def render_studio_short(
    lang: str,
    work: Path,
    out_mp4: Path,
    *,
    sources: dict[str, Any] | None = None,
    video_meta: dict[str, Any] | None = None,
    clips_dir: str | Path | None = None,
    episode_override: int | str | None = None,
    now: dt.datetime | None = None,
) -> dict[str, Any]:
    """Render a full studio-grade Short (ES or EN) and its editorial cover."""
    import shorts_engine as se

    lang_key = "en" if str(lang).lower() == "en" else "es"
    cfg = get_studio_config(lang_key)
    now_ast = (now.astimezone(AST_TZ) if (now and now.tzinfo) else (now.replace(tzinfo=AST_TZ) if now else dt.datetime.now(AST_TZ)))
    date_key = now_ast.date().isoformat()

    episode, ep_num = select_studio_episode(lang_key, date_key, episode_override=episode_override)
    clip_path = select_andres_clip(date_key, episode=ep_num, clips_dir=clips_dir)

    full_script = " ".join(s["text"] for s in episode["scenes"])
    if lang_key == "es":
        se.assert_no_english_leak(full_script)
        se.assert_no_english_leak(cfg["cta_button"])
        se.assert_no_english_leak(cfg["risk_formula"])
        if "en bio" in (full_script + " " + cfg["cta_button"]).lower():
            raise AssertionError("Spanish studio copy must use 'en el perfil', never 'en bio'")

    work = Path(work) / "studio"
    work.mkdir(parents=True, exist_ok=True)
    out_mp4 = Path(out_mp4)
    out_mp4.parent.mkdir(parents=True, exist_ok=True)

    # 1. Voice + WordBoundary timeline
    voice_wav, timeline = asyncio.run(_gen_voice_async(episode["scenes"], cfg["voice"], cfg["rate"], work))

    # 2. Studio audio mix (-14.0 LUFS)
    audio_wav, lufs_stats = build_studio_audio(voice_wav, timeline, work)

    # 3. Video frames + editorial cover
    fonts = _load_fonts()
    base_bg = _make_obsidian_bg()
    hook_vig = _make_hook_vignette()

    cover_path = out_mp4.parent / f"{out_mp4.stem}_cover.png"
    generate_studio_cover(cover_path, cfg, episode, ep_num, fonts=fonts, base_bg=base_bg)

    total_dur = float(timeline["total_duration"])
    total_frames = int(math.ceil(total_dur * FPS))
    scenes = {s["id"]: s for s in timeline["scenes"]}
    t_hook_end = float(scenes["hook"]["end"])
    t_spike_start = float(scenes["spike"]["start"])
    t_spike_end = float(scenes["spike"]["end"])
    t_pull_start = float(scenes["pullback"]["start"])
    t_pull_end = float(scenes["pullback"]["end"])
    t_risk_start = float(scenes["risk"]["start"])
    t_risk_end = float(scenes["risk"]["end"])

    caption_chunks = _build_caption_chunks(timeline["words"])
    timed_candles = _resolve_timed_candles(scenes)
    badge_text = f"{cfg['series_label']} · #{ep_num:02d}"

    hook_frames: list[np.ndarray] = []
    if clip_path is not None:
        n_hook = int(math.ceil((t_hook_end + 0.35) * FPS))
        hook_frames = _load_hook_frames(clip_path, n_hook)

    def draw_progress_bar(draw, t: float) -> None:
        bx0, by0, bw, bh = 68, 114, W - 136, 8
        draw.rounded_rectangle([bx0, by0, bx0 + bw, by0 + bh], radius=4, fill=(255, 255, 255, 36))
        fw = max(8, int(bw * _clamp(t / max(0.1, total_dur))))
        draw.rounded_rectangle([bx0, by0, bx0 + fw, by0 + bh], radius=4, fill=(235, 198, 86, 240))

    def draw_captions(img: Image.Image, t: float) -> Image.Image:
        active_chunk = None
        for ch in caption_chunks:
            if ch["start"] <= t <= ch["end"]:
                active_chunk = ch
                break
        if not active_chunk:
            return img
        words = active_chunk["words"]

        def render_cap(draw):
            space_w = 16
            widths = [draw.textbbox((0, 0), w["text"], font=fonts["cap"])[2] - draw.textbbox((0, 0), w["text"], font=fonts["cap"])[0] for w in words]
            total_w = sum(widths) + space_w * (len(words) - 1)
            lines = [words[:len(words) // 2], words[len(words) // 2:]] if (total_w > 860 and len(words) > 2) else [words]
            line_metrics = []
            for ln in lines:
                ws = [draw.textbbox((0, 0), x["text"], font=fonts["cap"]) for x in ln]
                lw = sum(b[2] - b[0] for b in ws) + space_w * (len(ln) - 1)
                lh = max(b[3] - b[1] for b in ws)
                line_metrics.append((ln, ws, lw, lh))
            box_w = min(dc.SAFE_X_MAX - dc.SAFE_X_MIN, max(m[2] for m in line_metrics) + 60)
            line_gap = 18
            box_h = sum(m[3] for m in line_metrics) + line_gap * (len(line_metrics) - 1) + 44
            cx, cy = W // 2, 1330
            raw_x0, raw_y0 = int(cx - box_w / 2), int(cy - box_h / 2)
            x0, y0, x1, y1 = dc.clamp_box_to_safe_zone(raw_x0, raw_y0, box_w, box_h)
            cx = (x0 + x1) // 2
            draw.rounded_rectangle(
                [x0, y0, x1, y1],
                radius=28, fill=(10, 14, 22, 218), outline=(218, 179, 72, 145), width=2,
            )
            cur_y = y0 + 22
            for ln, ws, lw, lh in line_metrics:
                cur_x = int(cx - lw / 2)
                for w_obj, bb in zip(ln, ws):
                    w_start = float(w_obj["start"])
                    w_end = float(w_obj["end"])
                    w_width = bb[2] - bb[0]
                    is_active = (w_start - 0.04 <= t <= w_end + 0.08)
                    if dc.is_highlight_word(w_obj["text"], lang):
                        sweep = dc.highlighter_sweep_progress(t, w_start, w_end)
                        if sweep > 0.01:
                            hl_w = max(8, int((w_width + 14) * sweep))
                            hl_x0 = cur_x - 7
                            hl_y0 = cur_y + 2
                            hl_y1 = cur_y + lh + 6
                            draw.rounded_rectangle(
                                [hl_x0, hl_y0, hl_x0 + hl_w, hl_y1],
                                radius=10,
                                fill=(235, 190, 52, 108 if is_active else 72),
                            )
                    color = C_GOLD_HI if is_active else C_WHITE
                    draw.text((cur_x + 2, cur_y - bb[1] + 2), w_obj["text"], font=fonts["cap"], fill=(0, 0, 0, 180))
                    draw.text((cur_x, cur_y - bb[1]), w_obj["text"], font=fonts["cap"], fill=color)
                    cur_x += w_width + space_w
                cur_y += lh + line_gap

        return _composite_layer(img, render_cap)

    def render_hook_frame(fidx: int, t: float) -> Image.Image:
        if hook_frames:
            hook_arr = hook_frames[min(fidx, len(hook_frames) - 1)]
            z = 1.0 + 0.030 * _clamp(t / max(0.2, t_hook_end))
            if z > 1.001:
                nw, nh = int(W / z), int(H / z)
                x0, y0 = (W - nw) // 2, (H - nh) // 2
                base = Image.fromarray(hook_arr[y0:y0 + nh, x0:x0 + nw], mode="RGB").resize((W, H), Image.Resampling.BILINEAR).convert("RGBA")
            else:
                base = Image.fromarray(hook_arr, mode="RGB").convert("RGBA")
            img = Image.alpha_composite(base, hook_vig)
        else:
            # Clean Art Deco animated title card fallback (never an AI person)
            img = base_bg.copy()
            a = _ease_out(t / 0.50)

            def fallback_card(draw):
                cx = W // 2
                cy0 = 480 + int(22 * (1.0 - a))
                draw.rounded_rectangle(
                    [84, cy0, W - 84, cy0 + 520],
                    radius=40, fill=(14, 19, 30, int(242 * a)),
                    outline=(235, 198, 86, int(210 * a)), width=2,
                )
                b1 = draw.textbbox((0, 0), episode["cover_h1"], font=fonts["fallback_h1"])
                b2 = draw.textbbox((0, 0), episode["cover_h2"], font=fonts["fallback_h2"])
                draw.text((cx - (b1[2] - b1[0]) // 2, cy0 + 115), episode["cover_h1"], font=fonts["fallback_h1"], fill=(248, 250, 252, int(255 * a)))
                draw.text((cx - (b2[2] - b2[0]) // 2, cy0 + 225), episode["cover_h2"], font=fonts["fallback_h2"], fill=(245, 206, 88, int(255 * a)))
                bs = draw.textbbox((0, 0), cfg["cover_sub"], font=fonts["eyebrow"])
                draw.text((cx - (bs[2] - bs[0]) // 2, cy0 + 400), cfg["cover_sub"], font=fonts["eyebrow"], fill=(195, 205, 220, int(235 * a)))

            img = _composite_layer(img, fallback_card)

        def hook_ui(draw):
            _draw_centered_pill(
                draw, W // 2, 168, badge_text, fonts["pill"],
                bg=(14, 18, 28, 220), border=(235, 198, 86, 205),
                text_color=C_GOLD_HI, px=30, py=14, radius=28,
            )
            hb = draw.textbbox((0, 0), cfg["handle"], font=fonts["handle"])
            draw.text((W // 2 - (hb[2] - hb[0]) // 2, 1525), cfg["handle"], font=fonts["handle"], fill=(235, 220, 180, 215))
            draw_progress_bar(draw, t)

        img = _composite_layer(img, hook_ui)
        return draw_captions(img, t).convert("RGB")

    def render_chart_scene(t: float) -> Image.Image:
        img = base_bg.copy()
        t_atm_in = t_pull_start + 0.12 * max(0.5, t_pull_end - t_pull_start)
        t_stop_in = t_pull_start + 0.42 * max(0.5, t_pull_end - t_pull_start)
        t_entry_in = t_pull_start + 0.62 * max(0.5, t_pull_end - t_pull_start)
        t_trap_in = t_spike_start + 0.40 * max(0.5, t_spike_end - t_spike_start)

        def base_chrome(draw):
            pulse = 0.65 + 0.35 * math.sin(t * 7.0)
            dot_c = (34, int(197 * pulse + 40), 94, 255)
            _draw_pill(
                draw, 56, 162, cfg["chart_pill_left"], fonts["pill"],
                bg=(16, 22, 34, 232), border=(218, 179, 72, 150),
                text_color=C_WHITE, px=22, py=14, radius=30, dot_color=dot_c,
            )
            if t < t_pull_end:
                badge_txt, badge_border, badge_col = cfg["chart_pill_right_early"], (218, 179, 72, 150), C_GOLD_HI
            else:
                badge_txt, badge_border, badge_col = cfg["chart_pill_right_late"], (34, 197, 94, 175), C_GREEN_HI
            bb = draw.textbbox((0, 0), badge_txt, font=fonts["pill"])
            bw = (bb[2] - bb[0]) + 44
            _draw_pill(
                draw, W - 56 - bw, 162, badge_txt, fonts["pill"],
                bg=(16, 22, 34, 232), border=badge_border,
                text_color=badge_col, px=22, py=14, radius=30,
            )
            draw.rounded_rectangle(
                [CHART_X0, CHART_Y0, CHART_X0 + CHART_W, CHART_Y0 + CHART_H],
                radius=36, fill=(14, 19, 30, 236), outline=(212, 175, 55, 105), width=2,
            )
            for p in (5920, 5930, 5940, 5950):
                gy = int(_price_to_y(p))
                draw.line([(PLOT_X0, gy), (PLOT_X1, gy)], fill=(255, 255, 255, 24), width=1)
                draw.text((PLOT_X1 + 14, gy - 12), f"{p:,}", font=fonts["mono_sm"], fill=C_MUTED)
            for idx, lbl in [(0, "09:28"), (4, "09:30"), (10, "09:33"), (16, "09:36"), (22, "09:39")]:
                draw.text((int(_candle_x(idx)) - 30, PLOT_Y1 + 18), lbl, font=fonts["mono_sm"], fill=C_MUTED)
            draw_progress_bar(draw, t)
            handle_txt = f"{badge_text}  ·  {cfg['handle']}"
            hb = draw.textbbox((0, 0), handle_txt, font=fonts["handle"])
            draw.text((W // 2 - (hb[2] - hb[0]) // 2, 1525), handle_txt, font=fonts["handle"], fill=(180, 166, 128, 175))

        img = _composite_layer(img, base_chrome)

        if t >= t_atm_in:
            za = _ease_out((t - t_atm_in) / 0.65)
            zy_top = int(_price_to_y(5930.2))
            zy_bot = int(_price_to_y(5924.4))
            img = _composite_layer(
                img,
                lambda d: d.rounded_rectangle(
                    [PLOT_X0, zy_top, PLOT_X1, zy_bot],
                    radius=16, fill=(218, 179, 72, int(44 * za)), outline=(235, 198, 86, int(190 * za)), width=2,
                ),
            )

        if t >= t_stop_in:
            sa = _ease_out((t - t_stop_in) / 0.55)
            sy = int(_price_to_y(5922.0))

            def stop_line(draw):
                _draw_dashed_h(draw, PLOT_X0, PLOT_X1, sy, (239, 68, 68, int(215 * sa)), dash=14, gap=9, width=2)
                if t < t_risk_start:
                    fade_s = sa * (1.0 - _ease_out((t - (t_risk_start - 0.4)) / 0.4))
                    bb = draw.textbbox((0, 0), cfg["stop_pill"], font=fonts["pill_sm"])
                    sw = (bb[2] - bb[0]) + 32
                    _draw_pill(
                        draw, PLOT_X1 - sw - 6, sy + 10, cfg["stop_pill"], fonts["pill_sm"],
                        bg=(38, 14, 18, int(230 * fade_s)), border=(239, 68, 68, int(210 * fade_s)),
                        text_color=(252, 165, 165, int(255 * fade_s)), px=16, py=8, radius=16,
                    )

            img = _composite_layer(img, stop_line)

        def draw_candles(draw):
            last_close_y = None
            last_color = C_GREEN
            bar_w = 22
            for idx, (op, hi, lo, cl, t0) in enumerate(timed_candles):
                if t < t0:
                    continue
                p = _ease_out((t - t0) / 0.36)
                cur_cl = op + (cl - op) * p
                cur_hi = max(op, cur_cl) + (hi - max(op, cl)) * p
                cur_lo = min(op, cur_cl) - (min(op, cl) - lo) * p
                cx_i = int(_candle_x(idx))
                y_op, y_cl, y_hi, y_lo = _price_to_y(op), _price_to_y(cur_cl), _price_to_y(cur_hi), _price_to_y(cur_lo)
                bull = cl >= op
                col, col_hi = (C_GREEN, C_GREEN_HI) if bull else (C_RED, C_RED_HI)
                draw.line([(cx_i, int(y_hi)), (cx_i, int(y_lo))], fill=col_hi, width=3)
                by0, by1 = int(min(y_op, y_cl)), int(max(y_op, y_cl))
                if by1 - by0 < 4:
                    by1 = by0 + 4
                draw.rounded_rectangle([cx_i - bar_w // 2, by0, cx_i + bar_w // 2, by1], radius=5, fill=col, outline=col_hi, width=1)
                last_close_y = int(y_cl)
                last_color = col
            if last_close_y is not None:
                _draw_dashed_h(draw, PLOT_X0, PLOT_X1, last_close_y, (*last_color, 115), dash=6, gap=6, width=1)

        img = _composite_layer(img, draw_candles)

        def foreground_badges(draw):
            if t_atm_in <= t < t_risk_start + 0.1:
                za = _ease_out((t - t_atm_in) / 0.65) * (1.0 - _ease_out((t - (t_risk_start - 0.45)) / 0.45))
                zy_top = int(_price_to_y(5930.2))
                bb = draw.textbbox((0, 0), cfg["atm_pill"], font=fonts["pill_sm"])
                aw = (bb[2] - bb[0]) + 36
                _draw_pill(
                    draw, PLOT_X1 - aw - 6, zy_top + 14, cfg["atm_pill"], fonts["pill_sm"],
                    bg=(20, 18, 14, int(238 * za)), border=(245, 206, 88, int(225 * za)),
                    text_color=(245, 206, 88, int(255 * za)), px=18, py=8, radius=16,
                )
            if t_trap_in <= t <= t_pull_start + 0.35:
                ta = _ease_out((t - t_trap_in) / 0.35) * (1.0 - _ease_out((t - (t_pull_start - 0.05)) / 0.35))
                ty = int(_price_to_y(5949.2))
                _draw_dashed_h(draw, PLOT_X0, PLOT_X1, ty, (239, 68, 68, int(215 * ta)), dash=10, gap=8, width=2)
                slide_y = int(CHART_Y0 + 34 - 16 * (1.0 - ta))
                _draw_pill(
                    draw, PLOT_X0 + 14, slide_y, cfg["trap_pill"], fonts["label"],
                    bg=(46, 14, 18, int(240 * ta)), border=(239, 68, 68, int(230 * ta)),
                    text_color=(254, 226, 226, int(255 * ta)), px=22, py=14, radius=22,
                )
            if t_entry_in <= t <= t_risk_start + 0.1:
                ea = _ease_out((t - t_entry_in) / 0.35) * (1.0 - _ease_out((t - (t_risk_start - 0.45)) / 0.45))
                ex = int(_candle_x(16))
                ey = int(_price_to_y(5936.5))
                draw.polygon([(ex, ey - 10), (ex - 12, ey - 28), (ex + 12, ey - 28)], fill=(245, 206, 88, int(245 * ea)))
                bb = draw.textbbox((0, 0), cfg["entry_pill"], font=fonts["pill_sm"])
                ew = (bb[2] - bb[0]) + 36
                _draw_pill(
                    draw, ex - ew // 2, ey - 84, cfg["entry_pill"], fonts["pill_sm"],
                    bg=(16, 28, 22, int(240 * ea)), border=(74, 222, 128, int(225 * ea)),
                    text_color=(187, 247, 208, int(255 * ea)), px=18, py=9, radius=18,
                )
            if t >= t_risk_start:
                ra = _ease_out((t - t_risk_start) / 0.50)
                slide_dy = int(44 * (1.0 - ra))
                rx0, ry0, rw, rh = 68, 824 + slide_dy, W - 136, 296
                draw.rounded_rectangle([rx0 + 4, ry0 + 8, rx0 + rw + 4, ry0 + rh + 8], radius=32, fill=(0, 0, 0, int(140 * ra)))
                draw.rounded_rectangle(
                    [rx0, ry0, rx0 + rw, ry0 + rh],
                    radius=32, fill=(15, 20, 30, int(248 * ra)), outline=(235, 198, 86, int(225 * ra)), width=2,
                )
                cx = W // 2
                bb = draw.textbbox((0, 0), cfg["risk_eyebrow"], font=fonts["eyebrow"])
                draw.text((cx - (bb[2] - bb[0]) // 2, ry0 + 24), cfg["risk_eyebrow"], font=fonts["eyebrow"], fill=(218, 179, 72, int(255 * ra)))
                bb2 = draw.textbbox((0, 0), cfg["risk_big"], font=fonts["risk_big"])
                draw.text((cx - (bb2[2] - bb2[0]) // 2, ry0 + 62), cfg["risk_big"], font=fonts["risk_big"], fill=(248, 250, 252, int(255 * ra)))
                bb3 = draw.textbbox((0, 0), cfg["risk_formula"], font=fonts["risk_sub"])
                draw.text((cx - (bb3[2] - bb3[0]) // 2, ry0 + 148), cfg["risk_formula"], font=fonts["risk_sub"], fill=(210, 218, 232, int(255 * ra)))
                pills = ["SPX", "NAS100", "US30"]
                pw_list = [(draw.textbbox((0, 0), pt, font=fonts["pill_sm"])[2] - draw.textbbox((0, 0), pt, font=fonts["pill_sm"])[0]) + 44 for pt in pills]
                gap = 20
                px_cur = cx - (sum(pw_list) + gap * 2) // 2
                for pt, pw in zip(pills, pw_list):
                    _draw_pill(
                        draw, px_cur, ry0 + 206, pt, fonts["pill_sm"],
                        bg=(28, 34, 48, int(242 * ra)), border=(218, 179, 72, int(190 * ra)),
                        text_color=(245, 206, 88, int(255 * ra)), px=22, py=10, radius=20,
                    )
                    px_cur += pw + gap

        img = _composite_layer(img, foreground_badges)
        return draw_captions(img, t).convert("RGB")

    def render_cta_scene(t: float) -> Image.Image:
        img = base_bg.copy()
        a = _ease_out(max(0.0, t - t_risk_end) / 0.45)

        def cta_layer(draw):
            cx0, cy0, cw, ch = 80, 340 + int(24 * (1.0 - a)), W - 160, 790
            draw.rounded_rectangle(
                [cx0, cy0, cx0 + cw, cy0 + ch],
                radius=44, fill=(14, 19, 30, int(242 * a)), outline=(235, 198, 86, int(215 * a)), width=2,
            )
            draw.rounded_rectangle(
                [cx0 + 14, cy0 + 14, cx0 + cw - 14, cy0 + ch - 14],
                radius=34, outline=(218, 179, 72, int(90 * a)), width=1,
            )
            cx = W // 2
            _draw_centered_pill(
                draw, cx, cy0 + 62, badge_text, fonts["pill"],
                bg=(28, 26, 22, int(235 * a)), border=(235, 198, 86, int(195 * a)),
                text_color=(245, 206, 88, int(255 * a)), px=30, py=14, radius=28,
            )
            b1 = draw.textbbox((0, 0), cfg["cta_title_1"], font=fonts["cta_title"])
            b2 = draw.textbbox((0, 0), cfg["cta_title_2"], font=fonts["cta_title"])
            draw.text((cx - (b1[2] - b1[0]) // 2, cy0 + 178), cfg["cta_title_1"], font=fonts["cta_title"], fill=(248, 250, 252, int(255 * a)))
            draw.text((cx - (b2[2] - b2[0]) // 2, cy0 + 266), cfg["cta_title_2"], font=fonts["cta_title"], fill=(245, 206, 88, int(255 * a)))
            dy = cy0 + 392
            draw.line([(cx - 220, dy), (cx - 18, dy)], fill=(218, 179, 72, int(150 * a)), width=2)
            draw.line([(cx + 18, dy), (cx + 220, dy)], fill=(218, 179, 72, int(150 * a)), width=2)
            draw.polygon([(cx, dy - 10), (cx + 12, dy), (cx, dy + 10), (cx - 12, dy)], fill=(245, 206, 88, int(225 * a)))
            bs = draw.textbbox((0, 0), cfg["cta_sub"], font=fonts["eyebrow"])
            draw.text((cx - (bs[2] - bs[0]) // 2, cy0 + 436), cfg["cta_sub"], font=fonts["eyebrow"], fill=(195, 205, 220, int(245 * a)))
            _draw_centered_pill(
                draw, cx, cy0 + 522, cfg["cta_button"], fonts["cta_btn"],
                bg=(235, 196, 82, int(255 * a)), border=(255, 232, 150, int(255 * a)),
                text_color=(12, 16, 24, int(255 * a)), px=40, py=22, radius=36,
            )
            bd = draw.textbbox((0, 0), cfg["disclaimer"], font=fonts["disc"])
            draw.text((cx - (bd[2] - bd[0]) // 2, cy0 + 680), cfg["disclaimer"], font=fonts["disc"], fill=(165, 175, 192, int(230 * a)))
            draw_progress_bar(draw, t)

        img = _composite_layer(img, cta_layer)
        return draw_captions(img, t).convert("RGB")

    ffmpeg_cmd = [
        "ffmpeg", "-y", "-v", "error",
        "-f", "rawvideo", "-vcodec", "rawvideo",
        "-s", f"{W}x{H}", "-pix_fmt", "rgb24", "-r", str(FPS),
        "-i", "-", "-i", str(audio_wav),
        "-map", "0:v:0", "-map", "1:a:0",
        "-c:v", "libx264", "-preset", "medium", "-crf", "18",
        "-pix_fmt", "yuv420p", "-movflags", "+faststart",
        "-c:a", "aac", "-b:a", "192k", "-ar", str(SR), "-ac", "2",
        "-shortest", str(out_mp4),
    ]
    proc = subprocess.Popen(ffmpeg_cmd, stdin=subprocess.PIPE)
    assert proc.stdin is not None
    xfade = 0.25
    for fidx in range(total_frames):
        t = fidx / FPS
        if t < t_hook_end - xfade:
            frame = render_hook_frame(fidx, t)
        elif t < t_hook_end:
            alpha = _ease_in_out((t - (t_hook_end - xfade)) / xfade)
            frame = Image.blend(render_hook_frame(fidx, t), render_chart_scene(t), alpha)
        elif t < t_risk_end - xfade:
            frame = render_chart_scene(t)
        elif t < t_risk_end:
            alpha = _ease_in_out((t - (t_risk_end - xfade)) / xfade)
            frame = Image.blend(render_chart_scene(t), render_cta_scene(t), alpha)
        else:
            frame = render_cta_scene(t)
        proc.stdin.write(frame.tobytes())
    proc.stdin.close()
    if proc.wait() != 0:
        raise RuntimeError("FFmpeg studio render failed")

    # Build compliant YouTube snippet + TikTok caption with tracked HTTPS CTAs
    snippet = se.youtube_snippet(
        lang_key, "recap", video_meta,
        asset="SPX",
        topic=episode["topic"],
        episode_number=ep_num,
        seed=f"{date_key}|{lang_key}|studio|{episode['id']}",
    )
    caption = se.tiktok_caption(
        lang_key, "recap", video_meta,
        topic=episode["topic"],
        episode_number=ep_num,
    )
    if lang_key == "es":
        se.assert_no_english_leak(caption)
        se.assert_no_english_leak(snippet["title"])
        se.assert_no_english_leak(snippet["description"].split("http")[0])

    return {
        "engine_version": "v10_studio",
        "renderer": "studio_v1",
        "format_used": "studio_andres_likeness" if clip_path else "studio_art_deco_fallback",
        "mode": "recap",
        "lang": lang_key,
        "date": date_key,
        "asset": "SPX",
        "instrument": "SPX",
        "topic": episode["topic"],
        "episode_id": episode["id"],
        "episode_number": ep_num,
        "hook_id": episode["hook_id"],
        "series_label": cfg["series_label"],
        "recap_badge": cfg["series_label"],
        "andres_clip": clip_path.name if clip_path else "art_deco_fallback",
        "voice": cfg["voice"],
        "full_script": full_script,
        "script": full_script,
        "summary_bullets": list(episode["summary_bullets"]),
        "cover_path": str(cover_path),
        "loudness": lufs_stats,
        "youtube_snippet": snippet,
        "tiktok_caption": caption,
    }


def _parse_cli(argv: list[str] | None = None) -> argparse.Namespace:
    p = argparse.ArgumentParser(description="Mercado 930 / Andrew Trades Daily Studio Shorts renderer")
    p.add_argument("--lang", default="es", choices=["es", "en"])
    p.add_argument("--out-dir", default=str(REPO / "output" / "shorts"))
    p.add_argument("--clips-dir", default="", help="Optional directory containing Andres's 5s clips")
    p.add_argument("--episode", default="", help="Optional episode number (1-4) or episode id")
    p.add_argument("--now", default="", help="Optional ISO datetime override")
    return p.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    import shorts_engine as se

    args = _parse_cli(argv)
    now = dt.datetime.fromisoformat(args.now) if args.now else dt.datetime.now(AST_TZ)
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    work = HERE / "work" / f"studio-{now.strftime('%Y%m%d-%H%M%S')}"
    work.mkdir(parents=True, exist_ok=True)
    tmp_mp4 = work / "short.mp4"

    meta = render_studio_short(
        args.lang,
        work,
        tmp_mp4,
        clips_dir=args.clips_dir or None,
        episode_override=args.episode or None,
        now=now,
    )
    info = se.ffprobe_info(tmp_mp4)
    meta["probe"] = info
    meta["youtube_title"] = meta["youtube_snippet"]["title"]
    meta["youtube_description"] = meta["youtube_snippet"]["description"]
    meta["caption"] = meta["tiktok_caption"]
    se.write_package(out_dir, tmp_mp4, meta["tiktok_caption"], meta)
    print(f"Studio Short rendered: {out_dir / 'short.mp4'} ({info['width']}x{info['height']}, {info['duration']:.2f}s, {meta['loudness'].get('integrated_lufs')} LUFS)")
    print(f"Cover saved: {out_dir / 'cover.png'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
