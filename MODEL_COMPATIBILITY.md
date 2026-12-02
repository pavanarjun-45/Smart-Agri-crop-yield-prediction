# Model Runtime Compatibility

The supplied `dtr.pkl` and `preprocessor.pkl` were serialized with scikit-learn 1.5.1, as recorded by the training notebook. Load them only in the pinned environment below; unpickling them with a different scikit-learn version may produce warnings or incorrect behavior.

## Pinned runtime

- Python: 3.12.14 (`.python-version`)
- scikit-learn: 1.5.1 (`requirements.txt`)

## Create and activate the compatible environment

Run these commands from the project directory in PowerShell:

```powershell
uv python install 3.12.14
uv venv --python 3.12.14 ..\.venv-smartagri
uv pip install --python ..\.venv-smartagri\Scripts\python.exe -r requirements.txt
..\.venv-smartagri\Scripts\Activate.ps1
python app.py
```

The application checks the scikit-learn version before loading either pickle and stops with an actionable message if the runtime does not match.

## Phase 2 data and assistant

- Successful yield estimates are stored in SQLite at `instance/smartagri.sqlite3` by default. Set `SMARTAGRI_DATABASE` to use another database path.
- The app creates `instance/secret_key` on first run to keep signed browser sessions stable across restarts. Keep the `instance` directory private and out of version control; `.gitignore` excludes it. For deployments, set a private `SMARTAGRI_SECRET_KEY` environment variable and configure secure cookies when serving over HTTPS.
- History is scoped to an anonymous browser session. It stores model inputs and the estimate, not account or contact details. Predictions from invalid form submissions are not stored.
- The agriculture assistant searches a small fixed knowledge base and links to its sources. It does not use an LLM or provide live weather, market prices, field diagnoses, or fertilizer/pesticide doses. See `AGRICULTURE_KNOWLEDGE_BASE.md`.
- Disease Detection offers browser-local image preview and observation notes only. Image bytes are not sent to the server or analyzed; diagnosis remains disabled until a real, evaluated image model is configured.
- Crop Recommendation and Soil Analysis link to selected UAS Raichur Government of Karnataka reference documents only; they do not produce a recommendation or soil interpretation. Crop Calendar is a browser-scoped personal task planner, not an automatic planting/harvest schedule. See `KARNATAKA_AGRICULTURE_SOURCES.md`.
- Run regression tests from the activated compatible environment:

```powershell
python -m unittest discover -s tests -v
```
