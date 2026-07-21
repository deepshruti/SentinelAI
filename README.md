# 🛡️ Sentinel-RQ — Autonomous Biosafety Intelligence Platform

*Connecting Every Signal Before It Becomes a Breach*

A hackathon prototype dashboard that fuses live sensor telemetry with active
work-permit data to detect **compound hazards** — dangerous condition
combinations that no single sensor or permit system can see on its own.
Example: HVAC maintenance underway in a sector at the exact moment
containment pressure drops and a volatile gas reading climbs.

Built with **Streamlit + Pandas + Plotly + Google GenAI SDK (Gemini)**.

---

## 1. Quick Start

### Prerequisites
- Python 3.10+
- A free [Gemini API key](https://aistudio.google.com/apikey)

### Setup

```bash
# 1. Unzip the project and move into it
cd sentinel-rq

# 2. (Recommended) create a virtual environment
python3 -m venv venv
source venv/bin/activate        # Windows: venv\Scripts\activate

# 3. Install dependencies
pip install -r requirements.txt

# 4. Provide your Gemini API key (either option works)
cp .env.example .env            # then edit .env and paste your key
export GEMINI_API_KEY=your_key_here   # or set it directly in your shell

# 5. Run the app
streamlit run app.py
```

Streamlit will open the dashboard at `http://localhost:8501`.

If you don't want to set an environment variable, you can also paste the API
key directly into the **API Configuration** box in the sidebar at runtime —
nothing is written to disk.

---

## 2. What the App Does

1. **Loads two local datasets** — `data/mock_sensors.csv` (time-series
   sensor telemetry) and `data/active_permits.csv` (work-permit log) — with
   Pandas.
2. **Renders a dark-themed dashboard** with a sidebar for selecting which of
   the three operational sectors to monitor (Sector Alpha / Beta / Gamma).
3. **Displays interactive tables** of the live sensor feed and active
   permits, plus Plotly time-series trend charts per sensor type.
4. **Runs a local deterministic correlation engine** that flags any sector
   where an active permit overlaps with an anomalous/warning sensor
   reading — this is the fast, offline "pre-screen" alert feed.
5. **On demand ("▶ Run Sentinel-RQ Threat Assessment")**, builds a
   structured text summary of the selected sectors and sends it to Gemini
   (`gemini-2.5-flash`) with an explicit instruction to cross-reference
   permits and sensors and surface compound hazards, with prioritized,
   actionable containment directives.
6. **Parses the model's structured JSON response** and renders per-sector
   risk scores, a risk-score bar chart, identified compound hazards, and
   prioritized directives.

---

## 3. Project Structure

```
sentinel-rq/
├── app.py                     # Complete Streamlit application (single file)
├── requirements.txt           # Python dependencies
├── .env.example                # Template for your Gemini API key
├── .streamlit/
│   └── config.toml            # Dark theme configuration
├── data/
│   ├── mock_sensors.csv       # Mock SCADA/EMS sensor telemetry (time series)
│   └── active_permits.csv     # Mock permit-to-work log
└── docs/
    ├── ARCHITECTURE.md        # System architecture & data flow
    ├── WORKING.md             # How the correlation + AI pipeline works
    └── PROCEDURE.md           # Step-by-step run/demo procedure
```

---

## 4. Datasets

### `data/mock_sensors.csv`
| Column | Description |
|---|---|
| `Timestamp` | Reading time (`YYYY-MM-DD HH:MM:SS`) |
| `Sector` | Sector Alpha / Beta / Gamma |
| `Sensor_Type` | e.g. Pressure Differential, Acetone Vapor, Oxygen (O2), Core Temperature, Ambient Temperature, Humidity |
| `Reading` | Numeric sensor value |
| `Unit` | Pa, PPM, %, Celsius, %RH |
| `Status` | Feed-reported status (Normal / Warning / Elevated / Anomalous / Critical) |

The Sector Beta rows model the scenario from the project report: pressure
differential trending from a safe -150 Pa toward an unsafe -40 Pa while
acetone vapor climbs from 2 PPM toward 18 PPM — concurrent with an active
HVAC filter-replacement permit.

### `data/active_permits.csv`
| Column | Description |
|---|---|
| `Permit_ID` | Unique permit identifier |
| `Sector` | Sector the permit applies to |
| `Work_Type` | Description of the work being performed |
| `Assigned_Crew` | Crew responsible |
| `Risk_Level` | Low / Medium / High |
| `Status` | Active / Closed |

Feel free to edit these CSVs or swap in your own to demo different
scenarios — the app re-reads them on every restart (cached with
`st.cache_data`).

---

## 5. Notes & Limitations

- This is a **hackathon prototype** running on **mock, synthetic data only**
  — it is not connected to any real facility, sensor network, or permit
  system, and should not be used for actual safety-critical decisions.
- The rule-based correlation engine and threshold values in `app.py`
  (`THRESHOLDS` dict) are illustrative defaults, not certified safety
  limits.
- AI-generated directives are advisory output from a general-purpose LLM,
  not validated engineering guidance. Always route real containment
  decisions through qualified biosafety/EHS professionals.
- No data leaves your machine except the structured text summary sent to
  the Gemini API when you click "Run Sentinel-RQ Threat Assessment".

See `docs/ARCHITECTURE.md`, `docs/WORKING.md`, and `docs/PROCEDURE.md` for
deeper technical detail and `sentinel-rq-report.md` (original project
report) for the full problem statement and future roadmap.
