"""
SENTINEL-RQ — Autonomous Biosafety Intelligence Platform
==========================================================
Hackathon prototype dashboard that fuses live sensor telemetry with
active work-permit data to detect COMPOUND HAZARDS — dangerous
condition combinations that no single sensor or permit system can
see on its own (e.g. HVAC maintenance draining containment pressure
at the exact moment a gas reading climbs toward its exposure limit).

Stack: Streamlit + Pandas + Plotly + Google GenAI SDK (Gemini)

Run with:
    streamlit run app.py

Requires a Gemini API key, supplied either via:
    - environment variable GEMINI_API_KEY, or
    - the "API Configuration" box in the sidebar at runtime.
"""

import os
import json
import re
from datetime import datetime

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st
from google import genai
from google.genai import types

# ----------------------------------------------------------------------------
# 1. PAGE CONFIG + GLOBAL CONSTANTS
# ----------------------------------------------------------------------------

st.set_page_config(
    page_title="Sentinel-RQ | Biosafety Intelligence Platform",
    page_icon="🛡️",
    layout="wide",
    initial_sidebar_state="expanded",
)

DATA_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data")
SENSORS_CSV = os.path.join(DATA_DIR, "mock_sensors.csv")
PERMITS_CSV = os.path.join(DATA_DIR, "active_permits.csv")

SECTORS = ["Sector Alpha", "Sector Beta", "Sector Gamma"]

SECTOR_META = {
    "Sector Alpha": {"label": "Bio-Incubation", "icon": "🧬"},
    "Sector Beta": {"label": "Chemical Synthesis", "icon": "⚗️"},
    "Sector Gamma": {"label": "AI Server Core", "icon": "🖥️"},
}

# Deterministic rule-based thresholds used by the local correlation engine.
# The AI layer reasons on top of these, it does not replace them.
#
# NOTE on Pressure Differential: containment sectors are held at NEGATIVE
# pressure on purpose (air flows IN, never out). More negative = safer.
# A reading drifting UP toward / past the threshold (e.g. -150 -> -40) means
# containment integrity is being lost, so we compare with plain ">=" against
# warn/critical exactly like any other "above is bad" metric - no special
# casing needed since the thresholds themselves are negative numbers.
THRESHOLDS = {
    "Pressure Differential": {"unit": "Pa", "warn": -80, "critical": -50, "direction": "above_is_bad"},
    "Acetone Vapor": {"unit": "PPM", "warn": 10, "critical": 25, "direction": "above_is_bad"},
    "Oxygen (O2)": {"unit": "%", "min_safe": 19.5, "max_safe": 23.5, "direction": "range"},
    "Core Temperature": {"unit": "Celsius", "warn": 33, "critical": 38, "direction": "above_is_bad"},
    "Ambient Temperature": {"unit": "Celsius", "warn": 26, "critical": 30, "direction": "above_is_bad"},
    "Humidity": {"unit": "%RH", "warn": 55, "critical": 70, "direction": "above_is_bad"},
}

STATUS_COLORS = {
    "Normal": "#2ecc71",
    "Warning": "#f1c40f",
    "Elevated": "#f39c12",
    "Anomalous": "#e74c3c",
    "Critical": "#e74c3c",
}

GEMINI_MODEL = "gemini-2.5-flash"

# ----------------------------------------------------------------------------
# 2. DARK THEME / CSS
# ----------------------------------------------------------------------------

def inject_css():
    st.markdown(
        """
        <style>
        .stApp {
            background-color: #0b0f14;
            color: #e6edf3;
        }
        section[data-testid="stSidebar"] {
            background-color: #0f1620;
            border-right: 1px solid #1e2a38;
        }
        .sentinel-header {
            display: flex;
            align-items: center;
            justify-content: space-between;
            padding: 1.1rem 1.4rem;
            border-radius: 14px;
            background: linear-gradient(135deg, #101820 0%, #16202c 60%, #0d1a12 100%);
            border: 1px solid #1e2a38;
            margin-bottom: 1.2rem;
        }
        .sentinel-title {
            font-size: 1.7rem;
            font-weight: 800;
            letter-spacing: 0.03em;
            color: #f5f7fa;
            margin: 0;
        }
        .sentinel-tagline {
            color: #7d93a8;
            font-size: 0.9rem;
            margin-top: 2px;
        }
        .kpi-card {
            background: #111a24;
            border: 1px solid #1e2a38;
            border-radius: 12px;
            padding: 0.9rem 1.1rem;
            text-align: left;
        }
        .kpi-label {
            color: #7d93a8;
            font-size: 0.78rem;
            text-transform: uppercase;
            letter-spacing: 0.06em;
        }
        .kpi-value {
            font-size: 1.7rem;
            font-weight: 700;
            color: #f5f7fa;
            margin-top: 2px;
        }
        .sector-pill {
            display: inline-block;
            padding: 3px 10px;
            border-radius: 999px;
            font-size: 0.75rem;
            font-weight: 600;
            border: 1px solid #2a3a4c;
            color: #b8c6d4;
            margin-right: 6px;
        }
        .status-badge {
            padding: 2px 10px;
            border-radius: 999px;
            font-size: 0.72rem;
            font-weight: 700;
            color: #08110a;
        }
        .alert-box {
            border-left: 4px solid #e74c3c;
            background: rgba(231, 76, 60, 0.08);
            padding: 0.7rem 1rem;
            border-radius: 6px;
            margin-bottom: 0.6rem;
        }
        .alert-box.warning {
            border-left-color: #f1c40f;
            background: rgba(241, 196, 15, 0.08);
        }
        .alert-box.info {
            border-left-color: #3498db;
            background: rgba(52, 152, 219, 0.08);
        }
        .directive-card {
            background: #111a24;
            border: 1px solid #1e2a38;
            border-left: 4px solid #e74c3c;
            border-radius: 10px;
            padding: 0.9rem 1.1rem;
            margin-bottom: 0.7rem;
        }
        .directive-card.medium { border-left-color: #f1c40f; }
        .directive-card.low { border-left-color: #2ecc71; }
        div[data-testid="stMetricValue"] {
            color: #f5f7fa;
        }
        </style>
        """,
        unsafe_allow_html=True,
    )


# ----------------------------------------------------------------------------
# 3. DATA LOADING
# ----------------------------------------------------------------------------

@st.cache_data(show_spinner=False)
def load_sensor_data() -> pd.DataFrame:
    df = pd.read_csv(SENSORS_CSV, parse_dates=["Timestamp"])
    df = df.sort_values("Timestamp")
    return df


@st.cache_data(show_spinner=False)
def load_permit_data() -> pd.DataFrame:
    df = pd.read_csv(PERMITS_CSV)
    return df


def latest_readings(sensor_df: pd.DataFrame) -> pd.DataFrame:
    """Most recent reading per (Sector, Sensor_Type)."""
    idx = sensor_df.groupby(["Sector", "Sensor_Type"])["Timestamp"].idxmax()
    return sensor_df.loc[idx].sort_values(["Sector", "Sensor_Type"]).reset_index(drop=True)


# ----------------------------------------------------------------------------
# 4. LOCAL CORRELATION / RULE ENGINE
# ----------------------------------------------------------------------------

def evaluate_reading(sensor_type: str, reading: float) -> str:
    """Return Normal / Warning / Anomalous based on static thresholds.
    Falls back to the Status column already present in the CSV if the
    sensor type has no configured threshold."""
    rule = THRESHOLDS.get(sensor_type)
    if not rule:
        return "Normal"
    direction = rule["direction"]
    if direction == "above_is_bad":
        # Works for ordinary "higher is worse" metrics (gas PPM, temperature,
        # humidity) AND for Pressure Differential, where the warn/critical
        # values are themselves negative numbers and ">=" still means
        # "trending toward the unsafe direction".
        critical = rule["critical"]
        warn = rule["warn"]
        if reading >= critical:
            return "Anomalous"
        if reading >= warn:
            return "Warning"
        return "Normal"
    if direction == "range":
        if reading < rule["min_safe"] or reading > rule["max_safe"]:
            return "Anomalous"
        return "Normal"
    return "Normal"


def build_sector_snapshot(sensor_df: pd.DataFrame, permit_df: pd.DataFrame) -> dict:
    """Aggregate latest sensor state + active permits per sector into a
    structured snapshot used both for on-screen KPIs and for the AI prompt."""
    latest = latest_readings(sensor_df)
    snapshot = {}
    for sector in SECTORS:
        sector_readings = latest[latest["Sector"] == sector]
        sector_permits = permit_df[
            (permit_df["Sector"] == sector) & (permit_df["Status"] == "Active")
        ]
        readings_list = []
        anomaly_count = 0
        for _, row in sector_readings.iterrows():
            computed_status = evaluate_reading(row["Sensor_Type"], row["Reading"])
            if computed_status in ("Anomalous", "Warning") or row["Status"] in (
                "Anomalous",
                "Elevated",
                "Critical",
                "Warning",
            ):
                anomaly_count += 1
            readings_list.append(
                {
                    "sensor_type": row["Sensor_Type"],
                    "reading": row["Reading"],
                    "unit": row["Unit"],
                    "status": row["Status"],
                    "rule_engine_status": computed_status,
                    "timestamp": str(row["Timestamp"]),
                }
            )
        permits_list = [
            {
                "permit_id": r["Permit_ID"],
                "work_type": r["Work_Type"],
                "crew": r["Assigned_Crew"],
                "risk_level": r["Risk_Level"],
            }
            for _, r in sector_permits.iterrows()
        ]
        snapshot[sector] = {
            "readings": readings_list,
            "active_permits": permits_list,
            "anomaly_count": anomaly_count,
            "has_active_permit": len(permits_list) > 0,
        }
    return snapshot


def detect_compound_flags(snapshot: dict) -> list:
    """Deterministic pre-check: a sector is flagged as a compound-hazard
    candidate when it has BOTH an active permit AND at least one
    anomalous/warning sensor reading at the same time. This is the
    rule-based half of the hybrid detection pipeline described in the
    project report; the AI layer explains *why* it matters and what to
    do about it."""
    flags = []
    for sector, data in snapshot.items():
        if data["has_active_permit"] and data["anomaly_count"] > 0:
            flags.append(
                {
                    "sector": sector,
                    "permits": data["active_permits"],
                    "anomalies": [
                        r
                        for r in data["readings"]
                        if r["rule_engine_status"] in ("Anomalous", "Warning")
                        or r["status"] in ("Anomalous", "Elevated", "Critical", "Warning")
                    ],
                }
            )
    return flags


# ----------------------------------------------------------------------------
# 5. PROMPT CONSTRUCTION
# ----------------------------------------------------------------------------

def build_summary_text(snapshot: dict, selected_sectors: list) -> str:
    """Turn the structured snapshot into a plain-text situational summary
    the model can reason over."""
    lines = []
    lines.append(f"SNAPSHOT TIME: {datetime.now().isoformat(timespec='seconds')}")
    lines.append(f"FACILITY: High-Containment Research Facility (BSL-3/BSL-4 mixed use)")
    lines.append("")
    for sector in selected_sectors:
        data = snapshot.get(sector)
        if not data:
            continue
        meta = SECTOR_META.get(sector, {})
        lines.append(f"--- {sector} ({meta.get('label', '')}) ---")
        if data["readings"]:
            lines.append("Sensor readings (most recent):")
            for r in data["readings"]:
                lines.append(
                    f"  - {r['sensor_type']}: {r['reading']} {r['unit']} "
                    f"[feed status: {r['status']}, rule-engine status: {r['rule_engine_status']}] "
                    f"at {r['timestamp']}"
                )
        else:
            lines.append("Sensor readings: none reported.")

        if data["active_permits"]:
            lines.append("Active work permits:")
            for p in data["active_permits"]:
                lines.append(
                    f"  - {p['permit_id']}: {p['work_type']} "
                    f"(crew: {p['crew']}, permit risk level: {p['risk_level']})"
                )
        else:
            lines.append("Active work permits: none.")
        lines.append("")
    return "\n".join(lines)


def build_prompt(summary_text: str, compound_flags: list) -> str:
    flags_text = "none detected by the rule engine" if not compound_flags else "\n".join(
        f"- {f['sector']}: active permit(s) "
        f"{[p['work_type'] for p in f['permits']]} overlapping with anomalous readings "
        f"{[a['sensor_type'] for a in f['anomalies']]}"
        for f in compound_flags
    )

    prompt = f"""
You are the Sentinel-RQ AI Reasoning Layer, an expert biosafety and industrial
safety analyst embedded in an autonomous risk-intelligence platform for a
high-containment research facility (BSL-3/BSL-4 mixed operations). Your job is
to CROSS-REFERENCE live sensor telemetry against active work permits across
three operational sectors (Sector Alpha - Bio-Incubation, Sector Beta -
Chemical Synthesis, Sector Gamma - AI Server Core) and identify COMPOUND
HAZARDS: dangerous condition combinations that emerge only when you connect
an active human activity (a permit) with a simultaneous environmental
deviation (a sensor reading). No single sensor or permit system can see
these on its own.

A classic example you must watch for: HVAC/filter maintenance work underway
in a sector at the same time containment pressure differential is trending
toward or past its safe minimum AND a volatile gas reading (e.g. acetone
vapor) is climbing toward its exposure limit. Individually these might look
like a routine maintenance ticket and a minor sensor blip. Together, they
mean the ventilation system is compromised while a hazardous vapor
accumulates in a covered spaces near a permitted work area - a compound
hazard that demands immediate action, not two separate low-priority tickets.

Apply the same cross-referencing logic to Sector Alpha (aerosol-generating
biological procedures under negative pressure) and Sector Gamma (thermal/
humidity stability for critical server infrastructure).

CURRENT FACILITY SNAPSHOT:
{summary_text}

RULE-ENGINE PRE-SCREEN (deterministic, already computed - use this as a
starting point, but apply your own domain judgement and do not just repeat it):
{flags_text}

TASK:
1. For each sector, determine an overall risk_score from 0-100 (0 = fully
   nominal, 100 = imminent containment failure).
2. Identify every COMPOUND HAZARD you find: a specific sector where an
   active permit's work activity interacts with a specific sensor anomaly
   to create risk beyond what either factor represents alone. Explain the
   causal mechanism in plain language.
3. For every compound hazard, output prioritized, actionable containment
   directives (e.g. suspend permit, increase air exchange rate, evacuate
   sector, escalate to safety officer) ordered by priority ("Immediate",
   "High", "Medium").
4. Give a short overall_summary (2-3 sentences) a safety officer could read
   in five seconds.
5. If a sector has no compound hazard, still return it with a low
   risk_score and an empty directives list - do not omit any sector.

Respond with ONLY valid JSON (no markdown fences, no commentary outside the
JSON) matching exactly this schema:

{{
  "overall_summary": "string",
  "sectors": [
    {{
      "sector": "Sector Alpha | Sector Beta | Sector Gamma",
      "risk_score": 0,
      "risk_level": "Low | Medium | High | Critical",
      "compound_hazards": [
        {{
          "title": "string",
          "explanation": "string",
          "contributing_permit": "string or null",
          "contributing_sensor": "string or null"
        }}
      ],
      "directives": [
        {{
          "priority": "Immediate | High | Medium",
          "action": "string",
          "regulatory_reference": "string or null"
        }}
      ]
    }}
  ]
}}
""".strip()
    return prompt


# ----------------------------------------------------------------------------
# 6. GEMINI API CALL
# ----------------------------------------------------------------------------

def get_api_key() -> str:
    if st.session_state.get("gemini_api_key"):
        return st.session_state["gemini_api_key"]
    return os.environ.get("GEMINI_API_KEY", "")


def call_gemini(prompt: str, api_key: str) -> dict:
    """Send the structured prompt to Gemini and parse the JSON reply.
    Raises RuntimeError with a human-readable message on any failure so the
    caller can surface it cleanly in the UI."""
    if not api_key:
        raise RuntimeError(
            "No Gemini API key found. Enter one in the sidebar under "
            "'API Configuration', or set the GEMINI_API_KEY environment variable."
        )

    try:
        client = genai.Client(api_key=api_key)
        response = client.models.generate_content(
            model=GEMINI_MODEL,
            contents=prompt,
            config=types.GenerateContentConfig(
                temperature=0.3,
                response_mime_type="application/json",
            ),
        )
    except Exception as exc:  # network / auth / SDK errors
        raise RuntimeError(f"Gemini API request failed: {exc}") from exc

    raw_text = getattr(response, "text", None)
    if not raw_text:
        raise RuntimeError("Gemini returned an empty response.")

    cleaned = raw_text.strip()
    # Defensive cleanup in case the model wraps output in markdown fences
    # despite the structured-output instruction.
    cleaned = re.sub(r"^```(json)?", "", cleaned.strip())
    cleaned = re.sub(r"```$", "", cleaned.strip())

    try:
        return json.loads(cleaned)
    except json.JSONDecodeError as exc:
        raise RuntimeError(
            f"Could not parse Gemini's response as JSON. Raw output:\n\n{raw_text}"
        ) from exc


# ----------------------------------------------------------------------------
# 7. UI COMPONENTS
# ----------------------------------------------------------------------------

def render_header():
    st.markdown(
        """
        <div class="sentinel-header">
            <div>
                <p class="sentinel-title">🛡️ SENTINEL-RQ</p>
                <p class="sentinel-tagline">Connecting Every Signal Before It Becomes a Breach — Autonomous Biosafety Intelligence Platform</p>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def render_kpis(snapshot: dict, selected_sectors: list, permit_df: pd.DataFrame):
    total_anomalies = sum(snapshot[s]["anomaly_count"] for s in selected_sectors if s in snapshot)
    active_permits = permit_df[
        (permit_df["Status"] == "Active") & (permit_df["Sector"].isin(selected_sectors))
    ]
    compound_flags = detect_compound_flags({s: snapshot[s] for s in selected_sectors if s in snapshot})

    c1, c2, c3, c4 = st.columns(4)
    with c1:
        st.markdown(
            f"""<div class="kpi-card"><div class="kpi-label">Sectors Monitored</div>
            <div class="kpi-value">{len(selected_sectors)}</div></div>""",
            unsafe_allow_html=True,
        )
    with c2:
        st.markdown(
            f"""<div class="kpi-card"><div class="kpi-label">Active Permits</div>
            <div class="kpi-value">{len(active_permits)}</div></div>""",
            unsafe_allow_html=True,
        )
    with c3:
        st.markdown(
            f"""<div class="kpi-card"><div class="kpi-label">Anomalous Readings</div>
            <div class="kpi-value">{total_anomalies}</div></div>""",
            unsafe_allow_html=True,
        )
    with c4:
        st.markdown(
            f"""<div class="kpi-card"><div class="kpi-label">Compound Hazard Candidates</div>
            <div class="kpi-value">{len(compound_flags)}</div></div>""",
            unsafe_allow_html=True,
        )
    st.write("")


def render_alerts(compound_flags: list):
    st.subheader("🚨 Live Alert Feed")
    if not compound_flags:
        st.markdown(
            '<div class="alert-box info">No overlapping permit + anomaly conditions detected '
            "by the local correlation engine right now.</div>",
            unsafe_allow_html=True,
        )
        return
    for flag in compound_flags:
        permits_txt = ", ".join(p["work_type"] for p in flag["permits"])
        anomalies_txt = ", ".join(
            f"{a['sensor_type']} ({a['reading']} {a['unit']})" for a in flag["anomalies"]
        )
        st.markdown(
            f"""<div class="alert-box">
            <b>{flag['sector']}</b> — active work <i>{permits_txt}</i> is overlapping with
            anomalous readings: <i>{anomalies_txt}</i>. Potential compound hazard — recommend
            running the full AI Threat Assessment.
            </div>""",
            unsafe_allow_html=True,
        )


def render_sensor_table(sensor_df: pd.DataFrame, selected_sectors: list):
    st.subheader("📡 Live Sensor Feed")
    latest = latest_readings(sensor_df)
    view = latest[latest["Sector"].isin(selected_sectors)].copy()
    view = view.sort_values(["Sector", "Sensor_Type"])
    st.dataframe(
        view,
        use_container_width=True,
        hide_index=True,
        column_config={
            "Timestamp": st.column_config.DatetimeColumn("Timestamp", format="YYYY-MM-DD HH:mm:ss"),
            "Reading": st.column_config.NumberColumn("Reading", format="%.2f"),
        },
    )


def render_permit_table(permit_df: pd.DataFrame, selected_sectors: list):
    st.subheader("📋 Active Work Permits")
    view = permit_df[permit_df["Sector"].isin(selected_sectors)].copy()
    st.dataframe(view, use_container_width=True, hide_index=True)


def render_timeseries(sensor_df: pd.DataFrame, selected_sectors: list):
    st.subheader("📈 Sensor Trends")
    view = sensor_df[sensor_df["Sector"].isin(selected_sectors)].copy()
    if view.empty:
        st.info("No sensor history for the selected sectors.")
        return
    sensor_types = sorted(view["Sensor_Type"].unique())
    tabs = st.tabs(sensor_types)
    for tab, sensor_type in zip(tabs, sensor_types):
        with tab:
            sub = view[view["Sensor_Type"] == sensor_type]
            fig = px.line(
                sub,
                x="Timestamp",
                y="Reading",
                color="Sector",
                markers=True,
                template="plotly_dark",
            )
            unit = sub["Unit"].iloc[0] if not sub.empty else ""
            fig.update_layout(
                height=340,
                margin=dict(l=10, r=10, t=30, b=10),
                paper_bgcolor="rgba(0,0,0,0)",
                plot_bgcolor="rgba(0,0,0,0)",
                yaxis_title=f"Reading ({unit})",
                legend=dict(orientation="h", yanchor="bottom", y=1.02),
            )
            st.plotly_chart(fig, use_container_width=True)


def risk_color(level: str) -> str:
    return {
        "Low": "#2ecc71",
        "Medium": "#f1c40f",
        "High": "#e67e22",
        "Critical": "#e74c3c",
    }.get(level, "#7d93a8")


def render_ai_results(result: dict):
    st.subheader("🧠 AI Threat Assessment Results")
    st.markdown(
        f"""<div class="alert-box info"><b>Overall Summary:</b> {result.get('overall_summary', 'N/A')}</div>""",
        unsafe_allow_html=True,
    )

    sectors = result.get("sectors", [])
    if not sectors:
        st.warning("The model did not return sector-level results.")
        return

    score_df = pd.DataFrame(
        [{"Sector": s.get("sector", "Unknown"), "Risk Score": s.get("risk_score", 0)} for s in sectors]
    )
    fig = go.Figure(
        go.Bar(
            x=score_df["Sector"],
            y=score_df["Risk Score"],
            marker_color=[
                risk_color(next((s.get("risk_level") for s in sectors if s.get("sector") == sec), "Low"))
                for sec in score_df["Sector"]
            ],
            text=score_df["Risk Score"],
            textposition="outside",
        )
    )
    fig.update_layout(
        template="plotly_dark",
        height=320,
        margin=dict(l=10, r=10, t=30, b=10),
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        yaxis=dict(range=[0, 100], title="Risk Score (0-100)"),
    )
    st.plotly_chart(fig, use_container_width=True)

    for s in sectors:
        meta = SECTOR_META.get(s.get("sector", ""), {})
        level = s.get("risk_level", "Low")
        with st.expander(
            f"{meta.get('icon', '•')} {s.get('sector', 'Unknown')} — "
            f"Risk: {level} ({s.get('risk_score', 0)}/100)",
            expanded=level in ("High", "Critical"),
        ):
            hazards = s.get("compound_hazards", [])
            if hazards:
                st.markdown("**Compound Hazards Identified:**")
                for h in hazards:
                    st.markdown(
                        f"- **{h.get('title', 'Untitled hazard')}** — {h.get('explanation', '')}\n"
                        f"  <br><i>Permit: {h.get('contributing_permit') or '—'} | "
                        f"Sensor: {h.get('contributing_sensor') or '—'}</i>",
                        unsafe_allow_html=True,
                    )
            else:
                st.markdown("No compound hazards identified for this sector.")

            directives = s.get("directives", [])
            if directives:
                st.markdown("**Recommended Directives:**")
                for d in directives:
                    priority = d.get("priority", "Medium")
                    css_class = {"Immediate": "", "High": "", "Medium": "medium", "Low": "low"}.get(
                        priority, "medium"
                    )
                    reg = d.get("regulatory_reference")
                    st.markdown(
                        f"""<div class="directive-card {css_class}">
                        <b>[{priority}]</b> {d.get('action', '')}
                        {f'<br><span style="color:#7d93a8;font-size:0.8rem;">Ref: {reg}</span>' if reg else ''}
                        </div>""",
                        unsafe_allow_html=True,
                    )


# ----------------------------------------------------------------------------
# 8. MAIN APP
# ----------------------------------------------------------------------------

def main():
    inject_css()
    render_header()

    sensor_df = load_sensor_data()
    permit_df = load_permit_data()

    # ---------------- Sidebar ----------------
    with st.sidebar:
        st.markdown("### 🗺️ Sector Selection")
        selected_sectors = []
        for sector in SECTORS:
            meta = SECTOR_META[sector]
            checked = st.checkbox(
                f"{meta['icon']} {sector} — {meta['label']}", value=True, key=f"chk_{sector}"
            )
            if checked:
                selected_sectors.append(sector)
        if not selected_sectors:
            st.warning("Select at least one sector to view data.")

        st.markdown("---")
        st.markdown("### 🔑 API Configuration")
        env_key_present = bool(os.environ.get("GEMINI_API_KEY"))
        default_hint = "Using GEMINI_API_KEY from environment" if env_key_present else "No key detected"
        st.caption(default_hint)
        api_key_input = st.text_input(
            "Gemini API Key (optional if set as env var)",
            type="password",
            key="gemini_api_key",
            placeholder="AIza...",
        )
        st.caption(f"Model: `{GEMINI_MODEL}`")

        st.markdown("---")
        st.markdown("### ℹ️ About")
        st.caption(
            "Sentinel-RQ correlates SCADA-style sensor telemetry with active "
            "work permits to surface compound hazards that isolated safety "
            "systems cannot detect on their own. This is a hackathon "
            "prototype running on mock CSV data."
        )

    if not selected_sectors:
        st.stop()

    snapshot = build_sector_snapshot(sensor_df, permit_df)
    compound_flags = detect_compound_flags({s: snapshot[s] for s in selected_sectors})

    # ---------------- Top KPIs + Alerts ----------------
    render_kpis(snapshot, selected_sectors, permit_df)
    render_alerts(compound_flags)

    st.markdown("---")

    # ---------------- Data tables ----------------
    col1, col2 = st.columns([1.3, 1])
    with col1:
        render_sensor_table(sensor_df, selected_sectors)
    with col2:
        render_permit_table(permit_df, selected_sectors)

    st.markdown("---")
    render_timeseries(sensor_df, selected_sectors)

    st.markdown("---")

    # ---------------- AI Threat Assessment ----------------
    st.subheader("🛰️ Sentinel-RQ AI Threat Assessment")
    st.caption(
        "Builds a structured summary of the selected sectors' sensor state "
        "and active permits, then sends it to Gemini for cross-referenced "
        "compound hazard analysis."
    )

    run_clicked = st.button("▶ Run Sentinel-RQ Threat Assessment", type="primary", use_container_width=False)

    if run_clicked:
        summary_text = build_summary_text(snapshot, selected_sectors)
        prompt = build_prompt(summary_text, compound_flags)

        with st.expander("🔍 View generated data summary sent to the model"):
            st.code(summary_text, language="text")

        api_key = get_api_key()
        with st.spinner("Sentinel-RQ AI is cross-referencing sensors and permits..."):
            try:
                result = call_gemini(prompt, api_key)
                st.session_state["last_ai_result"] = result
            except RuntimeError as exc:
                st.error(str(exc))
                st.session_state["last_ai_result"] = None

    if st.session_state.get("last_ai_result"):
        render_ai_results(st.session_state["last_ai_result"])


if __name__ == "__main__":
    main()
