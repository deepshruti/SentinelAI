# Sentinel-RQ — System Architecture (Prototype)

## 1. Overview

Sentinel-RQ is structured as three layers sitting on top of two flat-file
data sources. Everything runs inside a single Streamlit process for this
hackathon prototype; the layers are still cleanly separated in `app.py` so
each could be extracted into its own service for a production build.

```
┌─────────────────────────────────────────────────────────────────┐
│                        DATA SOURCES                             │
│   data/mock_sensors.csv          data/active_permits.csv        │
└───────────────┬───────────────────────────┬─────────────────────┘
                │                           │
                ▼                           ▼
┌─────────────────────────────────────────────────────────────────┐
│              LAYER 1 — DATA INGESTION (Pandas)                  │
│  load_sensor_data() / load_permit_data()   [st.cache_data]      │
│  latest_readings()  -> most recent value per (Sector, Sensor)   │
└───────────────┬───────────────────────────────────────────────-─┘
                ▼
┌─────────────────────────────────────────────────────────────────┐
│         LAYER 2 — LOCAL CORRELATION ENGINE (rule-based)         │
│  evaluate_reading()      -> Normal / Warning / Anomalous        │
│  build_sector_snapshot() -> per-sector structured state         │
│  detect_compound_flags() -> sectors with permit + anomaly overlap│
└───────────────┬───────────────────────────────────────────────-─┘
                ▼
┌─────────────────────────────────────────────────────────────────┐
│          LAYER 3 — AI REASONING (Gemini via google-genai)       │
│  build_summary_text()  -> plain-text situational summary        │
│  build_prompt()        -> structured instruction + JSON schema  │
│  call_gemini()         -> gemini-2.5-flash, JSON response mode  │
└───────────────┬───────────────────────────────────────────────-─┘
                ▼
┌─────────────────────────────────────────────────────────────────┐
│            LAYER 4 — VISUALIZATION (Streamlit + Plotly)         │
│  render_kpis / render_alerts / render_sensor_table /            │
│  render_permit_table / render_timeseries / render_ai_results    │
└─────────────────────────────────────────────────────────────────┘
```

## 2. Why a Hybrid (Rule Engine + LLM) Design

A pure LLM approach would re-derive "is -40 Pa unsafe?" from scratch on
every call, which is slow, non-deterministic, and wastes tokens on simple
arithmetic. A pure rule-engine approach can flag *that* two conditions
overlap but can't explain the causal mechanism or produce prioritized,
context-aware directives in natural language.

Sentinel-RQ splits the work:

- **Rule engine (deterministic, instant, free):** decides per-reading
  status against static thresholds and flags any sector where an active
  permit overlaps with a non-normal reading. This powers the always-on
  "Live Alert Feed" with zero API calls.
- **LLM layer (on-demand, explanatory):** takes the rule engine's
  pre-screen as a starting point but is explicitly instructed to apply its
  own domain judgement, explain *why* a combination is dangerous, assign a
  0–100 risk score per sector, and produce prioritized containment
  directives with regulatory references where relevant.

## 3. Data Flow (single "Run Assessment" click)

1. User selects sectors in the sidebar → `selected_sectors`.
2. `build_sector_snapshot()` joins the latest sensor reading per
   `(Sector, Sensor_Type)` with active permits per sector.
3. `detect_compound_flags()` runs the deterministic pre-screen.
4. `build_summary_text()` renders the snapshot into human-readable text.
5. `build_prompt()` wraps that summary in a structured instruction that:
   - describes Sentinel-RQ's role and the compound-hazard concept,
   - injects the rule-engine's pre-screen result as a hint (not an answer),
   - specifies an exact JSON response schema.
6. `call_gemini()` sends the prompt to `gemini-2.5-flash` with
   `response_mime_type="application/json"` and parses the reply.
7. `render_ai_results()` draws a per-sector risk bar chart and expandable
   cards with compound hazards + prioritized directives.

## 4. Key Design Decisions

- **Single-file app (`app.py`)** — deliberately kept as one file for
  hackathon judging clarity and to guarantee "no placeholders, runs
  immediately." Functions are still modular and would map 1:1 onto
  separate modules (`ingestion.py`, `correlation.py`, `ai_engine.py`,
  `ui.py`) in a production refactor.
- **`st.cache_data` on CSV loads** — avoids re-reading disk on every
  Streamlit rerun (which happens on every widget interaction).
- **JSON-mode structured output** — the Gemini call requests
  `response_mime_type="application/json"` and a strict schema in the
  prompt, so the app can reliably parse `risk_score`, `compound_hazards`,
  and `directives` into UI components instead of scraping free text.
- **Session-state result caching** — the last AI assessment is stored in
  `st.session_state["last_ai_result"]` so it survives re-renders caused by
  other widget interactions (e.g. toggling a sector checkbox) without
  forcing a new API call.
- **Graceful degradation** — if no API key is configured or the API call
  fails, the error is caught and shown inline; the rest of the dashboard
  (tables, charts, local alert feed) keeps working without Gemini.

## 5. Extending Toward Production (see report Section 6 for full roadmap)

Swap-in points that require no architectural change, only new
implementations behind the same function signatures:

- `load_sensor_data()` / `load_permit_data()` → replace CSV reads with a
  live SCADA/OPC-UA feed and a permit-to-work system API.
- `THRESHOLDS` dict → replace static values with a rules engine driven by
  `compliance_rules.json` / regulatory database.
- `call_gemini()` → same interface could point at a fine-tuned or
  retrieval-augmented model without touching the UI layer.
