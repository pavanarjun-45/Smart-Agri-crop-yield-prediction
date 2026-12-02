# Live Integrations

## Weather: Open-Meteo

Weather lookups are connected to the public Open-Meteo geocoding and forecast APIs. No API key is required. Enter a town or district in Karnataka on **Weather & Market Prices** to request current conditions and today's forecast. The app only displays data returned by the provider; a failed provider request is shown as an error.

The JSON endpoint is:

```text
GET /api/v1/weather?location=Raichur
```

Open-Meteo references:

- [Geocoding API](https://open-meteo.com/en/docs/geocoding-api)
- [Weather Forecast API](https://open-meteo.com/en/docs)

Weather observations and forecasts are not crop-specific advice. The page shows the provider's observation time and retrieval time.

### Karnataka location and alerts

The page offers a State, District and optional Taluk selector. District names are validated against the project's supported Karnataka district list before a provider request. Weather locations are saved in the existing account or browser SQLite profile and included in successful weather activity.

The returned current and forecast values are converted into screen advisories using fixed thresholds:

- Heat: 35°C or higher, with a high-temperature advisory at 40°C or higher.
- Thunderstorms: weather-code text containing “thunderstorm.”
- Rain planning: 70% or higher probability or at least 10 mm forecast precipitation.
- Strong wind: 40 km/h or higher.
- Low-rain watch: less than 20% probability and less than 1 mm forecast precipitation.

These are non-official application alerts derived from provider data, not government warnings or crop-specific recommendations.

### Relevant crop information

The integration page also links to the selected UAS Raichur package-of-practices documents for rice/paddy, jowar, maize and wheat. The links are reference material only and are not automatic recommendations generated from the weather forecast.

## Karnataka mandi prices: data.gov.in / AGMARKNET

The market-price endpoint is implemented for the data.gov.in daily market-price resource, but the live query remains disabled until a data.gov.in API key is configured.

1. Sign in or register on [data.gov.in](https://www.data.gov.in/) and obtain an API key from your account.
2. In PowerShell, start from the repository root (the folder containing `.venv-smartagri`), set the key, change to the project directory, and start the application:

```powershell
$env:SMARTAGRI_DATA_GOV_API_KEY = "your-key"
Set-Location .\Predicting-Crop-Yields-Crop-Yield-Prediction-Enhancing-Agriculture-with-Machine-Learning-Hindi-master
& ..\.venv-smartagri\Scripts\python.exe app.py
```

If the server is already running, stop it with Ctrl+C in that terminal before restarting. Do not commit the key, enter it in the browser, or send it in chat. The application reads it server-side and requests Karnataka records from the AGMARKNET resource.

The JSON endpoint accepts a commodity and an optional district:

```text
GET /api/v1/market-prices?commodity=Tomato&district=Raichur
```

Prices and arrival dates are shown only when returned by the provider. A source date may be older than today; the page displays the provider's date rather than presenting it as a live quote. Missing or invalid credentials and provider failures return explicit errors, not sample prices.

## Crop disease detection

Automated disease detection remains disabled. The project contains no plant-leaf image dataset or disease classifier; `models/dtr.pkl` and `models/preprocessor.pkl` are the existing yield-prediction artifacts, not image models.

The Disease Detection page currently supports a crop-health observation note saved in the current browser's local storage. An optional image preview is created locally in the browser; the image is not uploaded, saved with the note, or analyzed. The UI continues to show **Model Not Configured**, and produces no diagnosis or treatment advice.

To enable a real classifier, the project needs a trained image model, its framework and inference/preprocessing requirements, the exact class-label mapping, data provenance/licensing, and evaluation evidence on representative field images. Integrate and validate those components before enabling any server upload or diagnosis result.
