#!/usr/bin/env python3
"""3-Format Rotating Viral Clipping Engine (ES & EN) for Mercado 9:30 / Andrew Trades Daily.

Rotates 3 visually distinct high-retention formats deterministically by date so
no two consecutive days repeat the same format or Coach Zuri clip:
  - Format A ("reaction"): Andres natural casual lip-sync hook + Coach Zuri real voice & live charts
  - Format B ("pure_zuri"): Instant cold open straight into Coach Zuri's real voice (OpusClip / Hormozi style)
  - Format C ("candle_breakdown"): Fast MrBeast-paced 9:30 candle breakdown with 6 rotating scripts

Zero giant static green CTA cards, zero calculator cards, zero opening disclaimers.
Only a single small clean closing disclaimer ("Solo educativo." / "Educational only.").
"""
from __future__ import annotations

import asyncio
import datetime as dt
import json
import math
import os
import random
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import wave
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image, ImageDraw, ImageFont

HERE = Path(__file__).resolve().parent
REPO_ROOT = HERE.parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import audio_fx as afx
import chart_renderer as cr
import documentary_craft as dc
import lipsync_hook as lh
MANIFEST_PATH = HERE / "zuri_clip_pool.json"

W, H, FPS = 1080, 1920, 30
FORMATS: tuple[str, ...] = ("reaction", "pure_zuri", "candle_breakdown")
ALL_FORMATS: tuple[str, ...] = ("host_zuri_clip", "pure_zuri", "reaction", "candle_breakdown")
DAILY_DEFAULT_FORMAT: str = "host_zuri_clip"

HOST_ZURI_INTRO_COPY: dict[str, str] = {
    "es": "Mira cómo Coach Zuri protege su cuenta en vivo sin arriesgar de más.",
    "en": "Watch how Coach Zuri protects his account live without risking too much.",
}

HOST_ZURI_OUTRO_COPY: dict[str, str] = {
    "es": "Vector Games más calculadora del uno por ciento gratis, link en el perfil.",
    "en": "Vector Games plus the free one percent risk calculator, link in profile.",
}
SLOTS: tuple[str, ...] = ("morning_open", "midday_recap", "evening_zuri")
DEFAULT_SLOT = "midday_recap"
EXPLORE_EVERY_N_DAYS = 5
# Bias rotation toward Andres's favorite Format A (reaction) while rotating all 3 cleanly with zero consecutive repeats
FORMAT_ROTATION: tuple[str, ...] = ("reaction", "pure_zuri", "reaction", "candle_breakdown")

# Target vertical Short duration window: fuller 40-55s breakdown, strictly under 60s (1 min max)
SHORT_TARGET_MIN_S: float = 38.0
SHORT_TARGET_MAX_S: float = 59.0
SHIRT_ORDER: tuple[str, ...] = ("charcoal", "olive", "cream", "navy", "burgundy", "heather", "slate")

# 5 approved tailored VG blazer ("gabán") looks rotated across ALL Shorts formats & thumbnails
BLAZER_WARDROBE: tuple[str, ...] = (
    "blazer_01_charcoal_white",
    "blazer_02_navy_black_knit",
    "blazer_03_espresso_lightblue",
    "blazer_04_black_slate",
    "blazer_05_olive_offwhite",
)

SHIRT_TO_BLAZER: dict[str, str] = {
    "charcoal": "blazer_01_charcoal_white",
    "navy": "blazer_02_navy_black_knit",
    "burgundy": "blazer_03_espresso_lightblue",
    "cream": "blazer_03_espresso_lightblue",
    "slate": "blazer_04_black_slate",
    "heather": "blazer_04_black_slate",
    "olive": "blazer_05_olive_offwhite",
}

# Off-topic and bright/clashing stock clips explicitly banned from Shorts B-roll and CTA backdrops
BANNED_OFFTOPIC_BROLL_IDS: frozenset[str] = frozenset({
    "broll_free_throw_swish",
    "broll_bamboo_sunlight",
    "broll_chess_patience",
    "broll_athlete_training",
    "broll_storm_lighthouse",
    "broll_highway_sunrise",
    "hf_bright_glass_trading_loft",
    "hf_morning_coffee_journal",
    "hf_morning_desk_sunlight",
    "hf_ny_morning_blue_sky",
    "hf_nyse_atrium_gold",
    "hf_ny_open_wallstreet",
    "hf_nyse_manhattan_dawn",
})

# Map semantic OpusClip IDs whose raw stock files are bright/daylight to cohesive dark moody clips
DARK_OPUS_BROLL_OVERRIDES: dict[str, str] = {
    "broll_focused_risk_plan": "hf_risk_discipline_desk.mp4",
    "broll_trading_journal": "hf_watch_930_discipline.mp4",
    "broll_930_bell_surge": "hf_market_pulse_breakout.mp4",
}

BANNED_BROLL_KEYWORDS: tuple[str, ...] = (
    "bamboo", "bambú", "chess", "ajedrez", "basketball", "baloncesto",
    "free throw", "tiro libre", "athlete", "atleta", "gym", "lighthouse",
    "faro", "highway", "nature", "animal",
)

# Strictly on-theme trading / financial terminal / NY open B-rolls
OPUS_BROLL_IDS: tuple[str, ...] = (
    "broll_930_bell_surge",
    "broll_ruthless_trading_desk",
    "broll_focused_risk_plan",
    "broll_trading_journal",
)

OPUS_BROLL_KEYWORDS: dict[str, tuple[str, ...]] = {
    "broll_930_bell_surge": ("9:30", "bell", "campana", "open", "apertura", "ny", "surge", "momentum", "breakout", "sweep", "barrido"),
    "broll_ruthless_trading_desk": ("ruthless", "duro", "loss", "pérdida", "cuenta", "account", "desk", "terminal", "chart", "gráfico", "candle", "vela"),
    "broll_focused_risk_plan": ("risk", "riesgo", "0.5%", "1%", "plan", "demo", "stop", "invalidation", "invalidación", "capital", "disciplina", "discipline"),
    "broll_trading_journal": ("journal", "diario", "stopwatch", "reloj", "emotion", "emoción", "sizing", "lote", "notes", "notas", "peace", "paz", "patience", "paciencia", "wait", "espera"),
}

# Preferred cinema night-city skyline bokeh & dark trading terminal clips for closing CTA backdrop
CTA_BACKDROP_PRIORITY: tuple[str, ...] = (
    "hf_rain_penthouse_skyline.mp4",
    "hf_dual_screen_orderflow.mp4",
    "hf_trader_charts_focus.mp4",
    "broll_ruthless_trading_desk.mp4",
    "hf_market_pulse_breakout.mp4",
)

CLOSING_DISCLAIMER = {
    "es": "Solo educativo.",
    "en": "Educational only.",
}

CLOSING_CTA_HEADLINE = {
    "es": "VECTOR GAMES + CALCULADORA 1% GRATIS",
    "en": "VECTOR GAMES + FREE 1% CALCULATOR",
}

CLOSING_CTA_PILL = {
    "es": "LINK EN EL PERFIL • @mercado930",
    "en": "LINK IN BIO • @andrewtradesdaily",
}

CLOSING_TAG = CLOSING_CTA_PILL

LIVE_PILL = {
    "es": "Coach Zuri · En vivo",
    "en": "Coach Zuri · Live",
}

TTS_VOICE = {
    "es": "es-MX-JorgeNeural",
    "en": "en-US-AndrewNeural",
}

FORBIDDEN_COPY_PATTERNS = (
    r"\ben\s+bio\b",
    r"\bguerrero\b",
    r"\bespada\b",
    r"\bescudo\b",
    r"\bmazmorra\b",
    r"\bhechizo\b",
    r"\bdragon\b",
    r"\bdrag[oó]n\b",
    r"\bguaranteed\s+profit",
    r"\bganancias?\s+garantizadas?\b",
    r"\bdinero\s+f[aá]cil\b",
    r"\beasy\s+money\b",
    r"\bcalculadora\s+de\s+lotes?\b",
    r"\blot\s+calculator\b",
)

ANDRES_HOOKS: dict[str, list[dict[str, Any]]] = {
    "es": [
        {
            "id": "talk_react_zuri_es",
            "shirt": "charcoal",
            "filename": "talk_react_zuri_es.mp4",
            "text": "Mira lo que acaba de cazar Coach Zuri a las 9:30.",
            "cues": [
                (0.0, 1.15, "MIRA LO QUE", 0),
                (1.15, 2.35, "CAZÓ COACH ZURI", 1),
                (2.35, 3.45, "A LAS 9:30.", 2),
            ],
        },
        {
            "id": "talk_react_olive_es",
            "shirt": "olive",
            "filename": "talk_react_olive_es.mp4",
            "text": "Escucha esto que dijo Coach Zuri sobre el mercado.",
            "cues": [
                (0.0, 1.35, "ESCUCHA ESTO QUE", 1),
                (1.35, 2.70, "DIJO COACH ZURI", 1),
                (2.70, 3.95, "SOBRE EL MERCADO.", 2),
            ],
        },
        {
            "id": "talk_react_cream_es",
            "shirt": "cream",
            "filename": "talk_react_cream_es.mp4",
            "text": "Si operas las 9:30, necesitas escuchar esto hoy.",
            "cues": [
                (0.0, 1.30, "SI OPERAS LAS 9:30,", 3),
                (1.30, 2.65, "NECESITAS ESCUCHAR", 0),
                (2.65, 3.95, "ESTO HOY.", 1),
            ],
        },
        {
            "id": "talk_react_navy_es",
            "shirt": "navy",
            "filename": "talk_react_navy_es.mp4",
            "text": "Mira la mentalidad que separa a los consistentes.",
            "cues": [
                (0.0, 1.30, "MIRA LA MENTALIDAD", 2),
                (1.30, 2.65, "QUE SEPARA A", 1),
                (2.65, 3.95, "LOS CONSISTENTES.", 1),
            ],
        },
        {
            "id": "talk_react_burgundy_es",
            "shirt": "burgundy",
            "filename": "talk_react_burgundy_es.mp4",
            "text": "Pon atención a lo que Coach Zuri explica sobre la paciencia.",
            "cues": [
                (0.0, 1.15, "PON ATENCIÓN A", 1),
                (1.15, 2.25, "LO QUE COACH ZURI", 2),
                (2.25, 4.00, "EXPLICA SOBRE LA PACIENCIA.", 3),
            ],
        },
        {
            "id": "talk_react_heather_es",
            "shirt": "heather",
            "filename": "talk_react_heather_es.mp4",
            "text": "Esto es lo que te salva la cuenta en días difíciles.",
            "cues": [
                (0.0, 1.25, "ESTO ES LO QUE", 0),
                (1.25, 2.35, "TE SALVA LA CUENTA", 3),
                (2.35, 4.00, "EN DÍAS DIFÍCILES.", 2),
            ],
        },
        {
            "id": "talk_react_slate_es",
            "shirt": "slate",
            "filename": "talk_react_slate_es.mp4",
            "text": "Escucha esta regla de Coach Zuri antes de abrir tu gráfico.",
            "cues": [
                (0.0, 1.05, "ESCUCHA ESTA REGLA", 2),
                (1.05, 2.05, "DE COACH ZURI", 1),
                (2.05, 4.00, "ANTES DE ABRIR TU GRÁFICO.", 4),
            ],
        },
    ],
    "en": [
        {
            "id": "talk_react_zuri_en",
            "shirt": "charcoal",
            "filename": "talk_react_zuri_en.mp4",
            "text": "Watch what Coach Zuri just caught at the 9:30 open.",
            "cues": [
                (0.0, 1.1, "WATCH WHAT", 0),
                (1.1, 2.2, "COACH ZURI CAUGHT", 2),
                (2.2, 3.3, "AT 9:30 OPEN.", 1),
            ],
        },
        {
            "id": "talk_react_olive_en",
            "shirt": "olive",
            "filename": "talk_react_olive_en.mp4",
            "text": "Listen to what Coach Zuri just said about the market.",
            "cues": [
                (0.0, 1.35, "LISTEN TO WHAT", 0),
                (1.35, 2.70, "COACH ZURI SAID", 1),
                (2.70, 3.95, "ABOUT THE MARKET.", 2),
            ],
        },
        {
            "id": "talk_react_cream_en",
            "shirt": "cream",
            "filename": "talk_react_cream_en.mp4",
            "text": "If you trade the 9:30 open, you need to hear this.",
            "cues": [
                (0.0, 1.30, "IF YOU TRADE", 2),
                (1.30, 2.65, "THE 9:30 OPEN,", 1),
                (2.65, 3.95, "YOU NEED THIS.", 1),
            ],
        },
        {
            "id": "talk_react_navy_en",
            "shirt": "navy",
            "filename": "talk_react_navy_en.mp4",
            "text": "Watch the mindset that separates consistent traders.",
            "cues": [
                (0.0, 1.30, "WATCH THE MINDSET", 2),
                (1.30, 2.65, "THAT SEPARATES", 1),
                (2.65, 3.95, "CONSISTENT TRADERS.", 0),
            ],
        },
        {
            "id": "talk_react_burgundy_en",
            "shirt": "burgundy",
            "filename": "talk_react_burgundy_en.mp4",
            "text": "Pay close attention to what Coach Zuri says about patience.",
            "cues": [
                (0.0, 1.20, "PAY CLOSE ATTENTION", 2),
                (1.20, 2.35, "TO WHAT COACH ZURI", 2),
                (2.35, 4.00, "SAYS ABOUT PATIENCE.", 2),
            ],
        },
        {
            "id": "talk_react_heather_en",
            "shirt": "heather",
            "filename": "talk_react_heather_en.mp4",
            "text": "This is what protects your account on tough trading days.",
            "cues": [
                (0.0, 1.25, "THIS IS WHAT PROTECTS", 3),
                (1.25, 2.25, "YOUR ACCOUNT", 1),
                (2.25, 4.00, "ON TOUGH TRADING DAYS.", 2),
            ],
        },
        {
            "id": "talk_react_slate_en",
            "shirt": "slate",
            "filename": "talk_react_slate_en.mp4",
            "text": "Hear this rule from Coach Zuri before you open your charts.",
            "cues": [
                (0.0, 1.10, "HEAR THIS RULE", 2),
                (1.10, 2.15, "FROM COACH ZURI", 1),
                (2.15, 4.00, "BEFORE YOU OPEN YOUR CHARTS.", 4),
            ],
        },
    ],
}

# 7 rich step-by-step scripts per language for Format C (candle_breakdown) — 40-55s (strictly <60s)
BREAKDOWN_SCRIPTS: dict[str, list[dict[str, Any]]] = {
    "es": [
        {
            "id": "es_liquidity_sweep",
            "headline": "BARRIDO DE LIQUIDEZ 9:30",
            "topic": "liquidity_sweep",
            "narrative_arc": "contradiction_question_1min",
            "spoken": (
                "A las nueve y media el precio barre el mínimo previo para sacar stops débiles. "
                "¿Por qué tantos traders venden en pánico justo cuando el piso empieza a absorber órdenes? "
                "Mira la estructura paso a paso en SPX y NAS100: primero se acumula liquidez debajo del bajo de premercado. "
                "Cuando suena la campana de Nueva York, la primera vela perfora ese nivel con mecha rápida y dispara las salidas automáticas de los impacientes. "
                "Como enseña Coach Zuri, una mecha por sí sola nunca es señal de entrada. "
                "El trader disciplinado espera que la siguiente vela cierre de vuelta sobre el nivel con cuerpo limpio, define su invalidación exacta y limita el riesgo máximo al uno por ciento por operación. "
                "Tienes el recuento completo en el perfil. ¿Tú vendes el barrido o esperas el cierre?"
            ),
            "cues": [],
        },
        {
            "id": "es_fakeout_930",
            "headline": "LA TRAMPA DE LAS 9:30",
            "topic": "fakeout_930",
            "narrative_arc": "contradiction_question_1min",
            "spoken": (
                "La primera vela de Nueva York casi siempre amaga hacia un lado para atrapar impacientes. "
                "¿Por qué tantos operadores compran el primer impulso verde justo antes de que el precio se dé la vuelta? "
                "En SPX y US30, los primeros noventa segundos descargan órdenes pendientes de la noche y crean rupturas falsas sobre el máximo previo. "
                "Si persigues ese empuje sin cierre confirmado, terminas entrando tarde y con un stop demasiado ancho. "
                "El método de Coach Zuri es directo: deja pasar el ruido inicial, observa si el cuerpo sostiene la ruptura en el retroceso hacia zona ATM y define tu punto de salida antes de hacer clic. "
                "Nunca arriesgues más del uno por ciento del capital en la apertura. "
                "Revisa el plan diario en el perfil. ¿Persigues el primer amague o lees la estructura?"
            ),
            "cues": [],
        },
        {
            "id": "es_confirmation_patience",
            "headline": "ESPERA EL CIERRE",
            "topic": "confirmation_patience",
            "narrative_arc": "contradiction_question_1min",
            "spoken": (
                "Una mecha larga a las nueve y media nunca es confirmación real de dirección. "
                "¿Por qué tantos traders entran a mitad de vela si saben que en diez segundos puede cerrarse en contra? "
                "Porque el miedo a quedarse fuera pesa más que el plan cuando NAS100 y SPX se aceleran en la campana. "
                "Observa cómo cambia todo cuando esperas el cierre completo: la mecha muestra dónde hubo rechazo, pero solo el cuerpo confirma quién controla el nivel. "
                "Coach Zuri repite esta regla todos los días: espera confirmación limpia, respeta tu zona ATM y mantén el riesgo estricto en uno por ciento máximo. "
                "Esos segundos de paciencia te ahorran las entradas impulsivas que arruinan la semana. "
                "Guarda la guía paso a paso en el perfil. ¿Entras con la mecha o esperas el cierre?"
            ),
            "cues": [],
        },
        {
            "id": "es_invalidation_first",
            "headline": "INVALIDACIÓN PRIMERO",
            "topic": "invalidation_first",
            "narrative_arc": "contradiction_question_1min",
            "spoken": (
                "Antes de imaginar cuánto puede correr una vela, marca exactamente dónde tu idea queda inválida. "
                "¿Por qué tantos traders calculan su objetivo primero y deciden el stop cuando ya están en pérdida? "
                "Sin un punto claro de invalidación en SPX, NAS100 o US30, no estás ejecutando un plan, estás improvisando bajo presión. "
                "Hazlo al revés antes de las nueve y media: ubica el nivel estructural que invalida tu lectura, calcula el tamaño exacto de posición para arriesgar máximo uno por ciento y acepta ese escenario desde antes de entrar. "
                "Como insiste Coach Zuri, proteger el capital te mantiene en el juego para la siguiente sesión limpia. "
                "Tienes la guía de gestión de riesgo en el perfil. ¿Defines tu salida antes de entrar o improvisas en vivo?"
            ),
            "cues": [],
        },
        {
            "id": "es_premarket_levels",
            "headline": "NIVELES ANTES DE 9:30",
            "topic": "premarket_levels",
            "narrative_arc": "contradiction_question_1min",
            "spoken": (
                "Las mejores ejecuciones de la apertura se preparan diez minutos antes de que suene la campana. "
                "¿Por qué tantos operadores abren el gráfico a las nueve veintinueve y pretenden reaccionar con calma? "
                "Cuando llegas tarde frente a SPX y NAS100, cada vela rápida parece urgente y terminas persiguiendo ruido. "
                "Construye una rutina simple antes de las nueve y media: marca el alto y el bajo del premercado, señala el cierre del día anterior y define qué confirmación de cuerpo necesitas en tu zona ATM. "
                "Con esos niveles trazados y un límite estricto del uno por ciento de riesgo, como enseña Coach Zuri, solo esperas que el precio llegue a ti. "
                "Encuentra el resumen diario en el perfil. ¿Llegas preparado a las nueve y media o improvisas?"
            ),
            "cues": [],
        },
        {
            "id": "es_first_candle_trap",
            "headline": "NO PERSIGAS VELAS",
            "topic": "first_candle_trap",
            "narrative_arc": "contradiction_question_1min",
            "spoken": (
                "Cuando ves una vela verde gigante a las nueve treinta y uno, el movimiento fácil ya ocurrió. "
                "¿Por qué tantos traders compran en el extremo superior justo cuando empieza el retroceso normal? "
                "Porque confunden impulso rápido con buena relación riesgo beneficio en SPX y US30. "
                "Si compras en el pico de la expansión, tu stop lógico queda demasiado lejos y cualquier pausa natural te saca antes de continuar. "
                "Aplica la disciplina que enseña Coach Zuri: deja que la primera vela termine su recorrido, espera el retroceso ordenado hacia zona ATM con rechazo claro y limita cada intento al uno por ciento máximo de riesgo. "
                "La paciencia paga más que la prisa en la apertura. "
                "Consulta el mapa de niveles en el perfil. ¿Persigues la vela gigante o esperas el retroceso?"
            ),
            "cues": [],
        },
        {
            "id": "es_paradoja_primera_vela",
            "headline": "LA PARADOJA 9:30",
            "topic": "first_candle_trap",
            "narrative_arc": "contradiction_question_1min",
            "spoken": (
                "La vela más grande de las nueve y media parece la más obvia, pero es la que más stops limpia. "
                "¿Por qué tantos traders entran justo cuando el movimiento inicial ya recorrió casi todo su rango? "
                "Porque confunden velocidad con confirmación real en SPX y NAS100. "
                "Mira la paradoja con calma: mientras los impacientes persiguen el pico de la primera expansión, el precio retrocede para probar el nivel roto y barrer stops mal ubicados. "
                "Quien aplica el enfoque de Coach Zuri espera ese retroceso a zona ATM, verifica el cierre con cuerpo limpio y mantiene un riesgo máximo del uno por ciento por operación. "
                "Así operas estructura y no impulso emocional. "
                "Tienes el resumen completo en el perfil. ¿Y tú persigues la campana o esperas tu zona?"
            ),
            "cues": [],
        },
    ],
    "en": [
        {
            "id": "en_liquidity_sweep",
            "headline": "THE 9:30 LIQUIDITY SWEEP",
            "topic": "liquidity_sweep",
            "narrative_arc": "contradiction_question_1min",
            "spoken": (
                "At nine thirty sharp, price sweeps the prior low to clear weak stops before choosing direction. "
                "Why do so many traders panic sell right at the bottom just as buyers start absorbing orders? "
                "Walk through the structure step by step on SPX and NAS100: liquidity builds right beneath the premarket low. "
                "When the New York bell rings, the opening candle stabs below that level with a fast wick and triggers impatient stops. "
                "As Coach Zuri teaches, a wick alone is never an entry signal. "
                "A disciplined trader waits for the next candle to close back above the level with a clean body, marks exact invalidation, and caps risk strictly at one percent per trade. "
                "Full breakdown is linked on the profile. Do you sell the sweep or wait for the reclaim?"
            ),
            "cues": [],
        },
        {
            "id": "en_fakeout_930",
            "headline": "THE 9:30 FAKEOUT TRAP",
            "topic": "fakeout_930",
            "narrative_arc": "contradiction_question_1min",
            "spoken": (
                "The first New York candle almost always fakes one direction to trap impatient entries. "
                "Why do so many traders buy the very first green surge right before price snaps back into range? "
                "On SPX and US30, the opening ninety seconds clear overnight order flow and create false breakouts above the premarket high. "
                "Chasing that burst without a confirmed close leaves you entering late with an expensive stop. "
                "Coach Zuri keeps the rule simple: let the initial noise settle, watch whether a clean body holds the pullback into your ATM zone, and define your exit before clicking. "
                "Keep risk capped at one percent maximum on every open. "
                "Daily notes are on the profile. Do you chase the fakeout or read the structure?"
            ),
            "cues": [],
        },
        {
            "id": "en_confirmation_patience",
            "headline": "WAIT FOR THE CLOSE",
            "topic": "confirmation_patience",
            "narrative_arc": "contradiction_question_1min",
            "spoken": (
                "A long wick at nine thirty is never real confirmation of trend direction. "
                "Why do so many traders enter mid-candle when ten seconds can flip the entire bar against them? "
                "Because fear of missing out feels louder than the plan when NAS100 and SPX accelerate at the bell. "
                "Watch what changes when you wait for the full close: the wick shows where rejection appeared, while the body confirms who actually controls the level. "
                "Coach Zuri repeats this discipline every session: wait for clean confirmation, respect your ATM zone, and enforce a strict one percent risk limit. "
                "Those few patient seconds save you from impulsive entries that ruin the week. "
                "Check the step-by-step guide on the profile. Do you click the wick or wait for the close?"
            ),
            "cues": [],
        },
        {
            "id": "en_invalidation_first",
            "headline": "INVALIDATION FIRST",
            "topic": "invalidation_first",
            "narrative_arc": "contradiction_question_1min",
            "spoken": (
                "Before you imagine how far a candle can run, mark the exact price that proves you wrong. "
                "Why do so many traders calculate upside first and only think about their stop once they are underwater? "
                "Without a clear invalidation point on SPX, NAS100, or US30, you are not executing a plan, you are guessing under pressure. "
                "Flip the sequence before nine thirty: mark the structural level that invalidates your read, size your position so maximum loss stays at one percent, and accept that exit before entering. "
                "As Coach Zuri emphasizes, protecting capital keeps you sharp for the next clean setup. "
                "See the risk sizing guide on the profile. Do you define invalidation first or improvise live?"
            ),
            "cues": [],
        },
        {
            "id": "en_premarket_levels",
            "headline": "MARK LEVELS PRE-OPEN",
            "topic": "premarket_levels",
            "narrative_arc": "contradiction_question_1min",
            "spoken": (
                "Your cleanest opening setups are mapped ten minutes before the New York bell rings. "
                "Why do so many traders open their charts at nine twenty nine and expect calm decision making? "
                "When you arrive late to SPX and NAS100, every fast candle feels urgent and pulls you into random noise. "
                "Build a repeatable pre-open routine: mark the premarket high and low, highlight the prior session close, and decide what candle body confirmation you need inside your ATM zone. "
                "With levels set and risk capped strictly at one percent, as Coach Zuri teaches, you simply wait for price to reach your zone. "
                "Full daily recap is on the profile. Do you map levels early or wing it at the bell?"
            ),
            "cues": [],
        },
        {
            "id": "en_first_candle_trap",
            "headline": "STOP CHASING CANDLES",
            "topic": "first_candle_trap",
            "narrative_arc": "contradiction_question_1min",
            "spoken": (
                "When you see a giant green candle at nine thirty one, the easy part already happened. "
                "Why do so many traders buy the extreme top right before the normal pullback begins? "
                "Because they confuse fast momentum with clean risk-to-reward on SPX and US30. "
                "Buying the peak of expansion puts your logical stop too far away, so any routine pause shakes you out before continuation. "
                "Follow the patience Coach Zuri preaches: let the opening expansion finish, wait for an orderly pullback into your ATM zone with clear rejection, and cap every attempt at one percent risk. "
                "Patience pays far more than speed at the open. "
                "See the level map on the profile. Do you chase the giant candle or wait for the pullback?"
            ),
            "cues": [],
        },
        {
            "id": "en_first_candle_paradox",
            "headline": "THE 9:30 PARADOX",
            "topic": "first_candle_trap",
            "narrative_arc": "contradiction_question_1min",
            "spoken": (
                "The biggest candle at nine thirty looks like the safest breakout, yet it sweeps the most stops. "
                "Why do so many traders click right after the opening move has already traveled most of its range? "
                "Because they mistake raw speed for confirmed structure on SPX and NAS100. "
                "Look closely at the paradox: while impatient buyers chase the peak of the first surge, price pulls back to retest the broken level and clear tight stops. "
                "Following Coach Zuri's discipline means waiting for that ATM zone pullback, confirming a clean candle close, and keeping risk strictly capped at one percent. "
                "That turns morning noise into structured execution. "
                "Full notes are on the profile. Do you chase the bell or wait for your zone?"
            ),
            "cues": [],
        },
    ],
}

# Exact single-panel ~9:16 crop regions inside 1920x1080 Coach Zuri multi-chart recordings.
# Each box isolates ONE single candlestick chart panel (zero 3-chart stacking, zero taskbars,
# zero QR codes, zero YouTube chat clutter) so candles and wicks are huge and legible on mobile.
CHART_CROPS: dict[str, tuple[int, int, int, int]] = {
    "nas_top": (112, 198, 560, 648),   # NAS100 1m 9:30 NY session sweep candles
    "nas_mid": (112, 198, 120, 648),   # NAS100 1m structure lows
    "nas_low": (112, 198, 920, 648),   # NAS100 3m confirmation panel (left of chat)
    "spx_top": (118, 210, 540, 412),   # SPX 1m 9:30 NY open zone
    "spx_mid": (118, 210, 1040, 412),  # SPX 3m ATM SELL + 9:30 NY session band
    "spx_low": (118, 210, 1460, 180),  # US30 3m 9:30 confirmation breakout
}

# Exact 9:16 vertical crops (276x492 -> 0.5610 vs 9/16=0.5625) for 1080x492 single-panel
# dark TradingView chart recordings (automation/assets/broll/chart_01..06.mp4).
SINGLE_PANEL_CHART_CROPS: tuple[tuple[int, int, int, int], ...] = (
    (276, 492, 460, 0),  # primary sweep / breakout candle zone
    (276, 492, 540, 0),  # confirmation close zone
    (276, 492, 300, 0),  # prior structure / liquidity pool
    (276, 492, 660, 0),  # follow-through / continuation zone
    (276, 492, 180, 0),  # pre-open buildup zone
)

SINGLE_PANEL_CHART_NAMES: tuple[str, ...] = (
    "chart_01.mp4",
    "chart_02.mp4",
    "chart_03.mp4",
    "chart_04.mp4",
    "chart_05.mp4",
    "chart_06.mp4",
)

MIN_MEDIA_BYTES = 10_000
ZURI_SOURCE_VIDEO_ID = "uoEznOQXQfI"
CHART_SOURCE_VIDEO_ID = "Or3PKqruydQ"
# Strictly cohesive dark moody cinema/trading/night-NYC Higgsfield B-rolls only
# (zero bright/sunny desks, zero espresso, zero potted plants, zero empty lobbies).
HIGGSFIELD_BROLL_NAMES = (
    "hf_candlestick_momentum.mp4",
    "hf_dual_screen_orderflow.mp4",
    "hf_liquidity_wave_obsidian.mp4",
    "hf_market_pulse_breakout.mp4",
    "hf_trader_charts_focus.mp4",
    "hf_risk_discipline_desk.mp4",
    "hf_watch_930_discipline.mp4",
    "hf_precision_chronometer_gears.mp4",
    "hf_ny_open_wallstreet.mp4",
    "hf_nyse_manhattan_dawn.mp4",
    "hf_rain_penthouse_skyline.mp4",
)


def _usable_media(path: Path | str | None, min_bytes: int = MIN_MEDIA_BYTES) -> bool:
    if not path:
        return False
    p = Path(path)
    try:
        return p.is_file() and p.stat().st_size > min_bytes
    except OSError:
        return False


def _env_path(name: str) -> Path | None:
    raw = (os.environ.get(name) or "").strip()
    return Path(raw) if raw else None


def opus_broll_search_dirs() -> tuple[Path, ...]:
    dirs: list[Path] = []
    env = _env_path("OPUS_BROLL_DIR")
    if env is not None:
        dirs.append(env)
    dirs.extend(
        [
            REPO_ROOT / "assets" / "opus_broll",
            HERE / "assets" / "opus_broll",
            Path("/workspace/v9-assets/opus_broll"),
            Path("/cursor/stores/store-32d1f503-8b4e-4b03-903b-7f6b6ecb214a/opus_broll"),
        ]
    )
    return tuple(dirs)


def higgsfield_broll_search_dirs() -> tuple[Path, ...]:
    dirs: list[Path] = []
    env = _env_path("V9_ASSETS_DIR")
    if env is not None:
        dirs.append(env / "broll_higgsfield")
    dirs.extend(
        [
            HERE / "assets" / "broll_higgsfield",
            REPO_ROOT / "automation" / "assets" / "broll_higgsfield",
            Path("/workspace/v9-assets/broll_higgsfield"),
        ]
    )
    return tuple(dirs)


def chart_source_search_dirs() -> tuple[Path, ...]:
    dirs: list[Path] = []
    env = _env_path("CLASS_CLIPS_DIR") or _env_path("V9_ASSETS_DIR")
    if env is not None:
        dirs.append(env if env.name == "class_clips" else env / "class_clips")
        dirs.append(env)
    dirs.extend(
        [
            REPO_ROOT / "assets" / "class_clips",
            REPO_ROOT / "assets" / "zuri",
            HERE / "assets" / "class_clips",
            Path("/workspace/v9-assets/class_clips"),
        ]
    )
    return tuple(dirs)


def zuri_source_search_dirs() -> tuple[Path, ...]:
    dirs: list[Path] = []
    env = _env_path("ZURI_SOURCE_DIR")
    if env is not None:
        dirs.append(env)
    dirs.extend(
        [
            REPO_ROOT / "assets" / "zuri",
            REPO_ROOT / "assets" / "vg-clips" / "src",
            HERE / "assets" / "zuri",
            Path("/workspace/vg-clips/src"),
        ]
    )
    return tuple(dirs)


# Back-compat alias used by older call sites / debugging.
OPUS_BROLL_SEARCH_DIRS = opus_broll_search_dirs()


def _run(cmd: list[str], *, check: bool = True) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, check=check, capture_output=True, text=True)


def ffprobe_duration(path: Path) -> float:
    res = _run([
        "ffprobe", "-v", "error", "-show_entries", "format=duration",
        "-of", "default=noprint_wrappers=1:nokey=1", str(path),
    ])
    return float(res.stdout.strip())


def ffprobe_stream_duration(path: Path, stream_spec: str) -> float:
    """Return exact duration of a single stream ('v:0' or 'a:0'), falling back to container duration."""
    try:
        res = _run([
            "ffprobe", "-v", "error", "-select_streams", stream_spec,
            "-show_entries", "stream=duration", "-of", "default=noprint_wrappers=1:nokey=1",
            str(path),
        ])
        out = res.stdout.strip()
        if out and out != "N/A":
            return float(out)
    except Exception:
        pass
    return ffprobe_duration(path)


def blazer_for_shirt(shirt_key: str | None) -> str:
    """Map an Andres shirt/hook key to one of the 5 approved VG blazer wardrobe IDs."""
    return SHIRT_TO_BLAZER.get((shirt_key or "").strip().lower(), BLAZER_WARDROBE[0])


def load_zuri_manifest(path: Path | None = None) -> dict[str, Any]:
    p = path or MANIFEST_PATH
    return json.loads(p.read_text(encoding="utf-8"))


def normalize_slot(slot: str | None) -> str:
    key = (slot or "").strip().lower()
    if key in SLOTS:
        return key
    return DEFAULT_SLOT


def _as_date(when: dt.datetime | dt.date | None) -> dt.date:
    if isinstance(when, dt.datetime):
        return when.date()
    return when or dt.date.today()


def _weight_of(weights: dict[str, Any] | None, key: str) -> float:
    if not isinstance(weights, dict):
        return 0.0
    try:
        return float(weights.get(key) or 0.0)
    except (TypeError, ValueError):
        return 0.0


def _rank_unique(items: list[str] | tuple[str, ...], weights: dict[str, Any] | None, seed: int) -> list[str]:
    pool = list(items)
    if not pool:
        return []
    exploring = (seed % EXPLORE_EVERY_N_DAYS) == 0 or not weights
    if exploring:
        start = seed % len(pool)
        return pool[start:] + pool[:start]
    ranked = sorted(pool, key=lambda item: (-_weight_of(weights, item), (seed + pool.index(item)) % max(1, len(pool)), item))
    return ranked


def select_slot_package(
    lang: str,
    when: dt.datetime | dt.date | None = None,
    slot: str = DEFAULT_SLOT,
    *,
    format_weights: dict[str, Any] | None = None,
    clip_weights: dict[str, Any] | None = None,
    shirt_weights: dict[str, Any] | None = None,
    manifest: dict[str, Any] | None = None,
) -> dict[str, str]:
    """Deterministic same-day package: 3 slots never share format, shirt, or Zuri clip."""
    d = _as_date(when)
    slot_key = normalize_slot(slot)
    slot_idx = SLOTS.index(slot_key)
    lang_off = 0 if lang == "es" else 1
    seed = d.toordinal() + lang_off
    formats = _rank_unique(FORMATS, format_weights, seed)
    shirts = _rank_unique(SHIRT_ORDER, shirt_weights, seed + 3)
    data = manifest or load_zuri_manifest()
    clip_ids = [str(c.get("id") or "") for c in (data.get("clips") or []) if c.get("id")]
    clips = _rank_unique(clip_ids, clip_weights, seed + 7)
    # Guarantee uniqueness across the 3 daily slots even if ranking ties.
    fmt = formats[slot_idx % len(formats)]
    shirt = shirts[slot_idx % len(shirts)]
    clip_id = clips[slot_idx % len(clips)] if clips else ""
    return {
        "slot": slot_key,
        "format": fmt,
        "shirt": shirt,
        "clip_id": clip_id,
        "date": d.isoformat(),
        "lang": "en" if lang == "en" else "es",
    }


def select_format_for_date(
    lang: str,
    when: dt.datetime | dt.date | None = None,
    format_override: str = "auto",
    slot: str | None = None,
    format_weights: dict[str, Any] | None = None,
) -> str:
    if format_override and format_override != "auto":
        if format_override not in ALL_FORMATS:
            raise ValueError(f"Unknown format {format_override!r}; expected one of {ALL_FORMATS}")
        return format_override
    if slot:
        return select_slot_package(lang, when, slot, format_weights=format_weights)["format"]
    d = when.date() if isinstance(when, dt.datetime) else (when or dt.date.today())
    offset = 0 if lang == "es" else 1
    return FORMAT_ROTATION[(d.toordinal() + offset) % len(FORMAT_ROTATION)]


def select_zuri_clip_for_date(
    lang: str,
    when: dt.datetime | dt.date | None = None,
    manifest: dict[str, Any] | None = None,
    clip_id: str | None = None,
    slot: str | None = None,
    clip_weights: dict[str, Any] | None = None,
) -> dict[str, Any]:
    data = manifest or load_zuri_manifest()
    clips = data["clips"]
    if clip_id:
        for c in clips:
            if c["id"] == clip_id:
                return c
        raise ValueError(f"Unknown Zuri clip_id: {clip_id!r}")
    if slot:
        chosen = select_slot_package(lang, when, slot, clip_weights=clip_weights, manifest=data)["clip_id"]
        for c in clips:
            if c["id"] == chosen:
                return c
    d = when.date() if isinstance(when, dt.datetime) else (when or dt.date.today())
    offset = 0 if lang == "es" else 2
    return clips[(d.toordinal() + offset) % len(clips)]


def select_breakdown_script_for_date(
    lang: str,
    when: dt.datetime | dt.date | None = None,
) -> dict[str, Any]:
    pool = BREAKDOWN_SCRIPTS["es" if lang == "es" else "en"]
    d = when.date() if isinstance(when, dt.datetime) else (when or dt.date.today())
    return pool[d.toordinal() % len(pool)]


def select_andres_hook(
    lang: str,
    when: dt.datetime | dt.date | None = None,
    shirt_override: str | None = None,
    slot: str | None = None,
    shirt_weights: dict[str, Any] | None = None,
) -> dict[str, Any]:
    pool = ANDRES_HOOKS["es" if lang == "es" else "en"]
    if shirt_override:
        for item in pool:
            if item["shirt"] == shirt_override:
                return item
        raise ValueError(f"Unknown shirt_override {shirt_override!r}; expected one of {SHIRT_ORDER}")
    if slot:
        shirt_override = select_slot_package(lang, when, slot, shirt_weights=shirt_weights)["shirt"]
        for item in pool:
            if item["shirt"] == shirt_override:
                return item
    d = when.date() if isinstance(when, dt.datetime) else (when or dt.date.today())
    # ES and EN use opposite offsets (0 vs 3) across all 7 shirts so they NEVER wear the same shirt on the same day,
    # and a full 7-day week cycles charcoal -> olive -> cream -> navy -> burgundy -> heather -> slate with zero repeats.
    offset = 0 if lang == "es" else 3
    return pool[(d.toordinal() + offset) % len(pool)]


def resolve_opus_broll_path(broll_id: str) -> Path | None:
    """Resolve an on-theme dark moody B-roll mp4 (banned/bright off-topic clips return None or dark override)."""
    stem = broll_id[:-4] if broll_id.endswith(".mp4") else broll_id
    if stem in BANNED_OFFTOPIC_BROLL_IDS:
        return None
    dark_override = DARK_OPUS_BROLL_OVERRIDES.get(stem)
    if dark_override:
        for d in higgsfield_broll_search_dirs():
            cand = d / dark_override
            if _usable_media(cand):
                return cand
    fname = broll_id if broll_id.endswith(".mp4") else f"{broll_id}.mp4"
    for d in opus_broll_search_dirs():
        cand = d / fname
        if _usable_media(cand):
            return cand
    return None


def resolve_media_file(raw: str | Path, search_dirs: tuple[Path, ...]) -> Path | None:
    """Resolve a media path from an absolute/relative manifest entry or known asset dirs."""
    if raw is None:
        return None
    p = Path(str(raw))
    candidates: list[Path] = [p]
    if not p.is_absolute():
        candidates.extend([REPO_ROOT / p, HERE / p])
    fname = p.name
    for d in search_dirs:
        candidates.append(d / fname)
    seen: set[str] = set()
    for cand in candidates:
        key = str(cand)
        if key in seen:
            continue
        seen.add(key)
        if _usable_media(cand):
            return cand
    return None


def resolve_zuri_source_path(manifest: dict[str, Any] | None = None) -> Path | None:
    env = _env_path("ZURI_SOURCE_VIDEO")
    if env is not None and _usable_media(env):
        return env
    data = manifest or {}
    raw = data.get("source_audio_video") or f"assets/zuri/{ZURI_SOURCE_VIDEO_ID}.mp4"
    return resolve_media_file(str(raw), zuri_source_search_dirs())


def resolve_chart_source_path(raw: str | Path) -> Path | None:
    return resolve_media_file(raw, chart_source_search_dirs())


def resolve_andres_hook_path(filename: str) -> Path:
    candidates = [
        REPO_ROOT / "assets" / "andres_talking" / filename,
        Path("/workspace/andres-reference/talking_natural") / filename,
        Path("/cursor/stores/store-32d1f503-8b4e-4b03-903b-7f6b6ecb214a/andres_talking_natural") / filename,
    ]
    for c in candidates:
        if _usable_media(c):
            return c
    raise FileNotFoundError(f"Natural Andres talking hook not found: {filename} (checked {candidates})")


def _ytdlp_cmd() -> list[str] | None:
    venv_bin = Path(sys.executable).resolve().parent / "yt-dlp"
    if venv_bin.exists() and os.access(venv_bin, os.X_OK):
        return [str(venv_bin)]
    found = shutil.which("yt-dlp")
    if found:
        return [found]
    try:
        import yt_dlp  # noqa: F401
    except Exception:
        return None
    return [sys.executable, "-m", "yt_dlp"]


def download_youtube_video(video_id: str, dest: Path) -> Path | None:
    """Best-effort yt-dlp download used when Coach Zuri masters are absent from git."""
    if _usable_media(dest):
        return dest
    cmd0 = _ytdlp_cmd()
    if not cmd0 or not video_id:
        return None
    dest.parent.mkdir(parents=True, exist_ok=True)
    outtmpl = str(dest.parent / f"{video_id}.%(ext)s")
    cmd = [
        *cmd0,
        "-f", "bv*[height<=1080]+ba/b[height<=1080]/b",
        "--merge-output-format", "mp4",
        "--no-playlist",
        "--no-warnings",
        "--extractor-args", "youtube:player_client=android,ios,tv,tv_embedded",
        "-o", outtmpl,
        f"https://www.youtube.com/watch?v={video_id}",
    ]
    cookies_raw = (os.environ.get("YT_COOKIES_TXT") or "").strip()
    cookie_path: Path | None = None
    if cookies_raw:
        cookie_path = dest.parent / "yt_cookies.txt"
        cookie_path.write_text(cookies_raw if cookies_raw.endswith("\n") else cookies_raw + "\n", encoding="utf-8")
        cmd.extend(["--cookies", str(cookie_path)])
    try:
        proc = subprocess.run(cmd, timeout=240, capture_output=True, text=True)
    except (OSError, subprocess.TimeoutExpired) as exc:
        print(f"[viral_clipping] yt-dlp download failed for {video_id}: {exc}")
        return None
    produced = dest if _usable_media(dest) else None
    if produced is None:
        for cand in sorted(dest.parent.glob(f"{video_id}.*")):
            if cand.suffix.lower() in {".mp4", ".mkv", ".webm"} and _usable_media(cand):
                produced = cand
                break
    if produced is None:
        err = (proc.stderr or proc.stdout or "")[-400:]
        print(f"[viral_clipping] yt-dlp could not fetch {video_id}: {err}")
        return None
    return produced


def prepare_viral_manifest(manifest: dict[str, Any], work: Path) -> dict[str, Any]:
    """Resolve repo/workspace masters and download missing Coach Zuri videos when possible."""
    data = dict(manifest)
    work.mkdir(parents=True, exist_ok=True)
    source = resolve_zuri_source_path(data)
    source_id = str(data.get("source_audio_video_id") or ZURI_SOURCE_VIDEO_ID)
    if source is None:
        downloaded = download_youtube_video(source_id, work / f"{source_id}.mp4")
        source = downloaded
    if source is not None:
        data["source_audio_video"] = str(source)

    resolved_charts: list[str] = []
    for raw in data.get("chart_sources") or []:
        hit = resolve_chart_source_path(str(raw))
        if hit is not None:
            resolved_charts.append(str(hit))
    if not resolved_charts:
        chart_id = str(data.get("chart_source_video_id") or CHART_SOURCE_VIDEO_ID)
        downloaded_chart = download_youtube_video(chart_id, work / f"{chart_id}.mp4")
        if downloaded_chart is not None:
            resolved_charts.append(str(downloaded_chart))
        elif source is not None:
            # Same live layout is not guaranteed, but a usable 16:9 source still beats a hard miss.
            resolved_charts.append(str(source))
    data["chart_sources"] = resolved_charts
    return data


def viral_asset_inventory(manifest: dict[str, Any] | None = None) -> dict[str, Any]:
    data = manifest or load_zuri_manifest()
    brolls = _available_brolls()
    charts = _available_chart_sources(data)
    hooks = []
    for lang in ("es", "en"):
        for hook in ANDRES_HOOKS[lang]:
            try:
                hooks.append(str(resolve_andres_hook_path(hook["filename"])))
            except FileNotFoundError:
                continue
    source = resolve_zuri_source_path(data)
    missing: list[str] = []
    if source is None:
        missing.append(
            "Coach Zuri source video uoEznOQXQfI.mp4 "
            "(expected assets/zuri/uoEznOQXQfI.mp4 or /workspace/vg-clips/src/uoEznOQXQfI.mp4)"
        )
    if not charts:
        missing.append(
            "Coach Zuri chart clips Or3PKqruydQ_nas_atm.mp4 and Or3PKqruydQ_spx_pair.mp4 "
            "(expected assets/class_clips/ or /workspace/v9-assets/class_clips/)"
        )
    if not brolls:
        missing.append("OpusClip B-rolls under assets/opus_broll/")
    if len(hooks) < 14:
        missing.append("Andres talking-shirt hooks under assets/andres_talking/")
    return {
        "opus_broll_count": len(brolls),
        "opus_brolls": [str(p) for p in brolls],
        "chart_source_count": len(charts),
        "chart_sources": [str(p) for p in charts],
        "andres_hook_count": len(hooks),
        "zuri_source_found": source is not None,
        "zuri_source": str(source) if source else "",
        "missing": missing,
    }


def validate_copy(text: str, lang: str) -> None:
    low = text.lower()
    for pat in FORBIDDEN_COPY_PATTERNS:
        if re.search(pat, low):
            raise ValueError(f"Forbidden copy pattern matched ({pat}) in: {text!r}")
    if lang == "es" and re.search(r"\ben\s+bio\b", low):
        raise ValueError("Spanish copy must use 'en el perfil', never 'en bio'")


def _find_font(bold: bool = True) -> str:
    candidates = (
        [
            "/usr/share/fonts/truetype/sand-box/google/Montserrat Alternates/MontserratAlternates-ExtraBold.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
            "/usr/share/fonts/truetype/sand-box/google/Anton/Anton-Regular.ttf",
        ]
        if bold
        else [
            "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        ]
    )
    for c in candidates:
        if os.path.isfile(c):
            return c
    return ""


def _load_pil_font(size: int, bold: bool = True) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    fp = _find_font(bold=bold)
    if fp:
        return ImageFont.truetype(fp, size)
    return ImageFont.load_default()


def _format_ass_ts(sec: float) -> str:
    sec = max(0.0, sec)
    h = int(sec // 3600)
    m = int((sec % 3600) // 60)
    s = int(sec % 60)
    cs = int(round((sec - int(sec)) * 100))
    if cs >= 100:
        s += 1
        cs = 0
    return f"{h}:{m:02d}:{s:02d}.{cs:02d}"


CINEMA_GOLD_BGR = "&H002EB8F5&"      # #F5B82E in ASS BGR
CINEMA_EMERALD_BGR = "&H0084C716&"   # #16C784 in ASS BGR

POWER_WORDS_EMERALD: frozenset[str] = frozenset({
    "BARRIDO", "LIQUIDEZ", "STOPS", "STOP", "PÁNICO", "PANICO", "CIERRE",
    "CONFIRMACIÓN", "CONFIRMACION", "INVALIDACIÓN", "INVALIDACION", "1%",
    "SPX", "NAS100", "US30", "ATM", "RECAP", "SWEEP", "LIQUIDITY", "CLOSE",
    "RECLAIM", "CONFIRMATION", "INVALIDATION", "PANIC",
})


def prepare_tts_text(text: str, lang: str) -> str:
    """Normalize ticker pronunciation for Edge-TTS so NAS100 is never spoken as 'na cien'."""
    out = str(text or "")
    if str(lang).lower().startswith("es"):
        out = re.sub(r"\bNAS\s*100\b", "Nasdaq cien", out, flags=re.IGNORECASE)
        out = re.sub(r"\bNasdaq\s+100\b", "Nasdaq cien", out, flags=re.IGNORECASE)
        out = re.sub(r"\bUS\s*30\b", "U S treinta", out, flags=re.IGNORECASE)
    else:
        out = re.sub(r"\bNAS\s*100\b", "Nasdaq one hundred", out, flags=re.IGNORECASE)
        out = re.sub(r"\bUS\s*30\b", "U S thirty", out, flags=re.IGNORECASE)
    return out


def _is_emerald_power_word(word: str) -> bool:
    clean = re.sub(r"^[^A-Z0-9%ÁÉÍÓÚÜÑ]+|[^A-Z0-9%ÁÉÍÓÚÜÑ]+$", "", word.upper())
    return clean in POWER_WORDS_EMERALD


def _format_ass_balanced_lines(words: list[str], styled_words: list[str]) -> str:
    clean = " ".join(words)
    if len(clean) > 16 and len(styled_words) >= 2:
        mid = len(clean) / 2.0
        best_split = 1
        best_diff = 1e9
        acc = 0
        for i in range(1, len(words)):
            acc += len(words[i - 1]) + (1 if i > 1 else 0)
            diff = abs(acc - mid)
            if diff < best_diff:
                best_diff = diff
                best_split = i
        return " ".join(styled_words[:best_split]) + "\\N" + " ".join(styled_words[best_split:])
    return " ".join(styled_words)


def build_viral_ass(
    cues: list[tuple[float, float, str, int]],
    out_ass: Path,
    *,
    time_offset: float = 0.0,
    accent_bgr: str = "&H0047E0FF&",
    emerald_bgr: str = CINEMA_EMERALD_BGR,
    margin_v: int = 390,
    margin_l: int = 80,
    margin_r: int = 80,
    font_size: int = 70,
    word_chunks: list[dict[str, Any]] | None = None,
) -> Path:
    """Generate true Hormozi / OpusClip word-by-word kinetic captions in the lower safe zone (y~1370-1530px).

    When word_chunks is provided, highlights each word in real time as it is spoken (white inactive words,
    vibrant cinema gold or emerald on active trading power words) with a crisp \t pop-in on chunk entrance.
    Never emits any disclaimer text in the ASS track and never splits NAS100 into 'NA 100'.
    """
    header = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {W}
PlayResY: {H}
WrapStyle: 0
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Viral,DejaVu Sans,{font_size},&H00FFFFFF&,{accent_bgr},&H00000000&,&HA0000000&,-1,0,0,0,100,100,1,0,1,7,4,2,{margin_l},{margin_r},{margin_v},1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    lines = [header]

    if word_chunks:
        if accent_bgr == "&H0047E0FF&":
            accent_bgr = CINEMA_GOLD_BGR
        for chunk in word_chunks:
            w_entries = chunk.get("words") or []
            if not w_entries:
                continue
            words = [dc.normalize_caption_display(str(w["text"])).strip().upper() for w in w_entries]
            joined = " ".join(words)
            if not joined or "SOLO EDUCATIVO" in joined or "EDUCATIONAL ONLY" in joined:
                continue
            for active_i, w_entry in enumerate(w_entries):
                w_start = float(w_entry["start"])
                w_end = float(w_entry["end"])
                if w_end <= w_start:
                    w_end = w_start + 0.05
                styled_words: list[str] = []
                for idx, w in enumerate(words):
                    if idx == active_i:
                        color = emerald_bgr if _is_emerald_power_word(w) else accent_bgr
                        styled_words.append(f"{{\\c{color}\\fscx109\\fscy109}}{w}{{\\c&H00FFFFFF&\\fscx100\\fscy100}}")
                    else:
                        styled_words.append(w)
                body = _format_ass_balanced_lines(words, styled_words)
                t0 = _format_ass_ts(w_start + time_offset)
                t1 = _format_ass_ts(w_end + time_offset)
                # Subtle kinetic pop-in on chunk entrance (first word), crisp instant swap for subsequent words
                anim = "{\\fscx92\\fscy92\\t(0,95,\\fscx100\\fscy100)}" if active_i == 0 else ""
                lines.append(f"Dialogue: 0,{t0},{t1},Viral,,0,0,0,,{anim}{body}")
    else:
        for start, end, text, hl_idx in cues:
            clean = dc.normalize_caption_display(text).strip().upper()
            if not clean:
                continue
            if "SOLO EDUCATIVO" in clean or "EDUCATIONAL ONLY" in clean:
                continue
            words = clean.split()
            styled_words = []
            for idx, w in enumerate(words):
                if idx == hl_idx:
                    color = emerald_bgr if _is_emerald_power_word(w) else accent_bgr
                    styled_words.append(f"{{\\c{color}\\fscx109\\fscy109}}{w}{{\\c&H00FFFFFF&\\fscx100\\fscy100}}")
                else:
                    styled_words.append(w)
            body = _format_ass_balanced_lines(words, styled_words)
            t0 = _format_ass_ts(start + time_offset)
            t1 = _format_ass_ts(end + time_offset)
            lines.append(f"Dialogue: 0,{t0},{t1},Viral,,0,0,0,,{{\\fscx92\\fscy92\\t(0,95,\\fscx100\\fscy100)}}{body}")

    out_ass.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return out_ass


def render_top_headline_png(text: str, out_png: Path, *, accent_rgb: tuple[int, int, int] = (255, 224, 71)) -> Path:
    """Render a sleek high-contrast cold-open headline pill (shown for 2.5s only)."""
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    font = _load_pil_font(54, bold=True)
    label = text.strip().upper()
    bbox = draw.textbbox((0, 0), label, font=font)
    tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
    pad_x, pad_y = 44, 24
    bx0 = max(60, (W - tw) // 2 - pad_x)
    bx1 = min(W - 60, (W + tw) // 2 + pad_x)
    by0 = 230
    by1 = by0 + th + pad_y * 2
    draw.rounded_rectangle([bx0, by0, bx1, by1], radius=24, fill=(10, 14, 20, 215), outline=accent_rgb + (255,), width=4)
    tx = (W - tw) // 2
    ty = by0 + pad_y - bbox[1]
    draw.text((tx, ty), label, font=font, fill=accent_rgb + (255,))
    img.save(out_png)
    return out_png


def render_live_pill_png(text: str, out_png: Path) -> Path:
    """Render a subtle, sleek top-left pill ('Coach Zuri · En vivo' / 'Coach Zuri · Live')."""
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    font = _load_pil_font(34, bold=True)
    bbox = draw.textbbox((0, 0), text, font=font)
    tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
    x0, y0 = 56, 148
    pad_x, pad_y = 28, 16
    dot_r = 9
    x1 = x0 + pad_x * 2 + dot_r * 2 + 16 + tw
    y1 = y0 + th + pad_y * 2
    draw.rounded_rectangle([x0, y0, x1, y1], radius=22, fill=(12, 16, 24, 195), outline=(255, 255, 255, 70), width=2)
    cy = (y0 + y1) // 2
    cx = x0 + pad_x + dot_r
    draw.ellipse([cx - dot_r, cy - dot_r, cx + dot_r, cy + dot_r], fill=(239, 68, 68, 255))
    draw.text((cx + dot_r + 14, y0 + pad_y - bbox[1]), text, font=font, fill=(248, 250, 252, 245))
    img.save(out_png)
    return out_png


def render_minimal_closing_png(lang: str, out_png: Path) -> Path:
    """Render a sleek modern ~2.6s frosted dark-glass closing CTA overlay over blurred moving B-roll."""
    lang_key = "es" if lang == "es" else "en"
    headline = CLOSING_CTA_HEADLINE[lang_key]
    pill = CLOSING_CTA_PILL[lang_key]
    disc = CLOSING_DISCLAIMER[lang_key]
    validate_copy(headline, lang_key)
    validate_copy(pill, lang_key)

    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    # Translucent dark tint so blurred moving B-roll stays rich behind the glass card
    draw.rectangle([0, 0, W, H], fill=(8, 12, 20, 122))

    # Centered frosted dark-glass card with subtle warm gold accent border
    cx0, cy0, cx1, cy1 = 76, 715, W - 76, 1110
    # Soft outer shadow
    draw.rounded_rectangle([cx0 - 6, cy0 + 10, cx1 + 6, cy1 + 18], radius=44, fill=(0, 0, 0, 115))
    # Frosted dark-glass surface
    draw.rounded_rectangle(
        [cx0, cy0, cx1, cy1],
        radius=40,
        fill=(14, 18, 28, 226),
        outline=(245, 197, 66, 205),
        width=3,
    )
    # Subtle inner glass top rim highlight
    draw.rounded_rectangle(
        [cx0 + 6, cy0 + 6, cx1 - 6, cy1 - 6],
        radius=35,
        outline=(255, 255, 255, 34),
        width=1,
    )

    # Subtle warm gold top accent bar
    bar_w, bar_h = 112, 6
    draw.rounded_rectangle(
        [(W - bar_w) // 2, cy0 + 44, (W + bar_w) // 2, cy0 + 44 + bar_h],
        radius=3,
        fill=(245, 197, 66, 240),
    )

    # Clean bold 2-line centered headline
    if lang_key == "es":
        line1, line2 = "VECTOR GAMES +", "CALCULADORA 1% GRATIS"
    else:
        line1, line2 = "VECTOR GAMES +", "FREE 1% CALCULATOR"

    f_head1 = _load_pil_font(54, bold=True)
    f_head2 = _load_pil_font(50, bold=True)

    b1 = draw.textbbox((0, 0), line1, font=f_head1)
    w1, h1 = b1[2] - b1[0], b1[3] - b1[1]
    y1 = cy0 + 96
    draw.text(((W - w1) // 2, y1 - b1[1]), line1, font=f_head1, fill=(255, 255, 255, 255))

    b2 = draw.textbbox((0, 0), line2, font=f_head2)
    w2, h2 = b2[2] - b2[0], b2[3] - b2[1]
    y2 = y1 + h1 + 22
    draw.text(((W - w2) // 2, y2 - b2[1]), line2, font=f_head2, fill=(248, 224, 140, 255))

    # Bright warm-gold action pill button
    f_pill = _load_pil_font(38, bold=True)
    pb = draw.textbbox((0, 0), pill, font=f_pill)
    pw, ph = pb[2] - pb[0], pb[3] - pb[1]
    pill_pad_x, pill_pad_y = 44, 24
    px0 = max(cx0 + 36, (W - pw) // 2 - pill_pad_x)
    px1 = min(cx1 - 36, (W + pw) // 2 + pill_pad_x)
    py0 = y2 + h2 + 64
    py1 = py0 + ph + pill_pad_y * 2
    draw.rounded_rectangle(
        [px0, py0, px1, py1],
        radius=44,
        fill=(245, 197, 66, 255),
        outline=(255, 238, 175, 220),
        width=2,
    )
    draw.text(((W - pw) // 2, py0 + pill_pad_y - pb[1]), pill, font=f_pill, fill=(14, 18, 28, 255))

    # Single small clean closing disclaimer at bottom safe zone
    f_disc = _load_pil_font(28, bold=False)
    db = draw.textbbox((0, 0), disc, font=f_disc)
    dw = db[2] - db[0]
    draw.text(((W - dw) // 2, H - 250), disc, font=f_disc, fill=(220, 226, 236, 215))

    img.save(out_png)
    return out_png


def generate_sfx_wav(kind: str, out_wav: Path, duration: float = 0.45, sr: int = 48000) -> Path:
    """Synthesize crisp subtle transition SFX (whoosh / riser / bass_hit) without external files."""
    n = int(duration * sr)
    rng = random.Random(42 if kind == "whoosh" else 99)
    samples = []
    lp = 0.0
    for i in range(n):
        t = i / sr
        p = i / max(1, n - 1)
        if kind == "whoosh":
            env = math.sin(math.pi * p) ** 1.6
            alpha = 0.05 + 0.35 * math.sin(math.pi * p)
            lp = lp + alpha * (rng.uniform(-1.0, 1.0) - lp)
            val = lp * env * 0.45
        elif kind == "riser":
            env = (p ** 1.8) * (1.0 - max(0.0, (p - 0.9) * 10.0))
            freq = 120.0 + 620.0 * (p ** 2.0)
            val = math.sin(2.0 * math.pi * freq * t) * env * 0.30
        elif kind == "pop":
            env = math.exp(-t * 28.0) * math.sin(min(1.0, t / 0.008) * math.pi * 0.5)
            freq = 190.0 + 520.0 * math.exp(-t * 32.0)
            val = math.sin(2.0 * math.pi * freq * t) * env * 0.48
        else:  # bass_hit
            env = math.exp(-t * 9.5)
            freq = 95.0 * math.exp(-t * 3.5) + 38.0
            val = math.sin(2.0 * math.pi * freq * t) * env * 0.55
        samples.append(max(-32767, min(32767, int(val * 32767))))
    with wave.open(str(out_wav), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(struct.pack(f"<{len(samples)}h", *samples))
    return out_wav


def _available_brolls() -> list[Path]:
    """Return ONLY cohesive dark moody trading/night-NYC B-roll clips (zero bright/clashing/off-topic)."""
    found: list[Path] = []
    seen: set[str] = set()
    for bid in OPUS_BROLL_IDS:
        path = resolve_opus_broll_path(bid)
        if path is None or path.stem in BANNED_OFFTOPIC_BROLL_IDS:
            continue
        if path.stem in DARK_OPUS_BROLL_OVERRIDES:
            continue
        key = str(path.resolve())
        if key not in seen:
            found.append(path)
            seen.add(key)
    for name in HIGGSFIELD_BROLL_NAMES:
        stem = name[:-4] if name.endswith(".mp4") else name
        if stem in BANNED_OFFTOPIC_BROLL_IDS:
            continue
        for folder in higgsfield_broll_search_dirs():
            cand = folder / name
            if not _usable_media(cand):
                continue
            key = str(cand.resolve())
            if key not in seen:
                found.append(cand)
                seen.add(key)
            break
    return found


def _select_cta_backdrop_clip(exclude_stems: set[str] | None = None) -> Path | None:
    """Pick an on-theme night-city skyline bokeh or dark trading terminal clip for the closing CTA backdrop."""
    excluded = exclude_stems or set()
    brolls = _available_brolls()
    by_name = {p.name: p for p in brolls}
    for preferred in CTA_BACKDROP_PRIORITY:
        cand = by_name.get(preferred)
        if cand is not None and cand.stem not in excluded:
            return cand
    for p in brolls:
        if p.stem not in BANNED_OFFTOPIC_BROLL_IDS and p.stem not in excluded:
            return p
    for preferred in CTA_BACKDROP_PRIORITY:
        if preferred in by_name:
            return by_name[preferred]
    return brolls[0] if brolls else None


def _available_chart_sources(manifest: dict[str, Any]) -> list[Path]:
    """Return crisp single-panel dark TradingView charts interleaved with live Coach Zuri chart recordings."""
    single_panel: list[Path] = []
    multi_panel: list[Path] = []
    seen: set[str] = set()

    for name in SINGLE_PANEL_CHART_NAMES:
        for folder in (HERE / "assets" / "broll", REPO_ROOT / "automation" / "assets" / "broll"):
            cand = folder / name
            if _usable_media(cand):
                key = str(cand.resolve())
                if key not in seen:
                    single_panel.append(cand)
                    seen.add(key)
                break

    for raw in manifest.get("chart_sources", []) or []:
        path = resolve_chart_source_path(str(raw))
        if path is None and _usable_media(raw):
            path = Path(str(raw))
        if path is None:
            continue
        key = str(path.resolve())
        if key not in seen:
            multi_panel.append(path)
            seen.add(key)

    # Interleave razor-sharp single-panel charts (first!) with Coach Zuri live class panels
    found: list[Path] = []
    max_len = max(len(single_panel), len(multi_panel))
    for i in range(max_len):
        if i < len(single_panel):
            found.append(single_panel[i])
        if i < len(multi_panel):
            found.append(multi_panel[i])
    return found


def _select_chart_crop_for_source(
    src: Path,
    crop_key: str,
    seg_idx: int,
) -> tuple[int, int, int, int] | None:
    """Compute a true ~9:16 single-panel crop box for any chart source (zero 16:9 letterboxing)."""
    width, height = ffprobe_video_size(src)
    if width <= 0 or height <= 0:
        return None
    # 1920x1080 Coach Zuri multi-chart desktop recording -> isolate ONE single candle panel
    if width >= 1900 and height >= 1000:
        crop = CHART_CROPS.get(crop_key) or CHART_CROPS["nas_top"]
        cw, ch, cx, cy = crop
        if width >= cx + cw and height >= cy + ch:
            return crop
    # 1080x492 single-panel dark TradingView chart -> exact 9:16 vertical window around active candles
    if width >= 900 and 400 <= height <= 600:
        crop = SINGLE_PANEL_CHART_CROPS[seg_idx % len(SINGLE_PANEL_CHART_CROPS)]
        cw, ch, cx, cy = crop
        if width >= cx + cw and height >= cy + ch:
            return crop
    # Generic landscape chart fallback -> dynamic centered 9:16 vertical crop (never letterbox)
    if width > height:
        ch = height - (height % 2)
        cw = max(64, int(round(ch * 9.0 / 16.0)) // 2 * 2)
        cw = min(cw, width - (width % 2))
        max_x = max(0, width - cw)
        # Vary horizontal window smoothly across segments
        frac = (0.28, 0.50, 0.65, 0.38, 0.58)[seg_idx % 5]
        cx = int(round(max_x * frac)) // 2 * 2
        return (cw, ch, cx, 0)
    return None


def ffprobe_video_size(path: Path) -> tuple[int, int]:
    res = _run([
        "ffprobe", "-v", "error", "-select_streams", "v:0",
        "-show_entries", "stream=width,height",
        "-of", "csv=p=0", str(path),
    ])
    parts = [p for p in res.stdout.strip().replace("x", ",").split(",") if p]
    if len(parts) < 2:
        return (0, 0)
    return int(float(parts[0])), int(float(parts[1]))


def _chart_crop_fits(path: Path, crop: tuple[int, int, int, int]) -> bool:
    width, height = ffprobe_video_size(path)
    cw, ch, cx, cy = crop
    return width >= cx + cw and height >= cy + ch


def _broll_fill_vf(frames: int) -> str:
    return (
        f"scale=1160:2062:force_original_aspect_ratio=increase:flags=lanczos,"
        f"crop=1160:2062,"
        f"zoompan=z='1.0+0.06*(on/{frames})':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d=1:s={W}x{H}:fps={FPS},"
        f"eq=brightness=-0.02:contrast=1.10:saturation=1.08,vignette=PI/5,format=yuv420p"
    )


def _should_use_native_chart(
    crop: tuple[int, int, int, int] | None,
    *,
    force_native: bool = False,
) -> bool:
    """Use the native 1080x1920 animated chart renderer for candle_breakdown or narrow (<540px) desktop crops."""
    if force_native or crop is None:
        return True
    cw = int(crop[0])
    return cw < 540


def match_opus_broll_for_text(text: str, default: str = "broll_focused_risk_plan") -> str:
    """Resolve a semantic keyword or caption phrase to one of OPUS_BROLL_IDS using word-boundary scoring."""
    raw = (text or "").strip()
    if raw in OPUS_BROLL_IDS:
        return raw
    low = raw.lower()
    best_bid = default
    best_score = 0
    for bid, keywords in OPUS_BROLL_KEYWORDS.items():
        score = sum(
            len(kw)
            for kw in keywords
            if re.search(rf"(?<!w){re.escape(kw)}(?!w)", low)
        )
        if score > best_score:
            best_score = score
            best_bid = bid
    return best_bid


def _extract_beat_boundaries(
    spoken: str,
    word_timings: list[dict[str, Any]],
    total_dur: float,
) -> list[float]:
    """Extract natural sentence/clause end timestamps from WordBoundary timings for non-robotic visual cuts."""
    if not spoken or not word_timings:
        return []
    tokens = spoken.split()
    boundaries: list[float] = []
    n = min(len(tokens), len(word_timings))
    for i in range(n):
        tok = tokens[i].strip()
        if tok and tok[-1] in ".?!…":
            t_end = float(word_timings[i].get("end", 0.0)) + 0.12
            if 1.8 < t_end < total_dur - 1.5:
                if not boundaries or (t_end - boundaries[-1]) >= 2.0:
                    boundaries.append(round(t_end, 3))
    return boundaries


def _pick_unused_dark_broll(
    preferred: Path | None,
    pool: list[Path],
    used_stems: set[str],
) -> Path | None:
    """Strictly enforce anti-repeat across a single Short: never show the same B-roll clip twice."""
    if (
        preferred is not None
        and _usable_media(preferred)
        and preferred.stem not in BANNED_OFFTOPIC_BROLL_IDS
        and preferred.stem not in used_stems
    ):
        used_stems.add(preferred.stem)
        return preferred
    for cand in pool:
        if cand.stem in BANNED_OFFTOPIC_BROLL_IDS or cand.stem in used_stems:
            continue
        if _usable_media(cand):
            used_stems.add(cand.stem)
            return cand
    return None


def build_opus_timeline(
    duration: float,
    broll_cues: list[tuple[float, float, str, str]] | None = None,
    *,
    cut_len: float = 2.2,
    beat_boundaries: list[float] | None = None,
    mix_broll: bool = False,
    hook_pacing: bool = False,
) -> list[dict[str, Any]]:
    """Build an exact non-overlapping visual timeline with natural varied pacing (zero robotic 4s/2s loops)."""
    clean_cues: list[tuple[float, float, str, str]] = []
    for raw in broll_cues or []:
        s = max(0.0, min(duration, float(raw[0])))
        e = max(0.0, min(duration, float(raw[1])))
        if e - s < 0.35:
            continue
        broll_id = match_opus_broll_for_text(str(raw[2]))
        sfx = str(raw[3]) if len(raw) > 3 else "whoosh"
        if clean_cues and s < clean_cues[-1][1]:
            s = clean_cues[-1][1]
            if e - s < 0.35:
                continue
        clean_cues.append((s, e, broll_id, sfx))

    if mix_broll and not clean_cues:
        # Natural varied editorial rhythm synced to script sentence beats (never a fixed 4s/2s metronome).
        # Strictly alternates animated chart beats with cohesive dark moody B-roll cutaways
        # so consecutive chart clips never jump-cut awkwardly into each other.
        # When hook_pacing=True, the opening 0:00-0:10 hook uses punchier 2.0-2.8s cuts to lock retention,
        # then transitions into fuller 3.0-4.5s chart beats for core candle breakdown comprehension.
        varied_chart_durs = (4.1, 3.4, 4.4, 3.7, 4.3, 3.2, 3.9, 3.5) if hook_pacing else (4.6, 3.8, 5.2, 4.1, 4.9, 3.5, 4.4, 3.9)
        varied_broll_durs = (2.1, 2.4, 2.2, 2.6, 2.3, 2.5, 2.1, 2.4) if hook_pacing else (2.3, 2.7, 2.1, 2.5, 2.4, 2.8, 2.2, 2.6)
        hook_chart_durs = (2.4, 2.6)
        hook_broll_durs = (2.0, 2.2)
        beats = sorted(b for b in (beat_boundaries or []) if 1.8 < b < duration - 1.5)

        segments: list[dict[str, Any]] = []
        cursor = 0.0
        chart_idx = 0
        broll_idx = 0

        while duration - cursor > 0.08:
            rem = duration - cursor
            in_hook = hook_pacing and cursor < 9.5
            last_kind = segments[-1]["kind"] if segments else None
            want_broll = last_kind == "chart" and rem >= 3.2
            if want_broll:
                if in_hook:
                    target = hook_broll_durs[broll_idx % len(hook_broll_durs)]
                else:
                    target = varied_broll_durs[broll_idx % len(varied_broll_durs)]
                if rem - target < 2.0 and rem <= 4.4:
                    seg_d = rem
                else:
                    seg_d = min(rem, target)
                segments.append({"kind": "broll", "start": cursor, "end": cursor + seg_d, "broll_id": None, "sfx": "whoosh"})
                cursor += seg_d
                broll_idx += 1
            elif last_kind == "chart":
                segments[-1]["end"] = duration
                cursor = duration
            else:
                if in_hook:
                    target = hook_chart_durs[chart_idx % len(hook_chart_durs)]
                    seg_d = min(rem, target) if rem > target + 1.2 else rem
                else:
                    target = varied_chart_durs[chart_idx % len(varied_chart_durs)]
                    snap = next((b for b in beats if (cursor + 2.6) <= b <= (cursor + target + 0.9)), None)
                    if snap is not None and (duration - snap) >= 3.2:
                        seg_d = snap - cursor
                    else:
                        seg_d = rem if rem <= target + 1.4 else target
                segments.append({"kind": "chart", "start": cursor, "end": cursor + seg_d, "broll_id": None, "sfx": None})
                cursor += seg_d
                chart_idx += 1
        return segments

    segments = []
    cursor = 0.0

    def _fill_charts(start_t: float, end_t: float) -> None:
        cur = start_t
        step = 0
        while end_t - cur > 0.08:
            rem = end_t - cur
            # Subtle organic variation around cut_len instead of identical metronomic cuts
            varied = cut_len * (1.15 if step % 3 == 0 else (0.92 if step % 3 == 1 else 1.05))
            seg_d = rem if rem <= varied + 0.75 else varied
            segments.append({"kind": "chart", "start": cur, "end": cur + seg_d, "broll_id": None, "sfx": None})
            cur += seg_d
            step += 1

    for s, e, bid, sfx in clean_cues:
        if s - cursor > 0.08:
            _fill_charts(cursor, s)
        segments.append({"kind": "broll", "start": s, "end": e, "broll_id": bid, "sfx": sfx})
        cursor = e

    if duration - cursor > 0.08:
        _fill_charts(cursor, duration)

    return segments


def _render_chart_montage(
    duration: float,
    work: Path,
    out_mp4: Path,
    *,
    manifest: dict[str, Any],
    primary_crop_key: str = "nas_top",
    cut_len: float = 2.2,
    mix_broll: bool = False,
    broll_cues: list[tuple[float, float, str, str]] | None = None,
    beat_boundaries: list[float] | None = None,
    intro_blazer_clip: Path | None = None,
    intro_blazer_portrait: Path | None = None,
    intro_blazer_dur: float = 0.0,
    lang: str = "es",
    prefer_native_charts: bool = False,
    used_broll_stems: set[str] | None = None,
    hook_pacing: bool = False,
    sfx_events_out: list[tuple[float, str, float | None]] | None = None,
) -> Path:
    """Build a crisp 1080x1920@30fps full-bleed 9:16 chart & dark moody B-roll montage.

    Never renders a frozen static portrait photo as a speaking host in unattended runs;
    strictly enforces zero B-roll repetition within the same Short.
    """
    charts = _available_chart_sources(manifest)
    brolls = _available_brolls()
    if not charts and not brolls:
        raise FileNotFoundError("No Coach Zuri chart clips or B-roll assets found on disk")

    crop_keys = list(CHART_CROPS.keys())
    start_idx = crop_keys.index(primary_crop_key) if primary_crop_key in crop_keys else 0

    seg_files: list[Path] = []
    rem_start = 0.0
    if intro_blazer_clip is not None and _usable_media(intro_blazer_clip) and intro_blazer_dur >= 0.6:
        ib_dur = min(float(intro_blazer_dur), max(0.8, duration - 1.0))
        ib_frames = max(2, int(round(ib_dur * FPS)))
        ib_out = work / "chart_seg_intro_blazer.mp4"
        _run([
            "ffmpeg", "-y", "-i", str(intro_blazer_clip),
            "-t", f"{ib_dur:.3f}", "-an",
            "-vf", (
                f"scale=1134:2016:force_original_aspect_ratio=increase:flags=lanczos,"
                f"crop=1134:2016,"
                f"zoompan=z='1.0+0.03*(on/{ib_frames})':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d=1:s={W}x{H}:fps={FPS},"
                f"format=yuv420p"
            ),
            "-r", str(FPS),
            "-c:v", "libx264", "-preset", "fast", "-crf", "18", "-pix_fmt", "yuv420p",
            str(ib_out),
        ])
        seg_files.append(ib_out)
        rem_start = ib_dur

    rem_dur = max(0.4, duration - rem_start)
    shifted_cues: list[tuple[float, float, str, str]] = []
    for c in broll_cues or []:
        cs = max(0.0, float(c[0]) - rem_start)
        ce = max(0.0, float(c[1]) - rem_start)
        if ce - cs >= 0.35:
            shifted_cues.append((cs, ce, str(c[2]), str(c[3]) if len(c) > 3 else "whoosh"))

    shifted_beats = [b - rem_start for b in (beat_boundaries or []) if (b - rem_start) > 1.8]
    timeline = build_opus_timeline(
        rem_dur,
        broll_cues=shifted_cues or None,
        cut_len=cut_len,
        beat_boundaries=shifted_beats or None,
        mix_broll=mix_broll,
        hook_pacing=hook_pacing,
    )

    if used_broll_stems is None:
        used_broll_stems = set()
    chart_seg_count = 0
    for seg_i, seg in enumerate(timeline):
        is_last = seg_i == len(timeline) - 1
        abs_start = rem_start + float(seg["start"])
        seg_dur = max(0.1, float(seg["end"]) - float(seg["start"])) + (0.25 if is_last else 0.0)
        seg_out = work / f"chart_seg_{seg_i:02d}.mp4"
        frames = max(2, int(round(seg_dur * FPS)))

        chosen_broll: Path | None = None
        if seg["kind"] == "broll":
            preferred = resolve_opus_broll_path(seg["broll_id"]) if seg["broll_id"] else None
            chosen_broll = _pick_unused_dark_broll(preferred, brolls, used_broll_stems)

        if chosen_broll is not None:
            if sfx_events_out is not None:
                sfx_events_out.append((max(0.0, abs_start - 0.04), "whoosh", -16.0))
            src_dur = max(1.0, ffprobe_duration(chosen_broll))
            ss = 0.25 if src_dur > seg_dur + 0.4 else 0.0
            vf = _broll_fill_vf(frames)
            _run([
                "ffmpeg", "-y", "-ss", f"{ss:.2f}", "-i", str(chosen_broll), "-t", f"{seg_dur:.3f}",
                "-an", "-vf", vf, "-r", str(FPS),
                "-c:v", "libx264", "-preset", "fast", "-crf", "19", "-pix_fmt", "yuv420p",
                str(seg_out),
            ])
        else:
            scene_idx = chart_seg_count
            scene_key = cr.scene_for_index(scene_idx)
            ck = crop_keys[(start_idx + chart_seg_count) % len(crop_keys)]
            src = charts[chart_seg_count % len(charts)] if charts else None
            crop = _select_chart_crop_for_source(src, ck, chart_seg_count) if src is not None else None
            chart_seg_count += 1
            if _should_use_native_chart(crop, force_native=prefer_native_charts):
                cr.render_native_chart_segment(
                    scene_key=scene_key,
                    duration=seg_dur,
                    out_mp4=seg_out,
                    lang=lang,
                    seed=scene_idx,
                )
                if sfx_events_out is not None:
                    if scene_key == "ny_open_sweep":
                        sfx_events_out.append((abs_start + seg_dur * 0.48, "sub_drop", -12.0))
                    elif scene_key == "bullish_reclaim":
                        sfx_events_out.append((abs_start + seg_dur * 0.44, "confirm_chime", -15.0))
            else:
                assert src is not None and crop is not None
                src_dur = max(1.0, ffprobe_duration(src))
                ss = (scene_idx * 1.15) % max(0.3, src_dur - seg_dur - 0.1) if src_dur > seg_dur + 0.35 else 0.0
                cw, ch, cx, cy = crop
                zoom_expr = f"1.0+0.07*(on/{frames})" if chart_seg_count % 2 == 1 else f"1.06-0.05*(on/{frames})"
                vf = (
                    f"crop={cw}:{ch}:{cx}:{cy},"
                    f"scale=1160:2062:flags=lanczos,"
                    f"unsharp=5:5:0.6:3:3:0.3,"
                    f"zoompan=z='{zoom_expr}':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d=1:s={W}x{H}:fps={FPS},"
                    f"eq=contrast=1.14:saturation=1.18:brightness=0.04,"
                    f"format=yuv420p"
                )
                loop_args = ["-stream_loop", "-1"] if src_dur < seg_dur + 0.15 else []
                _run([
                    "ffmpeg", "-y", *loop_args, "-ss", f"{ss:.2f}", "-i", str(src), "-t", f"{seg_dur:.3f}",
                    "-an", "-vf", vf, "-r", str(FPS),
                    "-c:v", "libx264", "-preset", "fast", "-crf", "19", "-pix_fmt", "yuv420p",
                    str(seg_out),
                ])

        seg_files.append(seg_out)

    if len(seg_files) == 1:
        _run([
            "ffmpeg", "-y", "-i", str(seg_files[0]),
            "-vf", f"trim=0:{duration:.3f},setpts=PTS-STARTPTS,fps={FPS},format=yuv420p",
            "-c:v", "libx264", "-preset", "fast", "-crf", "18",
            "-r", str(FPS), "-pix_fmt", "yuv420p", "-an", str(out_mp4),
        ])
    else:
        fc_inputs: list[str] = []
        fc_parts: list[str] = []
        for idx, sf in enumerate(seg_files):
            fc_inputs.extend(["-i", str(sf)])
            fc_parts.append(f"[{idx}:v]scale={W}:{H},setsar=1,fps={FPS},format=yuv420p,setpts=PTS-STARTPTS[v{idx}]")
        v_refs = "".join(f"[v{idx}]" for idx in range(len(seg_files)))
        fc_parts.append(f"{v_refs}concat=n={len(seg_files)}:v=1:a=0,trim=0:{duration:.3f},setpts=PTS-STARTPTS[vout]")
        _run([
            "ffmpeg", "-y", *fc_inputs,
            "-filter_complex", ";".join(fc_parts),
            "-map", "[vout]",
            "-c:v", "libx264", "-preset", "fast", "-crf", "18",
            "-r", str(FPS), "-pix_fmt", "yuv420p", "-an", str(out_mp4),
        ])
    return out_mp4


def _mix_audio_with_cue_sfx(
    voice_wav: Path,
    duration: float,
    out_wav: Path,
    *,
    intro_sfx: tuple[Path, float] | None = None,
    cue_sfx: list[tuple[float, Path, float]] | None = None,
) -> Path:
    """Mix Coach Zuri voice with subtle transition SFX at intro and every OpusClip semantic B-roll cut-in."""
    inputs: list[str] = ["-i", str(voice_wav)]
    filters: list[str] = ["[0:a]aformat=sample_fmts=fltp:sample_rates=48000:channel_layouts=stereo[v0]"]
    mix_labels: list[str] = ["[v0]"]
    idx = 1

    events: list[tuple[float, Path, float]] = []
    if intro_sfx is not None:
        events.append((0.0, intro_sfx[0], intro_sfx[1]))
    for t_s, wav_p, vol in cue_sfx or []:
        if 0.0 <= t_s < duration - 0.15:
            events.append((t_s, wav_p, vol))

    for t_s, wav_p, vol in events:
        inputs.extend(["-i", str(wav_p)])
        delay_ms = max(0, int(round(t_s * 1000)))
        lbl = f"s{idx}"
        delay_part = f"adelay={delay_ms}|{delay_ms}," if delay_ms > 0 else ""
        filters.append(
            f"[{idx}:a]volume={vol:.2f},aformat=sample_fmts=fltp:sample_rates=48000:channel_layouts=stereo,{delay_part}apad=whole_dur={duration:.3f}[{lbl}]"
        )
        mix_labels.append(f"[{lbl}]")
        idx += 1

    if len(mix_labels) == 1:
        _run(["ffmpeg", "-y", "-i", str(voice_wav), "-t", f"{duration:.3f}", "-ar", "48000", "-ac", "2", str(out_wav)])
        return out_wav

    fc = ";".join(filters) + f";{''.join(mix_labels)}amix=inputs={len(mix_labels)}:duration=first:normalize=0:dropout_transition=0[a]"
    _run([
        "ffmpeg", "-y", *inputs, "-t", f"{duration:.3f}",
        "-filter_complex", fc, "-map", "[a]", "-ar", "48000", "-ac", "2", str(out_wav),
    ])
    return out_wav


def _render_closing_clip(
    lang: str,
    duration: float,
    work: Path,
    out_mp4: Path,
    *,
    sfx_pop: Path | None = None,
    cta_backdrop: Path | None = None,
    used_broll_stems: set[str] | None = None,
    bed_offset_s: float = 0.0,
) -> Path:
    """Render the sleek ~2.6s animated dark-glass CTA clip with warm-gold accent shimmer & music swell."""
    overlay_png = render_minimal_closing_png(lang, work / "closing_overlay.png")
    if cta_backdrop is None:
        cta_backdrop = _select_cta_backdrop_clip(exclude_stems=used_broll_stems)
    if cta_backdrop is not None and used_broll_stems is not None:
        used_broll_stems.add(cta_backdrop.stem)

    # Render seamless CTA audio tail (continuous dark cinematic bed swell + crisp confirm chime, zero dead silence)
    cta_audio_wav = afx.generate_cta_audio_tail(
        duration,
        work / "closing_audio.wav",
        bed_offset_s=bed_offset_s,
    )
    audio_inputs = ["-i", str(cta_audio_wav)]
    audio_filter = (
        f";[2:a]aformat=sample_fmts=fltp:sample_rates=48000:channel_layouts=stereo,"
        f"apad=whole_dur={duration:.3f},atrim=0:{duration:.3f}[a]"
    )
    audio_map = "[a]"

    # Feathered soft diagonal warm-gold glass sheen PNG (zero hard vertical box edges)
    shimmer_png = work / "closing_shimmer.png"
    sw, sh = 260, 395
    yy, xx = np.mgrid[0:sh, 0:sw].astype(np.float32)
    # Diagonal sheen band centered along x - 0.35*y with smooth cosine feather to 0 at edges
    diag = (xx - (sw * 0.5) + (yy - sh * 0.5) * 0.28) / (sw * 0.34)
    edge_y = np.maximum(0.0, np.sin(np.pi * np.clip(yy / max(1.0, float(sh - 1)), 0.0, 1.0))) ** 0.35
    alpha_f = np.clip(np.cos(np.clip(diag, -1.0, 1.0) * (math.pi * 0.5)), 0.0, 1.0) ** 2.2 * edge_y
    shimmer_arr = np.zeros((sh, sw, 4), dtype=np.uint8)
    shimmer_arr[:, :, 0] = 250
    shimmer_arr[:, :, 1] = 212
    shimmer_arr[:, :, 2] = 96
    shimmer_arr[:, :, 3] = np.clip(alpha_f * 44.0, 0.0, 255.0).astype(np.uint8)
    Image.fromarray(shimmer_arr, mode="RGBA").save(shimmer_png)

    # Subtle animated warm-gold light sheen sweeping smoothly across the glassmorphic CTA card
    # Never fades in from black; _concat_clips_seamless xfade dissolves directly into the full CTA card
    shimmer_x = f"76+((W-152)*(t/{max(0.4, duration):.3f}))-130"
    ov_chain = (
        f"[1:v]format=rgba[ov];"
        f"[3:v]format=rgba[glint];"
        f"[bg][ov]overlay=x=0:y=0:shortest=1[base_cta];"
        f"[base_cta][glint]overlay=x='{shimmer_x}':y=715:shortest=1,format=yuv420p[v]"
    )

    if cta_backdrop is not None:
        src = cta_backdrop
        frames = max(2, int(round(duration * FPS)))
        _run([
            "ffmpeg", "-y",
            "-stream_loop", "-1", "-i", str(src),
            "-loop", "1", "-t", f"{duration:.3f}", "-i", str(overlay_png),
            *audio_inputs,
            "-loop", "1", "-t", f"{duration:.3f}", "-i", str(shimmer_png),
            "-t", f"{duration:.3f}",
            "-filter_complex",
            f"[0:v]scale=1140:2026:force_original_aspect_ratio=increase:flags=lanczos,crop=1140:2026,"
            f"zoompan=z='1.0+0.04*(on/{frames})':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d=1:s={W}x{H}:fps={FPS},"
            f"boxblur=10:2,eq=brightness=-0.02:contrast=1.10:saturation=1.08,vignette=PI/5[bg];"
            f"{ov_chain}{audio_filter}",
            "-map", "[v]", "-map", audio_map,
            "-c:v", "libx264", "-preset", "fast", "-crf", "18", "-r", str(FPS),
            "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2", "-shortest", str(out_mp4),
        ])
    else:
        _run([
            "ffmpeg", "-y", "-f", "lavfi", "-t", f"{duration:.3f}", "-i", f"color=c=#0f172a:s={W}x{H}:r={FPS}",
            "-loop", "1", "-t", f"{duration:.3f}", "-i", str(overlay_png),
            *audio_inputs,
            "-loop", "1", "-t", f"{duration:.3f}", "-i", str(shimmer_png),
            "-t", f"{duration:.3f}",
            "-filter_complex", f"[0:v]format=yuv420p[bg];{ov_chain}{audio_filter}",
            "-map", "[v]", "-map", audio_map, "-c:v", "libx264", "-preset", "fast", "-crf", "18",
            "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2", "-shortest", str(out_mp4),
        ])
    return out_mp4


def _synthesize_tts_with_timings(
    text: str,
    lang: str,
    out_mp3: Path,
    rate: str = "+8%",
) -> tuple[Path, list[dict[str, Any]]]:
    """Synthesize Edge-TTS MP3 and capture WordBoundary timestamps for voice-first sync."""
    import edge_tts

    voice = TTS_VOICE["es" if lang == "es" else "en"]
    word_timings: list[dict[str, Any]] = []

    async def _go():
        word_timings.clear()
        import inspect
        comm_kwargs: dict[str, Any] = {"voice": voice, "rate": rate}
        if "boundary" in inspect.signature(edge_tts.Communicate.__init__).parameters:
            comm_kwargs["boundary"] = "WordBoundary"
        spoken_tts = prepare_tts_text(text, lang)
        comm = edge_tts.Communicate(spoken_tts, **comm_kwargs)
        audio_chunks: list[bytes] = []
        async for chunk in comm.stream():
            ctype = chunk.get("type")
            if ctype == "audio":
                audio_chunks.append(chunk["data"])
            elif ctype == "WordBoundary":
                start_s = float(chunk.get("offset", 0)) / 10_000_000.0
                dur_s = float(chunk.get("duration", 0)) / 10_000_000.0
                word_timings.append({
                    "text": str(chunk.get("text", "")),
                    "start": start_s,
                    "end": start_s + max(0.05, dur_s),
                })
        out_mp3.parent.mkdir(parents=True, exist_ok=True)
        out_mp3.write_bytes(b"".join(audio_chunks))

    from tts_retry import with_tts_retry

    asyncio.run(with_tts_retry(_go))
    return out_mp3, word_timings


def _synthesize_tts(text: str, lang: str, out_mp3: Path, rate: str = "+8%") -> Path:
    mp3_path, _ = _synthesize_tts_with_timings(text, lang, out_mp3, rate=rate)
    return mp3_path


def _escape_ass_path(p: Path) -> str:
    return str(p).replace("\\", "\\\\").replace(":", "\\:").replace("'", "\\'")


def _concat_clips_seamless(
    clips: list[Path],
    out_mp4: Path,
    *,
    xfade_dur: float = 0.18,
) -> Path:
    """Join clips with exact video/audio stream alignment and smooth xfade dissolve (zero black-frame gaps)."""
    if not clips:
        raise ValueError("_concat_clips_seamless requires at least one clip")
    if len(clips) == 1:
        shutil.copy2(clips[0], out_mp4)
        return out_mp4

    durs: list[float] = []
    for p in clips:
        v_d = ffprobe_stream_duration(p, "v:0")
        a_d = ffprobe_stream_duration(p, "a:0")
        d = max(0.35, min(v_d, a_d) - 0.033)
        durs.append(d)

    xf = max(0.0, min(float(xfade_dur), min(durs) * 0.35))
    inputs: list[str] = []
    filters: list[str] = []
    for i, (p, d) in enumerate(zip(clips, durs)):
        inputs.extend(["-i", str(p)])
        filters.append(
            f"[{i}:v]trim=0:{d:.3f},setpts=PTS-STARTPTS,scale={W}:{H}:force_original_aspect_ratio=increase:flags=lanczos,"
            f"crop={W}:{H},setsar=1,fps={FPS},format=yuv420p[v{i}]"
        )
        filters.append(
            f"[{i}:a]atrim=0:{d:.3f},asetpts=PTS-STARTPTS,aformat=sample_fmts=fltp:sample_rates=48000:channel_layouts=stereo[a{i}]"
        )

    if xf >= 0.05:
        v_cur = "[v0]"
        a_cur = "[a0]"
        acc_dur = durs[0]
        for i in range(1, len(clips)):
            offset = max(0.05, acc_dur - xf)
            v_next = f"[vx{i}]" if i < len(clips) - 1 else "[vout]"
            a_next = f"[ax{i}]" if i < len(clips) - 1 else "[aout]"
            filters.append(f"{v_cur}[v{i}]xfade=transition=fade:duration={xf:.3f}:offset={offset:.3f}{v_next}")
            filters.append(f"{a_cur}[a{i}]acrossfade=d={xf:.3f}:c1=tri:c2=tri{a_next}")
            v_cur, a_cur = v_next, a_next
            acc_dur = offset + durs[i]
    else:
        refs = "".join(f"[v{i}][a{i}]" for i in range(len(clips)))
        filters.append(f"{refs}concat=n={len(clips)}:v=1:a=1[vout][aout]")

    _run([
        "ffmpeg", "-y", *inputs,
        "-filter_complex", ";".join(filters),
        "-map", "[vout]", "-map", "[aout]",
        "-c:v", "libx264", "-preset", "fast", "-crf", "18", "-r", str(FPS), "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2",
        str(out_mp4),
    ])
    return out_mp4


def _finalize_video_audio(raw_mp4: Path, out_mp4: Path) -> Path:
    """Normalize final Short to 1080x1920@30fps H.264 + AAC 48kHz stereo at -14 LUFS (-1.5 dBTP)."""
    out_mp4.parent.mkdir(parents=True, exist_ok=True)
    _run([
        "ffmpeg", "-y", "-i", str(raw_mp4),
        "-vf", f"scale={W}:{H}:force_original_aspect_ratio=increase:flags=lanczos,crop={W}:{H},fps={FPS},format=yuv420p",
        "-c:v", "libx264", "-preset", "medium", "-crf", "18", "-pix_fmt", "yuv420p", "-r", str(FPS),
        "-af", "loudnorm=I=-14:TP=-1.5:LRA=11,aresample=48000",
        "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2",
        "-movflags", "+faststart", str(out_mp4),
    ])
    return out_mp4


def _render_host_ab_segment(
    *,
    role: str,
    lang: str,
    spoken_text: str,
    blazer_id: str,
    overlay_png: Path,
    work: Path,
    out_mp4: Path,
    explicit_clip: str | Path | None = None,
    cached_clip: str | Path | None = None,
    show_captions: bool = False,
) -> tuple[Path, float, str]:
    """Render full-screen 1080x1920 Host Intro or Host CTA Outro for host_zuri_clip.

    Priority:
      1. Real AI lip-synced clip passed via explicit_clip, env var, or cached_clip (assets/avatars/).
      2. Live Higgsfield Muse Video 2.0 API when HIGGSFIELD_API_KEY is configured.
      3. Closed-mouth Ken Burns push-in on clean VG blazer portrait + Edge-TTS voiceover
         (ZERO out-of-sync moving lips, ZERO generic B-roll).
    Returns (out_mp4, duration_s, mode).
    """
    validate_copy(spoken_text, lang)
    env_key = "MERCADO930_CREATOR_INTRO_CLIP" if role == "intro" else "MERCADO930_CREATOR_OUTRO_CLIP"
    cand_clip: str | Path | None = explicit_clip or (os.environ.get(env_key) or "").strip() or cached_clip or None
    valid_clip = lh.validate_creator_hook_clip(cand_clip)
    blazer_portrait = lh.resolve_blazer_portrait_path(blazer_id)

    # Priority 1: pre-rendered real AI lip-synced clip carrying native speech audio
    if valid_clip is not None and lh.clip_has_audio(valid_clip):
        raw_dur = ffprobe_duration(valid_clip)
        seg_dur = lh.detect_speech_end_seconds(valid_clip, raw_dur, min_s=3.8, max_s=5.8)
        fade_st = max(0.0, seg_dur - 0.15)
        _run([
            "ffmpeg", "-y", "-i", str(valid_clip), "-i", str(overlay_png),
            "-t", f"{seg_dur:.3f}",
            "-filter_complex",
            (
                f"[0:v]trim=0:{seg_dur:.3f},setpts=PTS-STARTPTS,fps={FPS},"
                f"scale={W}:{H}:force_original_aspect_ratio=increase:flags=lanczos,"
                f"crop={W}:{H},curves=all='0/0 0.72/0.70 0.90/0.84 1/0.92',vignette=PI/6:eval=init,eq=contrast=1.03:saturation=1.04[bg];"
                f"[bg][1:v]overlay=0:0,format=yuv420p[v];"
                f"[0:a]atrim=0:{seg_dur:.3f},asetpts=PTS-STARTPTS,"
                f"highpass=f=80,loudnorm=I=-14:TP=-1.5:LRA=9,"
                f"afade=t=out:st={fade_st:.3f}:d=0.15,"
                f"aformat=sample_fmts=fltp:sample_rates=48000:channel_layouts=stereo[a]"
            ),
            "-map", "[v]", "-map", "[a]",
            "-c:v", "libx264", "-preset", "fast", "-crf", "18", "-r", str(FPS),
            "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2",
            "-shortest", str(out_mp4),
        ])
        return out_mp4, round(seg_dur, 3), "real_ai_lipsync_clip"

    # Synthesize Edge-TTS audio (needed for Priority 2 API lip-sync and Priority 3 fallback)
    tts_mp3 = work / f"host_{role}_tts.mp3"
    _, word_timings = _synthesize_tts_with_timings(spoken_text, lang, tts_mp3, rate="+4%")
    tts_dur = max(3.8, min(5.8, ffprobe_duration(tts_mp3) + 0.18))

    # Priority 2: Higgsfield Muse Video 2.0 lip-sync API when credentials are present
    api_clip: Path | None = None
    if blazer_portrait is not None and lh.has_lipsync_api_credentials():
        api_clip = lh.generate_lipsync_hook_via_api(
            blazer_portrait,
            tts_mp3,
            work / f"host_{role}_api_lipsync.mp4",
        )
    if api_clip is not None:
        raw_dur = ffprobe_duration(api_clip)
        seg_dur = min(5.8, max(3.8, raw_dur))
        fade_st = max(0.0, seg_dur - 0.15)
        use_native = lh.clip_has_audio(api_clip)
        cmd = ["ffmpeg", "-y", "-i", str(api_clip), "-i", str(overlay_png)]
        if not use_native:
            cmd.extend(["-i", str(tts_mp3)])
        a_src = "[0:a]" if use_native else "[2:a]"
        cmd.extend([
            "-t", f"{seg_dur:.3f}",
            "-filter_complex",
            (
                f"[0:v]trim=0:{seg_dur:.3f},setpts=PTS-STARTPTS,fps={FPS},"
                f"scale={W}:{H}:force_original_aspect_ratio=increase:flags=lanczos,"
                f"crop={W}:{H}[bg];"
                f"[bg][1:v]overlay=0:0,format=yuv420p[v];"
                f"{a_src}atrim=0:{seg_dur:.3f},asetpts=PTS-STARTPTS,"
                f"highpass=f=80,loudnorm=I=-14:TP=-1.5:LRA=9,"
                f"afade=t=out:st={fade_st:.3f}:d=0.15,"
                f"aformat=sample_fmts=fltp:sample_rates=48000:channel_layouts=stereo[a]"
            ),
            "-map", "[v]", "-map", "[a]",
            "-c:v", "libx264", "-preset", "fast", "-crf", "18", "-r", str(FPS),
            "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2",
            "-shortest", str(out_mp4),
        ])
        _run(cmd)
        return out_mp4, round(seg_dur, 3), "higgsfield_muse_lipsync_api"

    # Priority 3: Closed-mouth subtle Ken Burns push-in on clean VG blazer portrait + Edge-TTS
    if blazer_portrait is None:
        raise RuntimeError(f"Clean VG blazer portrait missing for {blazer_id!r}")
    kb_mp4 = work / f"host_{role}_kb.mp4"
    lh.render_closed_mouth_ken_burns_hook(blazer_portrait, tts_dur, kb_mp4, width=W, height=H, fps=FPS)
    ass_filter = ""
    if show_captions:
        chunks = dc.build_word_by_word_chunks(
            spoken_text, word_timings, tts_dur, lang=lang, max_words_per_cue=4,
        )
        if chunks:
            ass_path = build_viral_ass(
                [], work / f"host_{role}.ass",
                accent_bgr=CINEMA_GOLD_BGR, margin_v=340, font_size=62, word_chunks=chunks,
            )
            ass_filter = f",ass='{_escape_ass_path(ass_path)}'"
    fade_st = max(0.0, tts_dur - 0.15)
    _run([
        "ffmpeg", "-y", "-i", str(kb_mp4), "-i", str(overlay_png), "-i", str(tts_mp3),
        "-t", f"{tts_dur:.3f}",
        "-filter_complex",
        (
            f"[0:v][1:v]overlay=0:0{ass_filter},format=yuv420p[v];"
            f"[2:a]atrim=0:{tts_dur:.3f},asetpts=PTS-STARTPTS,"
            f"highpass=f=80,loudnorm=I=-14:TP=-1.5:LRA=9,"
            f"afade=t=out:st={fade_st:.3f}:d=0.15,"
            f"aformat=sample_fmts=fltp:sample_rates=48000:channel_layouts=stereo[a]"
        ),
        "-map", "[v]", "-map", "[a]",
        "-c:v", "libx264", "-preset", "fast", "-crf", "18", "-r", str(FPS),
        "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2",
        "-shortest", str(out_mp4),
    ])
    return out_mp4, round(tts_dur, 3), "closed_mouth_ken_burns_tts"


def _conversion_safety_fallback(fn):
    """Retry a failed content guard with a verified, bundled six-panel A+B clip."""
    import functools
    import inspect

    sig = inspect.signature(fn)

    @functools.wraps(fn)
    def wrapped(*args, **kwargs):
        import zuri_live_clipper as zlc

        try:
            return fn(*args, **kwargs)
        except zlc.ConversionSafetyError as first_error:
            bound = sig.bind(*args, **kwargs)
            bound.apply_defaults()
            call = dict(bound.arguments)
            failed = {str(getattr(first_error, "clip_id", "") or "")}
            print(f"[viral_clipping] content safety gate: {first_error}; retrying verified six-panel clip")
            last_error = first_error
            manifest = load_zuri_manifest(call.get("manifest_path"))
            safe = [
                c for c in manifest.get("live_stream_clips") or []
                if c.get("layout") == "six_panel_split"
                and c.get("fallback_video")
                and resolve_chart_source_path(str(c.get("fallback_video"))) is not None
                and c.get("transcript_verified")
                and not zlc.has_burned_english_text(c)
                and zlc.score_clip_content(c) >= 4
            ]
            history = zlc.load_clip_history(call.get("history_path"))
            lang = str(call.get("lang") or "es")

            def fallback_order(c):
                latest = -1
                vid = str(c.get("video_id") or manifest.get("source_audio_video_id") or "")
                for index, entry in enumerate(history):
                    if entry.get("lang") and str(entry.get("lang")) != lang:
                        continue
                    if entry.get("clip_id") == c.get("id") or zlc.is_moment_used(
                        vid, float(c.get("start_s", 0)), float(c.get("end_s", 0)), [entry], lang=lang
                    ):
                        latest = index
                return (latest, 0 if c.get("id") == "live_spx_paired_accuracy" else 1)

            safe.sort(key=fallback_order)
            if lang == "en":
                import conversion_upgrade as cu
                intro = cu.INTRO_CLIP_POOL_EN.get("discipline", ())
                intro_available = any(
                    v["file"] not in cu.EXCLUDED_AVATAR_CLIPS and (cu.AVATARS_DIR / v["file"]).is_file()
                    for variants in cu.INTRO_CLIP_POOL_EN.values() for v in variants
                )
                if intro and intro_available:
                    def en_compatible(c):
                        text = " ".join(
                            str(q[2]) for q in (c.get("cues_en") or [])
                            if float(q[1]) > float(c.get("lesson_start_s") or 0)
                            and (c.get("lesson_end_s") is None or float(q[0]) < float(c.get("lesson_speech_end_s", c["lesson_end_s"])) - 0.1)
                        )
                        return any(
                            cu.evaluate_intro_promise(v.get("promise") or {}, text)["supported"]
                            for variants in cu.INTRO_CLIP_POOL_EN.values() for v in variants
                            if v["file"] not in cu.EXCLUDED_AVATAR_CLIPS and (cu.AVATARS_DIR / v["file"]).is_file()
                        )
                    safe.sort(key=lambda c: 0 if en_compatible(c) else 1)
            for cand in safe:
                cid = str(cand.get("id"))
                if cid in failed:
                    continue
                failed.add(cid)
                retry = dict(call)
                retry["clip_id"] = cid
                retry["work"] = Path(call["work"]) / f"safety_{cid}"
                try:
                    result = fn(**retry)
                except zlc.ConversionSafetyError as exc:
                    last_error = exc
                    continue
                result["safety_fallback"] = {
                    "used": True,
                    "reason": str(first_error),
                    "failed_clip_id": str(getattr(first_error, "clip_id", "") or ""),
                    "selected_clip_id": cid,
                }
                return result
            raise zlc.ConversionSafetyError(
                f"Content safety gate blocked publication; no verified clip passed: {last_error}"
            ) from last_error

    return wrapped


@_conversion_safety_fallback
def render_viral_short(
    lang: str,
    work: Path,
    out_mp4: Path,
    *,
    format_override: str = "auto",
    clip_id: str | None = None,
    shirt_override: str | None = None,
    now: dt.datetime | None = None,
    manifest_path: Path | None = None,
    slot: str | None = None,
    format_weights: dict[str, Any] | None = None,
    clip_weights: dict[str, Any] | None = None,
    shirt_weights: dict[str, Any] | None = None,
    story_angle: str | None = None,
    performance_history: dict[str, Any] | None = None,
    creator_hook_clip: str | Path | None = None,
    creator_outro_clip: str | Path | None = None,
    creator_reaction_clip: str | Path | None = None,
    history_path: Path | None = None,
    record_history: bool = True,
    paired_audio_path: Path | None = None,
    proof_asset: str | Path | None = None,
    cta_override: str | None = None,
    conversion_weights_path: str | Path | None = None,
) -> dict[str, Any]:
    """Render one viral Short in Format A (reaction), Format B (pure_zuri), or Format C (candle_breakdown)."""
    lang = "es" if lang == "es" else "en"
    when = now or dt.datetime.now(dt.timezone(dt.timedelta(hours=-4)))
    work.mkdir(parents=True, exist_ok=True)

    adaptive_seed = f"{when.date().isoformat()}|{lang}|{slot or 'default'}"
    resolved_story_angle = (story_angle or "").strip()
    resolved_story_hook = ""
    try:
        import outlier_feedback as _of
        if not resolved_story_angle:
            resolved_story_angle = _of.choose_adaptive_variant(
                _of.STORY_ANGLES,
                performance_history,
                "story_angle",
                seed=adaptive_seed,
                lang=lang,
            )
        resolved_story_hook = _of.render_story_hook(resolved_story_angle, lang)
    except Exception:
        pass

    package = None
    if slot:
        package = select_slot_package(
            lang,
            when,
            slot,
            format_weights=format_weights,
            clip_weights=clip_weights,
            shirt_weights=shirt_weights,
            manifest=load_zuri_manifest(manifest_path),
        )
        shirt_override = shirt_override or package["shirt"]
    # Daily auto mode ALWAYS uses 100% real Coach Zuri live clipping (pure_zuri).
    # Other formats remain strictly opt-in via explicit format_override.
    if not format_override or format_override == "auto":
        fmt = DAILY_DEFAULT_FORMAT
    else:
        fmt = select_format_for_date(lang, when, format_override=format_override)
    manifest = prepare_viral_manifest(load_zuri_manifest(manifest_path), work)
    inventory = viral_asset_inventory(manifest)
    print(
        "[viral_clipping] assets "
        f"broll={inventory['opus_broll_count']} charts={inventory['chart_source_count']} "
        f"hooks={inventory['andres_hook_count']} zuri_source={inventory['zuri_source_found']}"
    )
    zuri_src = Path(manifest.get("source_audio_video") or "")
    if fmt == "reaction" and not _usable_media(zuri_src):
        print(
            "[viral_clipping] Coach Zuri source video missing for reaction; "
            "rendering candle_breakdown instead"
        )
        fmt = "candle_breakdown"

    whoosh_wav = generate_sfx_wav("whoosh", work / "whoosh.wav", 0.42)
    riser_wav = generate_sfx_wav("riser", work / "riser.wav", 0.65)
    bass_wav = generate_sfx_wav("bass_hit", work / "bass_hit.wav", 0.35)
    pop_wav = generate_sfx_wav("pop", work / "pop.wav", 0.20)
    sfx_map = {"whoosh": whoosh_wav, "pop": pop_wav, "riser": riser_wav, "bass_hit": bass_wav}

    closing_dur = 2.6
    used_broll_stems: set[str] = set()
    cta_backdrop_clip = _select_cta_backdrop_clip()
    if cta_backdrop_clip is not None:
        used_broll_stems.add(cta_backdrop_clip.stem)
    closing_mp4 = _render_closing_clip(
        lang, closing_dur, work, work / "closing.mp4",
        sfx_pop=pop_wav, cta_backdrop=cta_backdrop_clip, used_broll_stems=used_broll_stems,
    )

    if fmt == "reaction":
        # Format A: Andres natural casual lip-sync hook + Coach Zuri real voice & live charts + minimal closing
        hook = select_andres_hook(lang, when, shirt_override=shirt_override)
        valid_custom_hook = lh.validate_creator_hook_clip(creator_hook_clip)
        if valid_custom_hook is not None:
            hook_src = valid_custom_hook
            hook_dur = lh.detect_speech_end_seconds(hook_src, ffprobe_duration(hook_src))
        else:
            hook_src = resolve_andres_hook_path(hook["filename"])
            hook_dur = min(4.50, ffprobe_duration(hook_src))

        zuri_clip = select_zuri_clip_for_date(lang, when, manifest=manifest, clip_id=clip_id)
        z_start = float(zuri_clip["start_s"])
        z_dur = min(max(12.0, SHORT_TARGET_MAX_S - hook_dur - closing_dur), float(zuri_clip["end_s"]) - z_start)

        # 1) Hook clip with subtle dynamic zoom + captions
        hook_ass = build_viral_ass(hook["cues"], work / "hook.ass", margin_v=dc.safe_ass_margin_v(500))
        hook_frames = max(2, int(round(hook_dur * FPS)))
        hook_out = work / "part_hook.mp4"
        _run([
            "ffmpeg", "-y", "-i", str(hook_src), "-t", f"{hook_dur:.3f}",
            "-vf",
            f"scale=1134:2016:flags=lanczos,"
            f"zoompan=z='1.0+0.05*(on/{hook_frames})':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d=1:s={W}x{H}:fps={FPS},"
            f"ass='{_escape_ass_path(hook_ass)}',format=yuv420p",
            "-c:v", "libx264", "-preset", "fast", "-crf", "18", "-r", str(FPS),
            "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2", str(hook_out),
        ])

        # 2) Coach Zuri real voice + live zoomed trading charts + live pill + viral captions
        zuri_audio = work / "zuri_voice.wav"
        z_fade_st = max(0.0, z_dur - 0.15)
        _run([
            "ffmpeg", "-y", "-ss", f"{z_start:.3f}", "-i", str(zuri_src), "-t", f"{z_dur:.3f}",
            "-vn", "-af", f"highpass=f=80,loudnorm=I=-14:TP=-1.5:LRA=11,afade=t=out:st={z_fade_st:.3f}:d=0.15",
            "-ar", "48000", "-ac", "2", str(zuri_audio),
        ])
        broll_cues = zuri_clip.get("broll_cues") or []
        chart_bg = _render_chart_montage(
            z_dur, work, work / "zuri_chart_bg.mp4",
            manifest=manifest, primary_crop_key=zuri_clip.get("chart_crop", "nas_top"),
            cut_len=2.2, mix_broll=False, broll_cues=broll_cues, lang=lang,
            used_broll_stems=used_broll_stems,
        )
        cue_sfx_events = [
            (float(c[0]), sfx_map.get(str(c[3]) if len(c) > 3 else "whoosh", whoosh_wav), 0.26)
            for c in broll_cues if float(c[0]) > 0.25
        ]
        zuri_mixed_audio = _mix_audio_with_cue_sfx(
            zuri_audio, z_dur, work / "zuri_voice_sfx.wav",
            intro_sfx=(whoosh_wav, 0.34), cue_sfx=cue_sfx_events,
        )
        cues_raw = zuri_clip["cues_es"] if lang == "es" else zuri_clip["cues_en"]
        zuri_cues = [(float(s), min(z_dur, float(e)), str(t), int(hl)) for s, e, t, hl in cues_raw if float(s) < z_dur]
        zuri_ass = build_viral_ass(zuri_cues, work / "zuri.ass", margin_v=390)
        pill_png = render_live_pill_png(LIVE_PILL[lang], work / "live_pill.png")

        zuri_out = work / "part_zuri.mp4"
        _run([
            "ffmpeg", "-y",
            "-i", str(chart_bg), "-i", str(pill_png),
            "-i", str(zuri_mixed_audio),
            "-t", f"{z_dur:.3f}",
            "-filter_complex",
            f"[0:v][1:v]overlay=0:0,ass='{_escape_ass_path(zuri_ass)}',format=yuv420p[v]",
            "-map", "[v]", "-map", "2:a",
            "-c:v", "libx264", "-preset", "fast", "-crf", "18", "-r", str(FPS),
            "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2", "-shortest", str(zuri_out),
        ])

        raw_out = work / "raw_final.mp4"
        _concat_clips_seamless([hook_out, zuri_out, closing_mp4], raw_out, xfade_dur=0.18)
        _finalize_video_audio(raw_out, out_mp4)

        headline = zuri_clip["headline_es"] if lang == "es" else zuri_clip["headline_en"]
        validate_copy(headline, lang)
        return {
            "engine_version": "viral_v1",
            "format_used": fmt,
            "lang": lang,
            "date": when.strftime("%Y-%m-%d"),
            "zuri_clip_id": zuri_clip["id"],
            "andres_hook_id": hook["id"],
            "andres_shirt": hook["shirt"],
            "andres_blazer": blazer_for_shirt(hook["shirt"]),
            "slot": (package or {}).get("slot") or "",
            "utm_clip_id": zuri_clip["id"],
            "utm_shirt_key": hook["shirt"],
            "broll_cues_used": [c[2] for c in broll_cues],
            "headline": headline,
            "topic": zuri_clip["topic"],
            "duration_s": round(ffprobe_duration(out_mp4), 2),
            "closing_cta_headline": CLOSING_CTA_HEADLINE[lang],
            "closing_cta_pill": CLOSING_CTA_PILL[lang],
            "closing_disclaimer": CLOSING_DISCLAIMER[lang],
            "story_angle": resolved_story_angle,
            "story_hook": resolved_story_hook,
        }

    if fmt in ("host_zuri_clip", "pure_zuri"):
        # Combined A+B (host_zuri_clip, default) or Format B (pure_zuri):
        # 100% Real Coach Zuri Live Clipping (ZERO generic B-roll) + sentence-boundary snapping.
        import zuri_live_clipper as zlc

        is_host_ab = fmt == "host_zuri_clip"
        hist = zlc.load_clip_history(history_path)
        zuri_clip = zlc.select_unclipped_live_moment(
            manifest, lang, when, history=hist, clip_id=clip_id, slot=slot
        )
        source_vid = str(zuri_clip.get("video_id") or manifest.get("source_audio_video_id") or ZURI_SOURCE_VIDEO_ID)
        z_start = float(zuri_clip["start_s"])
        z_end = float(zuri_clip["end_s"])
        layout = str(zuri_clip.get("layout") or "single_frame")

        # Resolve REAL Coach Zuri video + audio FIRST (before conversion_upgrade / intro / captions)
        # so that if a clip's YouTube download fails and it has no exact-window fallback_video,
        # we switch to a verified local-backed clip and derive the rule card, intro, and captions
        # strictly from THAT clip's actual audio window (ZERO mismatched captions or rules).
        clip_video_src: Path | None = None
        clip_audio_src: Path | None = None
        clip_v_start = z_start
        clip_a_start = z_start
        provisional_dur = min(44.5, max(28.0, z_end - z_start))

        def _try_resolve_clip_media(cand_clip: dict[str, Any]) -> tuple[Path | None, Path | None, float, float, str]:
            c_vid = str(cand_clip.get("video_id") or manifest.get("source_audio_video_id") or ZURI_SOURCE_VIDEO_ID)
            c_start = float(cand_clip["start_s"])
            c_end = float(cand_clip["end_s"])
            c_layout = str(cand_clip.get("layout") or "single_frame")
            c_dur = min(44.5, max(28.0, c_end - c_start))
            if c_layout == "six_panel_split":
                seg = None
                if cand_clip.get("prefer_fallback_video") and cand_clip.get("fallback_video"):
                    edited = resolve_chart_source_path(str(cand_clip["fallback_video"]))
                    edited_info = zlc.probe_streams(edited) if edited is not None else {"has_video": False, "has_audio": False}
                    if edited is not None and edited_info["has_video"] and edited_info["has_audio"]:
                        return edited, edited, 0.0, 0.0, c_layout
                    # Never replace an edited clip with unedited YouTube footage.
                    return None, None, c_start, c_start, c_layout
                seg = zlc.download_youtube_segment(
                    c_vid, c_start, c_start + c_dur + 1.5, work / f"{c_vid}_{int(c_start)}.mp4"
                )
                if seg is not None:
                    return seg, seg, 0.0, 0.0, c_layout
                fb_raw = str(cand_clip.get("fallback_video") or "")
                fb_vid = resolve_chart_source_path(fb_raw) if fb_raw else None
                fb_info = zlc.probe_streams(fb_vid) if fb_vid is not None else {"has_video": False, "has_audio": False}
                if fb_vid is not None and fb_info["has_video"] and fb_info["has_audio"]:
                    return fb_vid, fb_vid, 0.0, 0.0, c_layout
                if fb_vid is not None and paired_audio_path is not None and _usable_media(paired_audio_path):
                    return fb_vid, Path(paired_audio_path), 0.0, 0.0, c_layout
                return None, None, c_start, c_start, c_layout
            else:
                if _usable_media(zuri_src) and c_vid == str(manifest.get("source_audio_video_id") or ZURI_SOURCE_VIDEO_ID):
                    return zuri_src, zuri_src, c_start, c_start, c_layout
                seg = zlc.download_youtube_segment(
                    c_vid, c_start, c_start + c_dur + 1.5, work / f"{c_vid}_{int(c_start)}.mp4"
                )
                if seg is not None:
                    return seg, seg, 0.0, 0.0, c_layout
                if _usable_media(zuri_src):
                    return zuri_src, zuri_src, c_start, c_start, c_layout
                return None, None, c_start, c_start, c_layout

        clip_video_src, clip_audio_src, clip_v_start, clip_a_start, layout = _try_resolve_clip_media(zuri_clip)

        # If download failed and selected clip had no exact-window local fallback, pick a verified
        # local-backed clip from live_stream_clips (exact audio+video window match guaranteed).
        if clip_video_src is None or clip_audio_src is None:
            local_pool: list[dict[str, Any]] = []
            for cand in (manifest.get("live_stream_clips") or []):
                if cand.get("id") == zuri_clip.get("id"):
                    continue
                c_layout = str(cand.get("layout") or "single_frame")
                if c_layout == "six_panel_split":
                    fb_raw = str(cand.get("fallback_video") or "")
                    fb_vid = resolve_chart_source_path(fb_raw) if fb_raw else None
                    fb_info = zlc.probe_streams(fb_vid) if fb_vid is not None else {"has_video": False, "has_audio": False}
                    if fb_vid is not None and fb_info["has_video"] and fb_info["has_audio"]:
                        local_pool.append(cand)
                elif _usable_media(zuri_src) and str(cand.get("video_id") or "") == str(manifest.get("source_audio_video_id") or ZURI_SOURCE_VIDEO_ID):
                    local_pool.append(cand)
            if local_pool:
                zuri_clip = zlc.select_unclipped_live_moment(
                    {"live_stream_clips": local_pool, "source_audio_video_id": manifest.get("source_audio_video_id")},
                    lang, when, history=hist, slot=slot,
                )
                source_vid = str(zuri_clip.get("video_id") or manifest.get("source_audio_video_id") or ZURI_SOURCE_VIDEO_ID)
                z_start = float(zuri_clip["start_s"])
                z_end = float(zuri_clip["end_s"])
                clip_video_src, clip_audio_src, clip_v_start, clip_a_start, layout = _try_resolve_clip_media(zuri_clip)

        if clip_video_src is None or clip_audio_src is None:
            raise RuntimeError(
                f"Real Coach Zuri video source unavailable for {source_vid} ({z_start}-{z_end}s); "
                "refusing to substitute generic B-roll or mismatched clip audio"
            )

        import conversion_upgrade as cu

        if lang == "es" and zlc.has_burned_english_text(zuri_clip):
            err = zlc.ConversionSafetyError(
                f"Spanish Short rejected: {zuri_clip.get('id')} contains burned-in English text"
            )
            err.clip_id = str(zuri_clip.get("id") or "")
            raise err

        # Transcribe once before choosing the intro, rule and captions. All three
        # are derived only from the portion of Coach Zuri's speech that will remain.
        try:
            pre_proof = cu.resolve_proof_asset(proof_asset)
            pre_proof_dur = 2.8 if pre_proof is not None else 0.0
            speech = zlc.transcribe_clip_window(
                clip_audio_src, clip_a_start, min(45.5, max(44.5, z_end - z_start + 1.5))
            )
            spoken_words = list(speech.get("words") or [])
            import lesson_window as lw

            lesson_cut = {"cut": 0.0, "lesson": 0.0}
            if spoken_words:
                # Uncurated clips only lose leading greetings/fillers when doing so
                # still leaves a full-length Short.
                lesson_cut = lw.resolve_lesson_cut(
                    zuri_clip, spoken_words,
                    auto_detect=zuri_clip.get("lesson_start_s") is None
                )
                cut = float(lesson_cut["cut"])
                avail = float(speech.get("available") or (z_end - z_start))
                if cut > 0 and zuri_clip.get("lesson_start_s") is None and min(avail, z_end - z_start) - cut < 34.0:
                    lesson_cut = {"cut": 0.0, "lesson": 0.0}
                    cut = 0.0
                if cut > 0:
                    def seek_base(path: Path, start: float) -> float:
                        info = zlc.probe_streams(path)
                        return float(start) if start > 0 and float(info.get("duration") or 0) > start + 3.0 else 0.0

                    vb = seek_base(clip_video_src, clip_v_start)
                    ab = seek_base(clip_audio_src, clip_a_start)
                    clip_video_src, clip_audio_src = lw.trim_media(
                        clip_video_src, clip_audio_src, vb, ab, cut, work, zlc.probe_streams
                    )
                    clip_v_start = 0.0
                    clip_a_start = 0.0
                    zuri_clip = lw.shift_clip(zuri_clip, cut)
                    z_start = float(zuri_clip["start_s"])
                    speech = lw.shift_speech(speech, cut)
                    spoken_words = list(speech.get("words") or [])
            cues_en_full = list(zuri_clip.get("cues_en") or [])
            boundary_min = 32.0 if is_host_ab else 30.0
            boundary_max = (
                min(43.5 - pre_proof_dur, 43.5)
                if is_host_ab else float(SHORT_TARGET_MAX_S - closing_dur)
            )
            if float(speech.get("available") or 0) > 0:
                boundary_max = min(boundary_max, float(speech["available"]))
            end_boundary: dict[str, Any] = {}
            early_z_dur: float | None = None
            source_for_lesson = dict(zuri_clip)
            if spoken_words:
                verified_end = None
                if is_host_ab:
                    verified_end = lw.verified_end_boundary(
                        zuri_clip, spoken_words, min_dur_s=boundary_min, max_dur_s=boundary_max,
                    )
                if verified_end is not None:
                    early_z_dur = float(verified_end["cut"])
                    end_boundary = verified_end
                else:
                    early_z_dur = zlc.snap_clip_end_to_clean_boundary(
                        clip_audio_src,
                        clip_a_start,
                        min(boundary_max, max(boundary_min, z_end - z_start)),
                        cues=cues_en_full,
                        min_dur_s=boundary_min,
                        max_dur_s=boundary_max,
                        word_timings=spoken_words,
                        source_cues_en=cues_en_full,
                    )
                    end_boundary = zlc.assert_clean_sentence_end(
                        early_z_dur, spoken_words, cues_en=cues_en_full,
                        min_dur_s=boundary_min, max_dur_s=boundary_max,
                    )
                source_for_lesson["spoken_words"] = [
                    w for w in spoken_words if float(w["end"]) <= early_z_dur + 0.001
                ]
                for key in ("cues_en", "cues_es"):
                    source_for_lesson[key] = [
                        c for c in (zuri_clip.get(key) or [])
                        if float(c[0]) < float(end_boundary["word_end"]) - 0.1
                    ]
                if end_boundary.get("evidence") == "verified_lesson_end":
                    source_for_lesson["use_verified_lesson_cues"] = True
                    for key in ("cues_en", "cues_es"):
                        kept = []
                        for c in source_for_lesson[key]:
                            item = list(c)
                            item[1] = min(float(item[1]), float(early_z_dur))
                            kept.append(item)
                        source_for_lesson[key] = kept
            elif speech.get("reason") == "faster_whisper_unavailable":
                raise zlc.ConversionSafetyError("Cannot verify sentence ending: faster-whisper is unavailable")
            elif speech.get("reason") == "no_spoken_words":
                raise zlc.ConversionSafetyError("Cannot verify sentence ending: no spoken words recognized")

            conv_pkg = cu.build_conversion_package(
                lang=lang,
                zuri_clip=source_for_lesson,
                when=when,
                slot=str((package or {}).get("slot") or slot or ""),
                weights_path=conversion_weights_path,
                cta_override=cta_override,
                proof_asset=proof_asset,
            )
            cu.assert_lesson_grounded(conv_pkg["lesson"], source_for_lesson, lang, dur_s=early_z_dur)
        except Exception as exc:
            if not isinstance(exc, zlc.ConversionSafetyError):
                err = zlc.ConversionSafetyError(f"Conversion content guard failed: {exc}")
                err.clip_id = str(zuri_clip.get("id") or "")
                raise err from exc
            exc.clip_id = str(zuri_clip.get("id") or "")
            raise

        hook = select_andres_hook(lang, when, shirt_override=shirt_override, slot=slot)
        blazer_id = blazer_for_shirt(hook["shirt"])
        headline = zuri_clip["headline_es"] if lang == "es" else zuri_clip["headline_en"]
        validate_copy(headline, lang)

        # Render Host Intro (A) & Host CTA Outro (A) derived strictly from the RESOLVED zuri_clip
        intro_out: Path | None = None
        outro_out: Path | None = None
        intro_dur = 0.0
        outro_dur = 0.0
        intro_mode = "none"
        outro_mode = "none"
        pip_mode = "none"
        cached_intro_clip: Path | None = None
        cached_outro_clip: Path | None = None

        series_info = conv_pkg["series"]
        lesson_info = conv_pkg["lesson"]
        cta_info = conv_pkg["cta"]
        pain_hook_info = conv_pkg["pain_hook"]
        proof_info = conv_pkg["proof"]
        proof_dur = 2.8 if proof_info is not None else 0.0

        if is_host_ab:
            intro_badge_png = zlc.render_host_intro_badge_png(
                lang=lang,
                out_png=work / "host_intro_badge.png",
                series_badge=series_info["badge"],
                pain_hook=pain_hook_info["text"],
            )
            outro_overlay_png = zlc.render_host_cta_overlay_png(
                lang=lang,
                out_png=work / "host_cta_overlay.png",
                cta_headline=cta_info["headline"],
                cta_pill=cta_info["pill"],
                disclaimer=cta_info["disclaimer"],
                apply_tomorrow=lesson_info["apply_tomorrow"],
                cta_reason=cta_info["reason"],
            )
            cached_intro_clip = conv_pkg["intro_variant"].get("path") or cu.resolve_cached_intro_hook_clip(lesson_info["intro_category"], lang)
            cached_outro_clip = conv_pkg["outro_variant"].get("path") or cu.resolve_cached_cta_outro_clip(cta_info["id"], lang)
            if conv_pkg.get("blazer_id"):
                blazer_id = str(conv_pkg["blazer_id"])
            intro_spoken = str(pain_hook_info.get("spoken") or HOST_ZURI_INTRO_COPY[lang])
            outro_spoken = str(cta_info.get("spoken_cta") or HOST_ZURI_OUTRO_COPY[lang])
            intro_out, intro_dur, intro_mode = _render_host_ab_segment(
                role="intro",
                lang=lang,
                spoken_text=intro_spoken,
                blazer_id=blazer_id,
                overlay_png=intro_badge_png,
                work=work,
                out_mp4=work / "part_host_intro.mp4",
                explicit_clip=creator_hook_clip,
                cached_clip=cached_intro_clip,
                show_captions=True,
            )
            outro_out, outro_dur, outro_mode = _render_host_ab_segment(
                role="outro",
                lang=lang,
                spoken_text=outro_spoken,
                blazer_id=blazer_id,
                overlay_png=outro_overlay_png,
                work=work,
                out_mp4=work / "part_host_outro.mp4",
                explicit_clip=creator_outro_clip,
                cached_clip=cached_outro_clip,
                show_captions=False,
            )
            zuri_budget_max = min(43.5 - proof_dur, max(28.0, 55.0 - intro_dur - outro_dur - proof_dur + 0.36))
            z_dur = min(zuri_budget_max, max(28.0, z_end - z_start))
        else:
            z_dur = min(max(12.0, SHORT_TARGET_MAX_S - closing_dur), max(12.0, z_end - z_start))

        # Snap Coach Zuri clip end strictly to a clean sentence boundary / speech pause
        # so Coach Zuri NEVER cuts off mid-word (e.g. "First...").
        cues_raw = zuri_clip["cues_es"] if lang == "es" else zuri_clip["cues_en"]
        if early_z_dur is not None:
            z_dur = early_z_dur
            try:
                if end_boundary.get("evidence") != "verified_lesson_end":
                    end_boundary = zlc.assert_clean_sentence_end(
                        z_dur, spoken_words, cues_en=cues_en_full,
                        min_dur_s=boundary_min, max_dur_s=boundary_max,
                    )
                if is_host_ab and intro_dur + z_dur + outro_dur + proof_dur - 0.36 > 55.5:
                    raise zlc.ConversionSafetyError("Final Short would exceed the 55-second target")
            except zlc.ConversionSafetyError as exc:
                exc.clip_id = str(zuri_clip.get("id") or "")
                raise
            visible_end = float(end_boundary["word_end"])
            cues_raw = [c for c in cues_raw if float(c[0]) < visible_end - 0.1]
        else:
            # Only synthetic/silent test media reach this legacy path.
            z_dur = zlc.snap_clip_end_to_clean_boundary(
                clip_audio_src,
                clip_a_start,
                z_dur,
                cues=cues_raw,
                min_dur_s=28.0 if is_host_ab else 30.0,
                max_dur_s=(min(44.5, 55.5 - intro_dur - outro_dur) if is_host_ab else SHORT_TARGET_MAX_S - closing_dur),
            )

        # CRITICAL GUARD: verify captions genuinely match the resolved audio window
        try:
            if spoken_words:
                caption_verification = zlc.verify_captions_match_clip_window(
                    audio_src=clip_audio_src,
                    audio_start_s=clip_a_start,
                    dur_s=z_dur,
                    cues_en=[c for c in (zuri_clip.get("cues_en") or []) if float(c[0]) < z_dur - 0.15],
                    cues_es=cues_raw if lang == "es" else None,
                    precomputed_words=source_for_lesson["spoken_words"],
                )
            else:
                caption_verification = zlc.verify_captions_match_clip_window(
                    audio_src=clip_audio_src,
                    audio_start_s=clip_a_start,
                    dur_s=z_dur,
                    cues_en=zuri_clip.get("cues_en") or [],
                    cues_es=zuri_clip.get("cues_es") if lang == "es" else None,
                )
        except RuntimeError as exc:
            err = zlc.ConversionSafetyError(str(exc))
            err.clip_id = str(zuri_clip.get("id") or "")
            raise err from exc

        zuri_cues = [
            (float(s), min(z_dur, float(e)), str(t), int(hl))
            for s, e, t, hl in cues_raw
            if float(s) < z_dur - 0.15
        ]
        if lang == "en":
            try:
                visible = [headline, str(series_info.get("badge") or ""), str(lesson_info.get("rule_card") or ""),
                           str(lesson_info.get("apply_tomorrow") or ""), str(conv_pkg.get("context_tag") or ""),
                           str(pain_hook_info.get("text") or "")]
                visible += [str(c[2]) for c in zuri_cues]
                for text in visible:
                    cu.check_language_separation(text, "en")
                cu.assert_cta_matches(cta_info, str(cta_info.get("spoken_cta") or ""), "en")
            except (ValueError, RuntimeError) as exc:
                err = zlc.ConversionSafetyError(str(exc))
                err.clip_id = str(zuri_clip.get("id") or "")
                raise err from exc
        # Keep translated captions readable and inside their area below the charts.
        zuri_cues = lw.split_caption_cues(zuri_cues, max_words=8)

        if is_host_ab:
            zuri_ass = build_viral_ass(
                zuri_cues,
                work / "zuri_ab.ass",
                accent_bgr="&H0047E0FF&",
                margin_v=zlc.REACT_CAPTION_MARGIN_V,
                margin_l=zlc.REACT_CAPTION_MARGIN_L,
                margin_r=zlc.REACT_CAPTION_MARGIN_R,
                font_size=zlc.REACT_CAPTION_FONT_SIZE,
            )
        else:
            zuri_ass = build_viral_ass(zuri_cues, work / "zuri_pure.ass", accent_bgr="&H0047E0FF&", margin_v=300)

        top_panel = str(zuri_clip.get("top_panel") or "spx_1m")
        bottom_panel = str(zuri_clip.get("bottom_panel") or "spx_3m")
        top_label = zlc.PANEL_LABELS.get(top_panel, {}).get(lang, "")
        bottom_label = zlc.PANEL_LABELS.get(bottom_panel, {}).get(lang, "")
        frame_png = zlc.render_live_clip_frame_overlay(
            headline=headline,
            lang=lang,
            out_png=work / ("zuri_live_frame_ab.png" if is_host_ab else "zuri_live_frame.png"),
            layout=layout,
            top_label=top_label,
            bottom_label=bottom_label,
            reaction_pip=is_host_ab,
            series_badge=series_info["badge"],
            rule_card=lesson_info["rule_card"],
            context_tag=str(conv_pkg.get("context_tag") or ""),
            style_preset=str((conv_pkg.get("style_preset") or {}).get("id") or "emerald_mid"),
        )

        reaction_pip_mp4: Path | None = None
        if is_host_ab:
            # Both languages share the same animated Muse reaction loop.
            resolved_react = zlc.resolve_reaction_pip_clip(blazer_id, creator_reaction_clip)
            if resolved_react is None:
                err = zlc.ConversionSafetyError(
                    f"Animated reaction PiP is unavailable for {lang}; refusing to render a static image"
                )
                err.clip_id = str(zuri_clip.get("id") or "")
                raise err
            blazer_portrait = lh.resolve_blazer_portrait_path(blazer_id)
            reaction_pip_mp4, pip_mode = zlc.prepare_reaction_pip_video(
                reaction_clip=resolved_react,
                portrait_jpg=blazer_portrait,
                dur_s=z_dur,
                out_mp4=work / "reaction_pip.mp4",
            )
            if pip_mode != "muse_animated_reaction_pip":
                err = zlc.ConversionSafetyError(f"Reaction PiP is not the animated loop ({lang}: {pip_mode})")
                err.clip_id = str(zuri_clip.get("id") or "")
                raise err

        zuri_out = work / ("part_zuri_ab.mp4" if is_host_ab else "part_pure_zuri.mp4")
        if layout == "six_panel_split":
            zlc.render_zuri_six_panel_split(
                video_src=clip_video_src,
                audio_src=clip_audio_src,
                start_s=clip_v_start,
                audio_start_s=clip_a_start,
                dur_s=z_dur,
                top_panel=top_panel,
                bottom_panel=bottom_panel,
                frame_png=frame_png,
                ass_path=zuri_ass,
                out_mp4=zuri_out,
                bass_wav=bass_wav,
                reaction_pip_video=reaction_pip_mp4,
                fade_out_s=zlc.DEFAULT_AUDIO_FADE_OUT_S,
            )
        else:
            zlc.render_zuri_single_frame(
                video_src=clip_video_src,
                start_s=clip_v_start,
                dur_s=z_dur,
                frame_png=frame_png,
                ass_path=zuri_ass,
                out_mp4=zuri_out,
                bass_wav=bass_wav,
                reaction_pip_video=reaction_pip_mp4,
                fade_out_s=zlc.DEFAULT_AUDIO_FADE_OUT_S,
            )

        proof_out: Path | None = None
        if proof_info is not None:
            proof_out = zlc.render_proof_slot_clip(
                proof_asset=proof_info,
                lang=lang,
                dur_s=proof_dur,
                work=work,
                out_mp4=work / "part_proof.mp4",
            )

        raw_out = work / "raw_final.mp4"
        if is_host_ab and intro_out is not None and outro_out is not None:
            parts = [intro_out, zuri_out]
            if proof_out is not None:
                parts.append(proof_out)
            parts.append(outro_out)
            _concat_clips_seamless(parts, raw_out, xfade_dur=0.18)
        else:
            parts = [zuri_out]
            if proof_out is not None:
                parts.append(proof_out)
            parts.append(closing_mp4)
            _concat_clips_seamless(parts, raw_out, xfade_dur=0.18)
        _finalize_video_audio(raw_out, out_mp4)

        pip_motion_diffs: list[float] = []
        if is_host_ab:
            try:
                pip_motion_diffs = zlc.assert_pip_region_animated(
                    out_mp4,
                    start_s=max(0.5, intro_dur + 0.5),
                    dur_s=max(4.0, z_dur - 1.0),
                )
                if spoken_words:
                    final_duration = ffprobe_duration(out_mp4)
                    if not 40.0 <= final_duration <= 55.0:
                        raise RuntimeError(
                            f"Final Short duration {final_duration:.2f}s is outside the 40–55 second target"
                        )
            except RuntimeError as exc:
                err = zlc.ConversionSafetyError(str(exc))
                err.clip_id = str(zuri_clip.get("id") or "")
                raise err from exc

        if record_history:
            zlc.record_used_moment(
                video_id=source_vid,
                start_s=z_start,
                end_s=z_start + z_dur,
                clip_id=str(zuri_clip["id"]),
                lang=lang,
                path=history_path,
            )
            cu.record_freshness_usage({
                "date": when.strftime("%Y-%m-%d"),
                "lang": lang,
                "intro_clip": str(cached_intro_clip.name) if is_host_ab and cached_intro_clip else "",
                "outro_clip": str(cached_outro_clip.name) if is_host_ab and cached_outro_clip else "",
            "style_preset": str((conv_pkg.get("style_preset") or {}).get("id") or "emerald_mid"),
                "hook_text": str(pain_hook_info.get("text") or ""),
                "blazer_id": str(blazer_id),
                "series_id": str(series_info.get("id") or ""),
                "style_preset": str((conv_pkg.get("style_preset") or {}).get("id") or "emerald_mid"),
            })

        return {
            "engine_version": "viral_v3_host_zuri_ab" if is_host_ab else "viral_v2_zuri_clip",
            "format_used": fmt,
            "layout_used": layout,
            "broll_used": False,
            "lipsync_intro_mode": intro_mode,
            "lipsync_outro_mode": outro_mode,
            "reaction_pip_mode": pip_mode,
            "lesson_cut_s": float(lesson_cut["cut"]),
            "cta_url": str(cta_info.get("url") or ""),
            "cta_spoken": str(cta_info.get("spoken_cta") or ""),
            "source_video_id": source_vid,
            "source_start_s": round(z_start, 2),
            "source_end_s": round(z_start + z_dur, 2),
            "lang": lang,
            "date": when.strftime("%Y-%m-%d"),
            "zuri_clip_id": zuri_clip["id"],
            "andres_hook_id": hook["id"],
            "andres_shirt": hook["shirt"],
            "andres_blazer": blazer_id,
            "slot": (package or {}).get("slot") or "",
            "utm_clip_id": zuri_clip["id"],
            "utm_shirt_key": (package or {}).get("shirt") or shirt_override or "",
            "headline": headline,
            "topic": zuri_clip["topic"],
            "duration_s": round(ffprobe_duration(out_mp4), 2),
            "closing_cta_headline": cta_info["headline"],
            "closing_cta_pill": cta_info["pill"],
            "closing_disclaimer": cta_info["disclaimer"],
            "story_angle": resolved_story_angle,
            "story_hook": resolved_story_hook,
            "series_id": series_info["id"],
            "series_name": series_info["name"],
            "series_badge": series_info["badge"],
            "rule_id": lesson_info["rule_id"],
            "intro_category": lesson_info["intro_category"],
            "intro_clip": str(cached_intro_clip.name) if is_host_ab and cached_intro_clip else "",
            "intro_promise_id": str((conv_pkg.get("intro_variant") or {}).get("promise_id") or ""),
            "intro_semantic_score": int((conv_pkg.get("intro_variant") or {}).get("semantic_score") or 0),
            "intro_matched_evidence": list((conv_pkg.get("intro_variant") or {}).get("matched_evidence") or []),
            "context_tag": str(conv_pkg.get("context_tag") or ""),
            "context_state": str(conv_pkg.get("context_state") or ""),
            "outro_clip": str(cached_outro_clip.name) if is_host_ab and cached_outro_clip else "",
            "pip_motion_diffs": pip_motion_diffs,
            "caption_verification": caption_verification,
            "end_boundary": end_boundary,
            "content_score": zlc.score_clip_content(zuri_clip),
            "has_burned_english_text": zlc.has_burned_english_text(zuri_clip),
            "rule_source_quote": lesson_info.get("source_quote", ""),
            "rule_source_start_s": lesson_info.get("source_start_s", ""),
            "rule_source_end_s": lesson_info.get("source_end_s", ""),
            "rule_card": lesson_info["rule_card"],
            "apply_tomorrow": lesson_info["apply_tomorrow"],
            "cta_id": cta_info["id"],
            "cta_keyword": cta_info["keyword"],
            "cta_deeplink": cta_info["deeplink"],
            "cta_caption": cta_info["caption_cta"],
            "cta_reason": cta_info["reason"],
            "affiliate_disclosure": cta_info["affiliate_disclosure"],
            "pain_hook_id": pain_hook_info["id"],
            "pain_hook": pain_hook_info["text"],
            "proof_used": proof_out is not None,
            "proof_asset": str(proof_info["path"]) if proof_info is not None else "",
        }

    # Format C: candle_breakdown (Fast MrBeast-paced 9:30 breakdown, 6 rotating scripts)
    script = select_breakdown_script_for_date(lang, when)
    headline = script["headline"]
    validate_copy(headline, lang)
    validate_copy(script["spoken"], lang)

    hook = select_andres_hook(lang, when, shirt_override=shirt_override, slot=slot)
    blazer_id = blazer_for_shirt(hook["shirt"])
    blazer_portrait = lh.resolve_blazer_portrait_path(blazer_id)
    valid_custom_hook = lh.validate_creator_hook_clip(creator_hook_clip)
    head_png = render_top_headline_png(headline, work / "breakdown_head.png", accent_rgb=(52, 211, 153))

    first_sentence, rest_spoken = lh.split_first_sentence(script["spoken"])
    hook_mode = "live_chart_cold_open"
    hook_dur = 4.5

    if valid_custom_hook is not None and lh.clip_has_audio(valid_custom_hook) and rest_spoken:
        # Path A: Pre-generated real lip-synced hook clip with its own synchronized voice audio
        hook_mode = "lipsync_native_audio"
        hook_dur = lh.detect_speech_end_seconds(valid_custom_hook, ffprobe_duration(valid_custom_hook))
        hook_speech_dur = max(2.5, hook_dur - 0.15)
        hook_cues = dc.build_verbatim_cues_from_word_timings(
            first_sentence, [], hook_speech_dur, lang=lang
        )
        hook_ass = build_viral_ass(hook_cues, work / "breakdown_hook.ass", accent_bgr="&H0047E0FF&", margin_v=390)
        hook_part = work / "part_breakdown_hook.mp4"
        _run([
            "ffmpeg", "-y",
            "-i", str(valid_custom_hook), "-i", str(head_png),
            "-t", f"{hook_dur:.3f}",
            "-filter_complex",
            f"[0:v]scale={W}:{H}:force_original_aspect_ratio=increase:flags=lanczos,crop={W}:{H},fps={FPS}[bg];"
            f"[bg][1:v]overlay=0:0:enable='between(t,0,2.5)',ass='{_escape_ass_path(hook_ass)}',format=yuv420p[v];"
            f"[0:a]atrim=0:{hook_dur:.3f},asetpts=PTS-STARTPTS,"
            f"highpass=f=80,loudnorm=I=-14:TP=-1.5:LRA=11,"
            f"afade=t=out:st={max(0.0, hook_dur - 0.10):.3f}:d=0.10,"
            f"aformat=sample_fmts=fltp:sample_rates=48000:channel_layouts=stereo[a]",
            "-map", "[v]", "-map", "[a]",
            "-c:v", "libx264", "-preset", "fast", "-crf", "18", "-r", str(FPS),
            "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2", "-shortest", str(hook_part),
        ])

        rest_mp3, rest_timings = _synthesize_tts_with_timings(
            rest_spoken, lang, work / "breakdown_rest_tts.mp3", rate="+8%"
        )
        rest_tts_dur = ffprobe_duration(rest_mp3)
        rest_dur = max(10.0, min(max(10.0, SHORT_TARGET_MAX_S - hook_dur - closing_dur), rest_tts_dur + 0.55))
        rest_cues = dc.build_verbatim_cues_from_word_timings(
            rest_spoken, rest_timings, rest_tts_dur, lang=lang
        )
        rest_word_chunks = dc.build_word_by_word_chunks(
            rest_spoken, rest_timings, rest_tts_dur, lang=lang
        )
        rest_ass = build_viral_ass(
            rest_cues, work / "breakdown_rest.ass",
            accent_bgr=CINEMA_GOLD_BGR, margin_v=390, word_chunks=rest_word_chunks,
        )
        rest_beats = _extract_beat_boundaries(rest_spoken, rest_timings, rest_dur)
        rest_sfx_events: list[tuple[float, str, float | None]] = [(0.0, "whoosh", -16.0)]
        rest_bg = _render_chart_montage(
            rest_dur, work, work / "breakdown_rest_bg.mp4",
            manifest=manifest, primary_crop_key="nas_low",
            cut_len=2.1, mix_broll=True, beat_boundaries=rest_beats,
            lang=lang, prefer_native_charts=True,
            used_broll_stems=used_broll_stems, hook_pacing=True,
            sfx_events_out=rest_sfx_events,
        )
        rest_master_wav = afx.mix_cinema_master(
            rest_mp3, rest_dur, work / "breakdown_rest_master.wav",
            sfx_events=rest_sfx_events, bed_gain_db=-22.0,
        )
        rest_out = work / "part_breakdown_rest.mp4"
        _run([
            "ffmpeg", "-y",
            "-i", str(rest_bg), "-i", str(rest_master_wav),
            "-t", f"{rest_dur:.3f}",
            "-filter_complex",
            f"[0:v]ass='{_escape_ass_path(rest_ass)}',format=yuv420p[v]",
            "-map", "[v]", "-map", "1:a",
            "-c:v", "libx264", "-preset", "fast", "-crf", "18", "-r", str(FPS),
            "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2", "-shortest", str(rest_out),
        ])

        closing_mp4 = _render_closing_clip(
            lang, closing_dur, work, work / "closing.mp4",
            sfx_pop=pop_wav, cta_backdrop=cta_backdrop_clip,
            used_broll_stems=used_broll_stems, bed_offset_s=max(0.0, rest_dur - 0.18),
        )
        raw_out = work / "raw_final.mp4"
        _concat_clips_seamless([hook_part, rest_out, closing_mp4], raw_out, xfade_dur=0.18)
        _finalize_video_audio(raw_out, out_mp4)
    else:
        # Path B: Full Edge-TTS narration with dynamic WordBoundary first-sentence hook duration
        tts_mp3, word_timings = _synthesize_tts_with_timings(
            script["spoken"], lang, work / "breakdown_tts.mp3", rate="+8%"
        )
        tts_dur = ffprobe_duration(tts_mp3)
        body_dur = max(16.0, min(max(16.0, SHORT_TARGET_MAX_S - closing_dur), tts_dur + 0.6))
        hook_dur = lh.compute_first_sentence_hook_duration(
            script["spoken"], word_timings, tts_dur
        )

        # Verbatim voice-first captions: preserve 100% of spoken words synced to Edge-TTS WordBoundary timings
        scaled_cues = dc.build_verbatim_cues_from_word_timings(
            script["spoken"], word_timings, tts_dur, lang=lang
        )
        word_chunks = dc.build_word_by_word_chunks(
            script["spoken"], word_timings, tts_dur, lang=lang
        )

        lipsync_clip: Path | None = valid_custom_hook
        if lipsync_clip is not None:
            hook_mode = "lipsync_clip"
        elif lh.has_lipsync_api_credentials() and blazer_portrait is not None:
            hook_slice_mp3 = work / "hook_sentence.mp3"
            _run([
                "ffmpeg", "-y", "-i", str(tts_mp3), "-t", f"{hook_dur:.3f}",
                "-c:a", "libmp3lame", "-b:a", "192k", "-ar", "48000", "-ac", "1",
                str(hook_slice_mp3),
            ])
            lipsync_clip = lh.generate_lipsync_hook_via_api(
                blazer_portrait, hook_slice_mp3, work / "api_lipsync_hook.mp4"
            )
            if lipsync_clip is not None:
                hook_mode = "lipsync_api"

        # CRITICAL VISUAL RULE: NEVER render a frozen static portrait photo as a speaking host!
        # When a real moving lip-synced MP4 is available, use it; otherwise open directly on
        # high-impact full-bleed 9:16 live candlestick chart motion + bold cold-open headline.
        beats = _extract_beat_boundaries(script["spoken"], word_timings, body_dur)
        body_sfx_events: list[tuple[float, str, float | None]] = [(0.0, "riser", -16.0)]
        chart_bg = _render_chart_montage(
            body_dur, work, work / "breakdown_bg.mp4",
            manifest=manifest, primary_crop_key="nas_top",
            cut_len=2.1, mix_broll=True,
            beat_boundaries=beats,
            intro_blazer_clip=lipsync_clip,
            intro_blazer_portrait=None,
            lang=lang, prefer_native_charts=True,
            intro_blazer_dur=(hook_dur if lipsync_clip is not None else 0.0),
            used_broll_stems=used_broll_stems,
            hook_pacing=True,
            sfx_events_out=body_sfx_events,
        )
        bd_ass = build_viral_ass(
            scaled_cues, work / "breakdown.ass",
            accent_bgr=CINEMA_GOLD_BGR, margin_v=390, word_chunks=word_chunks,
        )
        body_master_wav = afx.mix_cinema_master(
            tts_mp3, body_dur, work / "breakdown_master.wav",
            sfx_events=body_sfx_events, bed_gain_db=-22.0,
        )

        body_out = work / "part_breakdown.mp4"
        _run([
            "ffmpeg", "-y",
            "-i", str(chart_bg), "-i", str(head_png),
            "-i", str(body_master_wav),
            "-t", f"{body_dur:.3f}",
            "-filter_complex",
            f"[0:v][1:v]overlay=0:0:enable='between(t,0,2.5)',ass='{_escape_ass_path(bd_ass)}',format=yuv420p[v]",
            "-map", "[v]", "-map", "2:a",
            "-c:v", "libx264", "-preset", "fast", "-crf", "18", "-r", str(FPS),
            "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2", "-shortest", str(body_out),
        ])

        closing_mp4 = _render_closing_clip(
            lang, closing_dur, work, work / "closing.mp4",
            sfx_pop=pop_wav, cta_backdrop=cta_backdrop_clip,
            used_broll_stems=used_broll_stems, bed_offset_s=max(0.0, body_dur - 0.24),
        )
        raw_out = work / "raw_final.mp4"
        _concat_clips_seamless([body_out, closing_mp4], raw_out, xfade_dur=0.24)
        _finalize_video_audio(raw_out, out_mp4)

    return {
        "engine_version": "viral_v1",
        "format_used": fmt,
        "lang": lang,
        "date": when.strftime("%Y-%m-%d"),
        "zuri_clip_id": (package or {}).get("clip_id") or None,
        "andres_hook_id": hook["id"],
        "andres_shirt": hook["shirt"],
        "andres_blazer": blazer_id,
        "hook_mode": hook_mode,
        "hook_dur_s": round(hook_dur, 2),
        "slot": (package or {}).get("slot") or "",
        "utm_clip_id": (package or {}).get("clip_id") or script["id"],
        "utm_shirt_key": (package or {}).get("shirt") or shirt_override or "",
        "breakdown_script_id": script["id"],
        "headline": headline,
        "topic": script["topic"],
        "duration_s": round(ffprobe_duration(out_mp4), 2),
        "closing_cta_headline": CLOSING_CTA_HEADLINE[lang],
        "closing_cta_pill": CLOSING_CTA_PILL[lang],
        "closing_disclaimer": CLOSING_DISCLAIMER[lang],
        "story_angle": resolved_story_angle,
        "story_hook": resolved_story_hook,
    }
