# Esquema de la Biblioteca de Entrenamiento — Método Coach Zuri en español

Archivo de estado: `automation/state/training_library.json`
Generador y sincronizador: `automation/training_library.py`
Página pública del curso: `site/curso/index.html` (`https://andygold777.github.io/mercado930/curso/`)

## Propósito

Cada clip publicado en el canal **Mercado 930** (`UCMMRqgos55yR-7Eu-t7Fd7A`) y cada nota de `/aprende/` se registra como un **mini-entrenamiento** dentro de un currículo ordenado por módulos, fiel a las enseñanzas en vivo de Coach Zuri (`@vectorgames_`).

## Estructura del JSON

```json
{
  "version": 1,
  "updated_at": "2027-01-01T22:00:00+00:00",
  "channel_id": "UCMMRqgos55yR-7Eu-t7Fd7A",
  "source_channel_id": "UC5XXALyV0HwtjbGwiDtuGGA",
  "master_playlist": {
    "title": "Curso gratis: Método Coach Zuri en español (todas las lecciones)",
    "description": "...",
    "playlist_id": null,
    "playlist_url": null
  },
  "modules": [
    {
      "id": "modulo-1-mentalidad-riesgo",
      "order": 1,
      "short_name": "Mentalidad y gestión de riesgo",
      "title": "Módulo 1: Mentalidad y gestión de riesgo (1% y demo)",
      "playlist_title": "Método Zuri en español · Módulo 1: Mentalidad y gestión de riesgo",
      "summary": "...",
      "playlist_description": "...",
      "playlist_id": null,
      "playlist_url": null
    }
  ],
  "lessons": [
    {
      "lesson_id": "short:lZBrz19SV7E",
      "content_type": "short",
      "video_id": "lZBrz19SV7E",
      "article_slug": null,
      "article_url": null,
      "source_live_video_id": "Or3PKqruydQ",
      "source_timestamp_s": 2461.2,
      "date": "2027-01-01",
      "module": "modulo-3-confirmacion-entradas",
      "lesson_order": 2,
      "title": "¿Operas SPX solo? Por qué Coach Zuri lo empareja con US30 y NAS100",
      "rule": "Empareja SPX con US30 o NAS100 antes de entrar para confirmar la dirección real del movimiento.",
      "key_quote": "Revisa US30 y NAS100 junto a SPX en lugar de entrar mirando un solo gráfico.",
      "level": "intermedio",
      "instruments": ["SPX", "NAS100", "US30"],
      "tags": ["emparejamiento", "confirmacion", "apertura-930"],
      "related_lessons": ["article:esperar-retroceso-y-confirmacion-atm-spx-nas100"],
      "status": "public"
    }
  ]
}
```

## Módulos del currículo

| ID | Orden | Enfoque fiel a Coach Zuri |
|---|---:|---|
| `modulo-1-mentalidad-riesgo` | 1 | Riesgo del 1% (o 0.5%), práctica en demo, aceptar pérdidas sin pánico y proteger la cuenta. |
| `modulo-2-apertura-930` | 2 | Preparación antes de la campana de las 9:30 NY, mapa diario y lotaje definido antes del clic. |
| `modulo-3-confirmacion-entradas` | 3 | Emparejar SPX con US30 y NAS100, esperar el retroceso, el temporizador de la vela y la señal ATM. |
| `modulo-4-cuando-no-operar` | 4 | Rango estrecho, días trampa, reducir el lote o quedarse fuera sin forzar operaciones. |
| `modulo-5-operaciones-en-vivo` | 5 | Análisis y revisiones en vivo paso a paso con Coach Zuri en la apertura de Nueva York. |

## Campos y reglas de cumplimiento

- **`content_type`**: `"short"` o `"article"`.
- **`level`**: `"básico"`, `"intermedio"` o `"avanzado"`.
- **`status`**: `"public"`, `"scheduled"` o `"private"`. Solo los videos `"public"` o `"scheduled"` se agregan a listas de reproducción de YouTube.
- **Idioma**: español limpio, sin palabras en inglés salvo símbolos y términos técnicos estándar (`SPX`, `NAS100`, `US30`, `ATM`, `VG`, `1%`, `RECAP 9:30 NY`).
- **Cumplimiento**: fiel a lo que enseña Coach Zuri, sin promesas de ganancias ni estadísticas inventadas, siempre con `"Solo educativo."` y `"en el perfil"` (nunca `"en bio"`).
