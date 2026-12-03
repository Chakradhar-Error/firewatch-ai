# FIREWATCH AI

Explainable wildfire risk & disaster-response platform (CipherCop 2026, Track 2).

## Run
```
python -m venv .venv && source .venv/bin/activate     # Windows: .venv\Scripts\activate.bat
pip install -r requirements.txt
pytest -v
streamlit run app.py
```

## Live data
1. Get a free MAP_KEY: https://firms.modaps.eosdis.nasa.gov/api/map_key/
2. Either paste it in the sidebar (Live NASA FIRMS mode) or set it once:
   - macOS/Linux: `export NASA_FIRMS_MAP_KEY=your_key`
   - Windows CMD: `set NASA_FIRMS_MAP_KEY=your_key`
3. Choose **Live NASA FIRMS API** + **Live Open-Meteo Forecast API** in the sidebar.

Fallback chain (always labelled in the UI): live API → last cached live result → `data/backup_real_firms.csv` → simulated demo.
See `data/README_backup_csv.txt` to add your real backup CSV.
