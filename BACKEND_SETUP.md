# SmartAgri backend foundation

## Database and ownership

SmartAgri uses SQLite through SQLAlchemy. Startup creates missing tables and applies additive SQLite migrations to existing databases. Existing browser-owned yield predictions, calendar entries, weather lookups, and browser preferences are retained.

The schema includes:

- `users` and one-to-one `user_preferences`
- `prediction_history` and `faostat_prediction_history`, with separate model inputs and nullable account ownership
- `crop_calendar_tasks` and `weather_lookup_history`, also scoped to either a signed-in account or a guest browser
- `soil_reports`, owned by a farmer account
- `feedback`, scoped to an account or a guest browser
- `browser_profiles`, retained for guest preferences

Guest records are not automatically attached to an account at registration or login. A signed-in user sees only rows owned by that account; guests continue to see rows associated with their signed browser session. Existing legacy rows remain guest/browser-owned until an explicit, privacy-safe transfer feature is added.

Farmer registration is available at `/register`. Email addresses are normalized before storage, passwords are hashed with Werkzeug's `scrypt`, and `/account` is protected by sign-in. General agriculture pages and guest prediction use remain available without registration. Account location, language, and prediction preferences persist in SQLite.

All account and preference forms use session-bound CSRF tokens, including location and crop-calendar changes. Guest prediction endpoints remain available for existing clients and continue to store rows only in the signed browser session's scope.

## Backup

Back up the active database before deploying schema changes. From PowerShell:

```powershell
Set-Location -LiteralPath 'D:\Predicting-Crop-Yields-Crop-Yield-Prediction-Enhancing-Agriculture-with-Machine-Learning\Predicting-Crop-Yields-Crop-Yield-Prediction-Enhancing-Agriculture-with-Machine-Learning-Hindi-master'
& ..\.venv-smartagri\Scripts\python.exe -m flask --app app backup-db
```

By default, the command writes a timestamped backup under `instance\backups`. To choose a destination:

```powershell
& ..\.venv-smartagri\Scripts\python.exe -m flask --app app backup-db --destination 'D:\Backups\smartagri.sqlite3'
```

Keep backup files private and outside `static`. `SMARTAGRI_DATABASE` can point the app to a different SQLite file.

## Run and verify

```powershell
Set-Location -LiteralPath 'D:\Predicting-Crop-Yields-Crop-Yield-Prediction-Enhancing-Agriculture-with-Machine-Learning\Predicting-Crop-Yields-Crop-Yield-Prediction-Enhancing-Agriculture-with-Machine-Learning-Hindi-master'
& ..\.venv-smartagri\Scripts\python.exe app.py
```

Run the automated suite from the same directory:

```powershell
& ..\.venv-smartagri\Scripts\python.exe -m unittest discover -s tests -v
```

No dependency was added for this phase; Flask, SQLAlchemy, Werkzeug, and Click are already pinned in `requirements.txt`.

## Phase 3 real-time agriculture services

The Weather & Market page provides:

- Live Open-Meteo current conditions and hourly/daily forecasts.
- Karnataka State, District and optional Taluk selections.
- Saved district and taluk preferences for signed-in and guest users.
- Threshold-based weather alerts for heat, thunderstorms, rain, strong wind and low-rain conditions.
- Links to relevant UAS Raichur crop package-of-practices PDFs.

Open-Meteo does not require an API key. Live weather can be queried at:

```text
GET /api/v1/weather?state=Karnataka&district=Raichur&taluk=Lingasugur
```

AGMARKNET market prices remain separate from weather. The server uses the data.gov.in AGMARKNET resource only when `SMARTAGRI_DATA_GOV_API_KEY` is set:

```powershell
$env:SMARTAGRI_DATA_GOV_API_KEY = "your-key"
& ..\.venv-smartagri\Scripts\python.exe app.py
```

The key must not be committed or entered in browser fields. If no key is configured, the market page and API return explicit key-required states and never show fabricated prices.
