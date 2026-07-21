# Sentinel-RQ — Setup & Demo Procedure

## A. First-Time Setup

1. Unzip the delivered project folder and open a terminal inside it.
2. Create and activate a virtual environment (optional but recommended):
   ```bash
   python3 -m venv venv
   source venv/bin/activate        # Windows: venv\Scripts\activate
   ```
3. Install dependencies:
   ```bash
   pip install -r requirements.txt
   ```
4. Get a free Gemini API key from https://aistudio.google.com/apikey.
5. Provide the key using **either**:
   - Environment variable:
     ```bash
     export GEMINI_API_KEY=your_key_here      # Windows: set GEMINI_API_KEY=your_key_here
     ```
   - Or the sidebar text box at runtime (see step C.3 below) — nothing is
     saved to disk when entered this way.

## B. Launching the App

```bash
streamlit run app.py
```

Streamlit prints a local URL (typically `http://localhost:8501`) and opens
it in your default browser automatically.

## C. Demo Walkthrough (suggested judge/demo script)

1. **Show the dashboard load** — point out the dark-themed header, sidebar
   sector toggles (Sector Alpha / Beta / Gamma), and the four KPI cards
   (Sectors Monitored, Active Permits, Anomalous Readings, Compound Hazard
   Candidates).
2. **Point out the Live Alert Feed** — with default data, Sector Beta is
   already flagged by the local rule engine (no API call needed) because
   its HVAC permit overlaps with an anomalous pressure/gas reading. This
   demonstrates the system works even with zero AI cost for basic
   awareness.
3. **If no key is set yet**, paste a Gemini API key into the sidebar's
   "API Configuration" box now.
4. **Show the data tables** — the live sensor feed (latest reading per
   sensor per sector) and the active permits table.
5. **Show the trend charts** — switch between the tabs (Pressure
   Differential, Acetone Vapor, Core Temperature, etc.) to show Sector
   Beta's pressure falling and acetone rising over time while Alpha/Gamma
   stay flat — this is the visual evidence behind the alert.
6. **Click "▶ Run Sentinel-RQ Threat Assessment."** While it's loading,
   narrate: "This builds a structured summary of every selected sector and
   sends it to Gemini with an explicit instruction to cross-reference
   permits against sensor anomalies."
7. **Expand "View generated data summary sent to the model"** to show the
   judges exactly what data left the machine — full transparency, no black
   box.
8. **Walk through the AI results**: the overall summary line, the
   per-sector risk-score bar chart, and the expandable sector cards
   showing the compound hazard explanation and prioritized directives
   (Immediate / High / Medium).
9. **Toggle a sector off** in the sidebar (e.g. uncheck Sector Gamma) and
   re-run the assessment to show the platform scales to partial-facility
   monitoring.

## D. Troubleshooting

| Symptom | Likely Cause | Fix |
|---|---|---|
| `ModuleNotFoundError` on launch | Dependencies not installed | Re-run `pip install -r requirements.txt` inside the active virtual environment |
| Sidebar shows "No key detected" | `GEMINI_API_KEY` not exported in this shell | Export it again, or paste directly into the sidebar box |
| "Gemini API request failed" error banner | Invalid/expired key, no internet, or quota exceeded | Verify the key at https://aistudio.google.com/apikey and check your network connection |
| "Could not parse Gemini's response as JSON" | Rare model formatting slip | Click "Run Sentinel-RQ Threat Assessment" again; the JSON response-mode setting normally prevents this |
| Charts/tables empty | All sectors deselected in sidebar | Re-check at least one sector checkbox |

## E. Customizing the Demo

- Edit `data/mock_sensors.csv` or `data/active_permits.csv` and restart the
  app (or clear Streamlit's cache via the ⋮ menu → "Clear cache") to try a
  different scenario.
- Adjust `THRESHOLDS` near the top of `app.py` to tune what counts as a
  "Warning" vs. "Anomalous" reading.
- Swap `GEMINI_MODEL = "gemini-2.5-flash"` for another available Gemini
  model string if desired.
