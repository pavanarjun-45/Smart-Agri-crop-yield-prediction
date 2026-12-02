from calendar import Calendar
from datetime import date
import hmac
import math
import re
import secrets
from functools import wraps
from io import BytesIO

from flask import (
    Blueprint,
    abort,
    current_app,
    flash,
    g,
    jsonify,
    redirect,
    render_template,
    request,
    send_file,
    session,
    url_for,
)
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from werkzeug.security import check_password_hash, generate_password_hash

from .database import (
    create_user,
    delete_calendar_task,
    get_browser_profile,
    get_dashboard_data,
    get_auth_user_by_email,
    get_prediction,
    get_user,
    save_browser_language,
    list_faostat_predictions,
    list_calendar_tasks,
    list_predictions,
    save_faostat_prediction,
    save_browser_location,
    save_calendar_task,
    save_prediction,
    save_weather_lookup,
)
from .report_service import create_prediction_pdf
from .integration_status import (
    get_integration_status,
    get_module_integrations,
)
from .knowledge_base import find_answer
from .market_service import MarketProviderError, get_market_prices
from .regional_sources import (
    CROP_PRACTICE_REFERENCES,
    SOIL_TEST_REFERENCE,
    UAS_RAICHUR_PRACTICES_INDEX,
)
from .weather_service import (
    WeatherLocationNotFound,
    WeatherProviderError,
    get_current_weather,
)

main = Blueprint("main", __name__)

MODULE_PAGES = {
    "weather-market": {
        "title": "Weather & Market Prices",
        "active_page": "weather-market",
        "status": "Weather Ready · Market API Key Required",
        "status_kind": "demo",
        "description": (
            "Live weather uses Open-Meteo. Market prices use data.gov.in "
            "when the server API key is configured."
        ),
        "detail": (
            "Each live value is requested from its provider; no sample "
            "weather or market prices are displayed."
        ),
    },
}

EXPERIENCE_OPTIONS = (
    {
        "value": "farmer",
        "label": "Farmer view",
        "description": (
            "Use farm-focused language for the Karnataka agriculture tools."
        ),
    },
    {
        "value": "public",
        "label": "Public view",
        "description": (
            "Use general language to explore the agriculture workspace."
        ),
    },
)
EXPERIENCE_LABELS = {
    option["value"]: option["label"] for option in EXPERIENCE_OPTIONS
}
SUPPORTED_LANGUAGES = {"en", "kn"}
KANNADA_TRANSLATIONS = {
    "Dashboard": "ಡ್ಯಾಶ್‌ಬೋರ್ಡ್",
    "Yield Prediction": "ಇಳುವರಿ ಮುನ್ಸೂಚನೆ",
    "Crop Yield Prediction": "ಬೆಳೆ ಇಳುವರಿ ಮುನ್ಸೂಚನೆ",
    "Crop Recommendation": "ಬೆಳೆ ಶಿಫಾರಸು",
    "Soil Analysis": "ಮಣ್ಣಿನ ವಿಶ್ಲೇಷಣೆ",
    "Disease Detection": "ರೋಗ ಪತ್ತೆ",
    "Weather & Market Prices": "ಹವಾಮಾನ ಮತ್ತು ಮಾರುಕಟ್ಟೆ ಬೆಲೆಗಳು",
    "AI Agriculture Assistant": "AI ಕೃಷಿ ಸಹಾಯಕ",
    "Crop Calendar": "ಬೆಳೆ ಕ್ಯಾಲೆಂಡರ್",
    "My History": "ನನ್ನ ಇತಿಹಾಸ",
    "Settings": "ಸೆಟ್ಟಿಂಗ್‌ಗಳು",
    "AI agriculture assistant": "AI ಕೃಷಿ ಸಹಾಯಕ",
    "WORKSPACE": "ಕಾರ್ಯಕ್ಷೇತ್ರ",
    "PERSONAL": "ವೈಯಕ್ತಿಕ",
    "Guest profile · Karnataka focus": "ಅತಿಥಿ ಪ್ರೊಫೈಲ್ · ಕರ್ನಾಟಕ",
    "Karnataka focus": "ಕರ್ನಾಟಕ ಕೇಂದ್ರಿತ",
    "Good morning, grower": "ನಮಸ್ಕಾರ, ಕೃಷಿಕರೇ",
    "Your farm workspace": "ನಿಮ್ಮ ಕೃಷಿ ಕಾರ್ಯಕ್ಷೇತ್ರ",
    "FARMER AGRICULTURE WORKSPACE": "ರೈತರ ಕೃಷಿ ಕಾರ್ಯಕ್ಷೇತ್ರ",
    "SMART AGRICULTURE WORKSPACE": "ಸ್ಮಾರ್ಟ್ ಕೃಷಿ ಕಾರ್ಯಕ್ಷೇತ್ರ",
    "Your agriculture at a glance": "ನಿಮ್ಮ ಕೃಷಿಯ ಸಂಕ್ಷಿಪ್ತ ನೋಟ",
    "Saved activity for this browser, plus the current status of connected tools.": "ಈ ಬ್ರೌಸರ್‌ನಲ್ಲಿ ಉಳಿಸಿದ ಚಟುವಟಿಕೆಗಳು ಮತ್ತು ಸಂಪರ್ಕಿತ ಸಾಧನಗಳ ಪ್ರಸ್ತುತ ಸ್ಥಿತಿ.",
    "Total yield predictions": "ಒಟ್ಟು ಇಳುವರಿ ಮುನ್ಸೂಚನೆಗಳು",
    "Crop recommendations": "ಬೆಳೆ ಶಿಫಾರಸುಗಳು",
    "Soil health reports": "ಮಣ್ಣಿನ ಆರೋಗ್ಯ ವರದಿಗಳು",
    "Disease detection activities": "ರೋಗ ಪತ್ತೆ ಚಟುವಟಿಕೆಗಳು",
    "Current weather status": "ಪ್ರಸ್ತುತ ಹವಾಮಾನ ಸ್ಥಿತಿ",
    "Your Karnataka location": "ನಿಮ್ಮ ಕರ್ನಾಟಕದ ಸ್ಥಳ",
    "Save a district and optional taluk for weather queries. Provider results are checked to match Karnataka.": "ಹವಾಮಾನ ವಿಚಾರಣೆಗಾಗಿ ಜಿಲ್ಲೆ ಮತ್ತು ಐಚ್ಛಿಕ ತಾಲೂಕನ್ನು ಉಳಿಸಿ. ಸೇವಾ ಫಲಿತಾಂಶಗಳು ಕರ್ನಾಟಕಕ್ಕೆ ಹೊಂದಿಕೆಯಾಗುತ್ತವೆಯೇ ಎಂದು ಪರಿಶೀಲಿಸಲಾಗುತ್ತದೆ.",
    "State": "ರಾಜ್ಯ",
    "District": "ಜಿಲ್ಲೆ",
    "Taluk (optional)": "ತಾಲೂಕು (ಐಚ್ಛಿಕ)",
    "Save location": "ಸ್ಥಳವನ್ನು ಉಳಿಸಿ",
    "Agriculture tools": "ಕೃಷಿ ಸಾಧನಗಳು",
    "Choose a workspace. Unconfigured services are clearly marked.": "ಕಾರ್ಯಕ್ಷೇತ್ರವನ್ನು ಆಯ್ಕೆಮಾಡಿ. ಸಂಪರ್ಕಿಸದ ಸೇವೆಗಳನ್ನು ಸ್ಪಷ್ಟವಾಗಿ ಗುರುತಿಸಲಾಗಿದೆ.",
    "Choose your experience": "ನಿಮ್ಮ ಅನುಭವವನ್ನು ಆಯ್ಕೆಮಾಡಿ",
    "Choose the workspace experience and language used in this browser. Preferences are stored with this browser profile.": "ಈ ಬ್ರೌಸರ್‌ನಲ್ಲಿ ಬಳಸುವ ಕಾರ್ಯಕ್ಷೇತ್ರದ ಅನುಭವ ಮತ್ತು ಭಾಷೆಯನ್ನು ಆಯ್ಕೆಮಾಡಿ. ಆದ್ಯತೆಗಳು ಈ ಬ್ರೌಸರ್ ಪ್ರೊಫೈಲ್‌ನಲ್ಲಿ ಉಳಿಯುತ್ತವೆ.",
    "Both views show the same verified tools and limitations.": "ಎರಡೂ ವೀಕ್ಷಣೆಗಳಲ್ಲಿ ಪರಿಶೀಲಿತ ಸಾಧನಗಳು ಮತ್ತು ಮಿತಿಗಳು ಒಂದೇ ಆಗಿರುತ್ತವೆ.",
    "Farmer view": "ರೈತರ ವೀಕ್ಷಣೆ",
    "Public view": "ಸಾರ್ವಜನಿಕ ವೀಕ್ಷಣೆ",
    "Use farm-focused language for the Karnataka agriculture tools.": "ಕರ್ನಾಟಕದ ಕೃಷಿ ಸಾಧನಗಳಿಗಾಗಿ ರೈತಕೇಂದ್ರಿತ ಭಾಷೆಯನ್ನು ಬಳಸಿ.",
    "Use general language to explore the agriculture workspace.": "ಕೃಷಿ ಕಾರ್ಯಕ್ಷೇತ್ರವನ್ನು ಅನ್ವೇಷಿಸಲು ಸಾಮಾನ್ಯ ಭಾಷೆಯನ್ನು ಬಳಸಿ.",
    "Language": "ಭಾಷೆ",
    "English": "ಇಂಗ್ಲಿಷ್",
    "Kannada": "ಕನ್ನಡ",
    "Save preference": "ಆದ್ಯತೆಯನ್ನು ಉಳಿಸಿ",
    "Current focus region": "ಪ್ರಸ್ತುತ ಗಮನದ ಪ್ರದೇಶ",
    "District-level personalization is not configured in this preview.": "ಈ ಪೂರ್ವವೀಕ್ಷಣೆಯಲ್ಲಿ ಜಿಲ್ಲಾಮಟ್ಟದ ವೈಯಕ್ತೀಕರಣವನ್ನು ಹೊಂದಿಸಿಲ್ಲ.",
    "This saves only the selected experience and language for this browser; it does not create an account or collect farm details.": "ಇದು ಈ ಬ್ರೌಸರ್‌ಗಾಗಿ ಆಯ್ದ ಅನುಭವ ಮತ್ತು ಭಾಷೆಯನ್ನು ಮಾತ್ರ ಉಳಿಸುತ್ತದೆ; ಖಾತೆ ಸೃಷ್ಟಿಸುವುದಿಲ್ಲ ಅಥವಾ ಕೃಷಿ ವಿವರಗಳನ್ನು ಸಂಗ್ರಹಿಸುವುದಿಲ್ಲ.",
    "Your preference was saved to this browser.": "ನಿಮ್ಮ ಆದ್ಯತೆಯನ್ನು ಈ ಬ್ರೌಸರ್‌ನಲ್ಲಿ ಉಳಿಸಲಾಗಿದೆ.",
    "Your account preference was saved.": "ನಿಮ್ಮ ಖಾತೆಯ ಆದ್ಯತೆಯನ್ನು ಉಳಿಸಲಾಗಿದೆ.",
    "Saved activity for this account, plus the current status of connected tools.": "ಈ ಖಾತೆಯ ಉಳಿಸಿದ ಚಟುವಟಿಕೆಗಳು ಮತ್ತು ಸಂಪರ್ಕಿತ ಸಾಧನಗಳ ಪ್ರಸ್ತುತ ಸ್ಥಿತಿ.",
    "Saved activity for this browser, plus the current status of connected tools.": "ಈ ಬ್ರೌಸರ್‌ನ ಉಳಿಸಿದ ಚಟುವಟಿಕೆಗಳು ಮತ್ತು ಸಂಪರ್ಕಿತ ಸಾಧನಗಳ ಪ್ರಸ್ತುತ ಸ್ಥಿತಿ.",
    "Saved predictions, planner actions, and successful weather lookups for your account.": "ನಿಮ್ಮ ಖಾತೆಯ ಉಳಿಸಿದ ಮುನ್ಸೂಚನೆಗಳು, ಯೋಜಕ ಚಟುವಟಿಕೆಗಳು ಮತ್ತು ಯಶಸ್ವಿ ಹವಾಮಾನ ವಿಚಾರಣೆಗಳು.",
    "Saved predictions, planner actions, and successful weather lookups for this browser.": "ಈ ಬ್ರೌಸರ್‌ನ ಉಳಿಸಿದ ಮುನ್ಸೂಚನೆಗಳು, ಯೋಜಕ ಚಟುವಟಿಕೆಗಳು ಮತ್ತು ಯಶಸ್ವಿ ಹವಾಮಾನ ವಿಚಾರಣೆಗಳು.",
    "No saved yield predictions, crop-calendar activities, or successful weather lookups are recorded for your account yet.": "ನಿಮ್ಮ ಖಾತೆಯಲ್ಲಿ ಇನ್ನೂ ಇಳುವರಿ ಮುನ್ಸೂಚನೆಗಳು, ಬೆಳೆ ಕ್ಯಾಲೆಂಡರ್ ಚಟುವಟಿಕೆಗಳು ಅಥವಾ ಯಶಸ್ವಿ ಹವಾಮಾನ ವಿಚಾರಣೆಗಳು ದಾಖಲಾಗಿಲ್ಲ.",
    "No saved yield predictions, crop-calendar activities, or successful weather lookups are recorded for this browser yet.": "ಈ ಬ್ರೌಸರ್‌ನಲ್ಲಿ ಇನ್ನೂ ಇಳುವರಿ ಮುನ್ಸೂಚನೆಗಳು, ಬೆಳೆ ಕ್ಯಾಲೆಂಡರ್ ಚಟುವಟಿಕೆಗಳು ಅಥವಾ ಯಶಸ್ವಿ ಹವಾಮಾನ ವಿಚಾರಣೆಗಳು ದಾಖಲಾಗಿಲ್ಲ.",
    "Successful weather lookups are stored with your account's activity. Disease image previews and observation notes are not saved to the server.": "ಯಶಸ್ವಿ ಹವಾಮಾನ ವಿಚಾರಣೆಗಳು ನಿಮ್ಮ ಖಾತೆಯ ಚಟುವಟಿಕೆಗಳಲ್ಲಿ ಉಳಿಯುತ್ತವೆ. ರೋಗದ ಚಿತ್ರ ಪೂರ್ವವೀಕ್ಷಣೆಗಳು ಮತ್ತು ವೀಕ್ಷಣಾ ಟಿಪ್ಪಣಿಗಳು ಸರ್ವರ್‌ನಲ್ಲಿ ಉಳಿಯುವುದಿಲ್ಲ.",
    "Successful weather lookups are stored with this browser's activity. Disease image previews and observation notes are not saved to the server.": "ಯಶಸ್ವಿ ಹವಾಮಾನ ವಿಚಾರಣೆಗಳು ಈ ಬ್ರೌಸರ್‌ನ ಚಟುವಟಿಕೆಗಳಲ್ಲಿ ಉಳಿಯುತ್ತವೆ. ರೋಗದ ಚಿತ್ರ ಪೂರ್ವವೀಕ್ಷಣೆಗಳು ಮತ್ತು ವೀಕ್ಷಣಾ ಟಿಪ್ಪಣಿಗಳು ಸರ್ವರ್‌ನಲ್ಲಿ ಉಳಿಯುವುದಿಲ್ಲ.",
    "Saved estimates from both yield models": "ಎರಡೂ ಇಳುವರಿ ಮಾದರಿಗಳ ಉಳಿಸಿದ ಅಂದಾಜುಗಳು",
    "Saved estimates for your account": "ನಿಮ್ಮ ಖಾತೆಯ ಉಳಿಸಿದ ಅಂದಾಜುಗಳು",
    "Saved estimates for this browser": "ಈ ಬ್ರೌಸರ್‌ನ ಉಳಿಸಿದ ಅಂದಾಜುಗಳು",
    "ACCOUNT-SCOPED HISTORY": "ಖಾತೆ-ಆಧಾರಿತ ಇತಿಹಾಸ",
    "BROWSER-SCOPED HISTORY": "ಬ್ರೌಸರ್-ಆಧಾರಿತ ಇತಿಹಾಸ",
    "Successful estimates saved to your account. Guest history stays in this browser.": "ಯಶಸ್ವಿ ಅಂದಾಜುಗಳು ನಿಮ್ಮ ಖಾತೆಯಲ್ಲಿ ಉಳಿಯುತ್ತವೆ. ಅತಿಥಿ ಇತಿಹಾಸ ಈ ಬ್ರೌಸರ್‌ನಲ್ಲೇ ಇರುತ್ತದೆ.",
    "Successful estimates saved to this browser.": "ಯಶಸ್ವಿ ಅಂದಾಜುಗಳು ಈ ಬ್ರೌಸರ್‌ನಲ್ಲಿ ಉಳಿಯುತ್ತವೆ.",
    "Newest first · up to 100 entries · timestamps shown in UTC": "ಹೊಸದರಿಂದ ಹಳೆಯದಕ್ಕೆ · ಗರಿಷ್ಠ 100 ದಾಖಲೆಗಳು · ಸಮಯ UTCಯಲ್ಲಿ",
    "Saved (UTC)": "ಉಳಿಸಿದ ಸಮಯ (UTC)",
    "Crop and area": "ಬೆಳೆ ಮತ್ತು ಪ್ರದೇಶ",
    "Inputs": "ಇನ್‌ಪುಟ್‌ಗಳು",
    "Estimate": "ಅಂದಾಜು",
    "Report": "ವರದಿ",
    "Download PDF": "PDF ಡೌನ್‌ಲೋಡ್ ಮಾಡಿ",
    "Apply filters": "ಫಿಲ್ಟರ್ ಅನ್ವಯಿಸಿ",
    "No saved predictions yet": "ಇನ್ನೂ ಯಾವುದೇ ಮುನ್ಸೂಚನೆಗಳನ್ನು ಉಳಿಸಿಲ್ಲ",
    "Enter a valid activity date.": "ಮಾನ್ಯ ಚಟುವಟಿಕೆ ದಿನಾಂಕವನ್ನು ನಮೂದಿಸಿ.",
    "Choose a date between 1900 and 2100.": "1900 ಮತ್ತು 2100ರ ನಡುವೆ ದಿನಾಂಕವನ್ನು ಆಯ್ಕೆಮಾಡಿ.",
    "Enter a crop name using 1 to 80 characters.": "1ರಿಂದ 80 ಅಕ್ಷರಗಳ ಬೆಳೆ ಹೆಸರನ್ನು ನಮೂದಿಸಿ.",
    "Choose an activity from the list.": "ಪಟ್ಟಿಯಿಂದ ಚಟುವಟಿಕೆಯನ್ನು ಆಯ್ಕೆಮಾಡಿ.",
    "Notes must be 500 characters or fewer.": "ಟಿಪ್ಪಣಿಗಳು 500 ಅಕ್ಷರಗಳಿಗಿಂತ ಹೆಚ್ಚು ಇರಬಾರದು.",
    "Your activity could not be saved. Please try again.": "ನಿಮ್ಮ ಚಟುವಟಿಕೆಯನ್ನು ಉಳಿಸಲಾಗಲಿಲ್ಲ. ಮತ್ತೆ ಪ್ರಯತ್ನಿಸಿ.",
    "Farm activity saved.": "ಕೃಷಿ ಚಟುವಟಿಕೆಯನ್ನು ಉಳಿಸಲಾಗಿದೆ.",
    "Farm activity removed.": "ಕೃಷಿ ಚಟುವಟಿಕೆಯನ್ನು ತೆಗೆದುಹಾಕಲಾಗಿದೆ.",
    "Required field": "ಅಗತ್ಯ ಕ್ಷೇತ್ರ",
    "Country or region": "ದೇಶ ಅಥವಾ ಪ್ರದೇಶ",
    "Choose a supported area": "ಬೆಂಬಲಿತ ಪ್ರದೇಶವನ್ನು ಆಯ್ಕೆಮಾಡಿ",
    "Choose a supported crop": "ಬೆಂಬಲಿತ ಬೆಳೆಯನ್ನು ಆಯ್ಕೆಮಾಡಿ",
    "Annual rainfall (mm)": "ವಾರ್ಷಿಕ ಮಳೆ (ಮಿಮೀ)",
    "Pesticides used (tonnes)": "ಬಳಸಿದ ಕೀಟನಾಶಕ (ಟನ್)",
    "Average temperature (°C)": "ಸರಾಸರಿ ತಾಪಮಾನ (°C)",
    "Year must be a whole number.": "ವರ್ಷವು ಪೂರ್ಣ ಸಂಖ್ಯೆಯಾಗಿರಬೇಕು.",
    "Choose a supported country or region and crop from the lists.": "ಪಟ್ಟಿಗಳಿಂದ ಬೆಂಬಲಿತ ದೇಶ/ಪ್ರದೇಶ ಮತ್ತು ಬೆಳೆಯನ್ನು ಆಯ್ಕೆಮಾಡಿ.",
    "Enter a year.": "ವರ್ಷವನ್ನು ನಮೂದಿಸಿ.",
    "Choose a supported country or crop.": "ಬೆಂಬಲಿತ ದೇಶ ಅಥವಾ ಬೆಳೆಯನ್ನು ಆಯ್ಕೆಮಾಡಿ.",
    "No official FAOSTAT yield observations are available for that country and crop combination.": "ಆ ದೇಶ ಮತ್ತು ಬೆಳೆಯ ಸಂಯೋಜನೆಗೆ ಅಧಿಕೃತ FAOSTAT ಇಳುವರಿ ದಾಖಲೆಗಳಿಲ್ಲ.",
    "The estimate succeeded, but it could not be saved to your history. Please try again later.": "ಅಂದಾಜು ಯಶಸ್ವಿಯಾಯಿತು, ಆದರೆ ಇತಿಹಾಸಕ್ಕೆ ಉಳಿಸಲಾಗಲಿಲ್ಲ. ನಂತರ ಮತ್ತೆ ಪ್ರಯತ್ನಿಸಿ.",
    "Choose either the Farmer view or the Public view.": "ರೈತರ ವೀಕ್ಷಣೆ ಅಥವಾ ಸಾರ್ವಜನಿಕ ವೀಕ್ಷಣೆಯನ್ನು ಆಯ್ಕೆಮಾಡಿ.",
    "Choose English or Kannada.": "ಇಂಗ್ಲಿಷ್ ಅಥವಾ ಕನ್ನಡವನ್ನು ಆಯ್ಕೆಮಾಡಿ.",
    "Your saved preferences could not be loaded.": "ನಿಮ್ಮ ಉಳಿಸಿದ ಆದ್ಯತೆಗಳನ್ನು ಲೋಡ್ ಮಾಡಲು ಸಾಧ್ಯವಾಗಲಿಲ್ಲ.",
    "Your language preference could not be saved.": "ನಿಮ್ಮ ಭಾಷಾ ಆದ್ಯತೆಯನ್ನು ಉಳಿಸಲು ಸಾಧ್ಯವಾಗಲಿಲ್ಲ.",
    "LOCAL PREFERENCE · NO ACCOUNT REQUIRED": "ಸ್ಥಳೀಯ ಆದ್ಯತೆ · ಖಾತೆಯ ಅಗತ್ಯವಿಲ್ಲ",
    "Common navigation, dashboard headings and settings are available in Kannada. Some detailed guidance remains in English.": "ಮುಖ್ಯ ನ್ಯಾವಿಗೇಷನ್, ಡ್ಯಾಶ್‌ಬೋರ್ಡ್ ಶೀರ್ಷಿಕೆಗಳು ಮತ್ತು ಸೆಟ್ಟಿಂಗ್‌ಗಳು ಕನ್ನಡದಲ್ಲಿ ಲಭ್ಯವಿವೆ. ಕೆಲವು ವಿವರವಾದ ಮಾರ್ಗದರ್ಶನ ಇಂಗ್ಲಿಷ್‌ನಲ್ಲಿರುತ್ತದೆ.",
    "Current weather": "ಪ್ರಸ್ತುತ ಹವಾಮಾನ",
    "Mandi prices": "ಮಾರುಕಟ್ಟೆ ಬೆಲೆಗಳು",
    "Fetch live weather": "ನೇರ ಹವಾಮಾನ ಪಡೆಯಿರಿ",
    "Fetch mandi prices": "ಮಾರುಕಟ್ಟೆ ಬೆಲೆ ಪಡೆಯಿರಿ",
    "Prediction History": "ಮುನ್ಸೂಚನೆ ಇತಿಹಾಸ",
    "Your recent yield estimates": "ನಿಮ್ಮ ಇತ್ತೀಚಿನ ಇಳುವರಿ ಅಂದಾಜುಗಳು",
    "Choose a prediction model": "ಮುನ್ಸೂಚನೆ ಮಾದರಿಯನ್ನು ಆಯ್ಕೆಮಾಡಿ",
    "Updated historical yield model": "ನವೀಕರಿಸಿದ ಐತಿಹಾಸಿಕ ಇಳುವರಿ ಮಾದರಿ",
    "Original climate-input model": "ಮೂಲ ಹವಾಮಾನ-ಆಧಾರಿತ ಮಾದರಿ",
    "Estimate historical yield": "ಐತಿಹಾಸಿಕ ಇಳುವರಿಯನ್ನು ಅಂದಾಜಿಸಿ",
    "Estimate yield": "ಇಳುವರಿಯನ್ನು ಅಂದಾಜಿಸಿ",
    "Model Performance": "ಮಾದರಿಯ ಕಾರ್ಯಕ್ಷಮತೆ",
    "Geographic validation": "ಭೌಗೋಳಿಕ ಮೌಲ್ಯಮಾಪನ",
    "Time-based validation": "ಸಮಯ ಆಧಾರಿತ ಮೌಲ್ಯಮಾಪನ",
    "Six climate and crop inputs": "ಆರು ಹವಾಮಾನ ಮತ್ತು ಬೆಳೆ ಮಾಹಿತಿಗಳು",
    "Recent Activity": "ಇತ್ತೀಚಿನ ಚಟುವಟಿಕೆಗಳು",
    "Saved predictions, planner actions, and successful weather lookups for this browser.": "ಈ ಬ್ರೌಸರ್‌ನ ಉಳಿಸಿದ ಮುನ್ಸೂಚನೆಗಳು, ಯೋಜಕ ಚಟುವಟಿಕೆಗಳು ಮತ್ತು ಯಶಸ್ವಿ ಹವಾಮಾನ ವಿಚಾರಣೆಗಳು.",
    "View prediction history": "ಮುನ್ಸೂಚನೆ ಇತಿಹಾಸ ವೀಕ್ಷಿಸಿ",
    "Original Climate Model Coverage": "ಮೂಲ ಹವಾಮಾನ ಮಾದರಿಯ ವ್ಯಾಪ್ತಿ",
    "FAOSTAT Historical Model Coverage": "FAOSTAT ಐತಿಹಾಸಿಕ ಮಾದರಿಯ ವ್ಯಾಪ್ತಿ",
    "Active model:": "ಸಕ್ರಿಯ ಮಾದರಿ:",
    "Training records": "ತರಬೇತಿ ದಾಖಲೆಗಳು",
    "Crop categories": "ಬೆಳೆ ವರ್ಗಗಳು",
    "Year range": "ವರ್ಷಗಳ ವ್ಯಾಪ್ತಿ",
    "Calendar activity saved": "ಕ್ಯಾಲೆಂಡರ್ ಚಟುವಟಿಕೆಯನ್ನು ಉಳಿಸಲಾಗಿದೆ",
    "Weather lookup fetched": "ಹವಾಮಾನ ವಿಚಾರಣೆ ಯಶಸ್ವಿಯಾಗಿದೆ",
    "FAOSTAT yield estimate saved": "FAOSTAT ಇಳುವರಿ ಅಂದಾಜು ಉಳಿಸಲಾಗಿದೆ",
    "Climate-model yield estimate saved": "ಹವಾಮಾನ ಮಾದರಿಯ ಇಳುವರಿ ಅಂದಾಜು ಉಳಿಸಲಾಗಿದೆ",
    "Successful weather lookups are stored with this browser's activity. Disease image previews and observation notes are not saved to the server.": "ಯಶಸ್ವಿ ಹವಾಮಾನ ವಿಚಾರಣೆಗಳು ಈ ಬ್ರೌಸರ್‌ನ ಚಟುವಟಿಕೆಗಳಲ್ಲಿ ಉಳಿಯುತ್ತವೆ. ರೋಗದ ಚಿತ್ರ ಪೂರ್ವವೀಕ್ಷಣೆಗಳು ಮತ್ತು ವೀಕ್ಷಣಾ ಟಿಪ್ಪಣಿಗಳನ್ನು ಸರ್ವರ್‌ನಲ್ಲಿ ಉಳಿಸುವುದಿಲ್ಲ.",
    "No saved yield predictions, crop-calendar activities, or successful weather lookups are recorded for this browser yet.": "ಈ ಬ್ರೌಸರ್‌ಗೆ ಇನ್ನೂ ಇಳುವರಿ ಮುನ್ಸೂಚನೆಗಳು, ಬೆಳೆ ಕ್ಯಾಲೆಂಡರ್ ಚಟುವಟಿಕೆಗಳು ಅಥವಾ ಯಶಸ್ವಿ ಹವಾಮಾನ ವಿಚಾರಣೆಗಳು ದಾಖಲಾಗಿಲ್ಲ.",
    "No weather checks yet": "ಇನ್ನೂ ಹವಾಮಾನ ಪರಿಶೀಲನೆಗಳಿಲ್ಲ",
    "Farmer account": "ರೈತರ ಖಾತೆ",
    "Public guest · Karnataka focus": "ಸಾರ್ವಜನಿಕ ಅತಿಥಿ · ಕರ್ನಾಟಕ ಕೇಂದ್ರಿತ",
    "SmartAgri workspace": "SmartAgri ಕಾರ್ಯಕ್ಷೇತ್ರ",
    "Save language": "ಭಾಷೆ ಉಳಿಸಿ",
    "Sign in": "ಸೈನ್ ಇನ್",
    "Sign out": "ಸೈನ್ ಔಟ್",
    "Register": "ನೋಂದಣಿ",
    "Farmer registration": "ರೈತರ ನೋಂದಣಿ",
    "My Account": "ನನ್ನ ಖಾತೆ",
    "Email address": "ಇಮೇಲ್ ವಿಳಾಸ",
    "Password": "ಪಾಸ್‌ವರ್ಡ್",
    "Confirm password": "ಪಾಸ್‌ವರ್ಡ್ ದೃಢೀಕರಿಸಿ",
    "Use 8 to 128 characters.": "8 ರಿಂದ 128 ಅಕ್ಷರಗಳನ್ನು ಬಳಸಿ.",
    "Create farmer account": "ರೈತರ ಖಾತೆ ರಚಿಸಿ",
    "Already have an account?": "ಈಗಾಗಲೇ ಖಾತೆಯಿದೆಯೇ?",
    "Need a farmer account?": "ರೈತರ ಖಾತೆ ಬೇಕೇ?",
    "FARMER ACCOUNT": "ರೈತರ ಖಾತೆ",
    "PRIVATE ACCOUNT ACCESS": "ಖಾಸಗಿ ಖಾತೆ ಪ್ರವೇಶ",
    "Create a farmer account to keep your history and preferences private across devices.": "ನಿಮ್ಮ ಇತಿಹಾಸ ಮತ್ತು ಆದ್ಯತೆಗಳನ್ನು ವಿವಿಧ ಸಾಧನಗಳಲ್ಲಿ ಖಾಸಗಿಯಾಗಿ ಇರಿಸಲು ರೈತರ ಖಾತೆ ರಚಿಸಿ.",
    "Sign in to view your account-owned predictions, activity, and saved preferences.": "ನಿಮ್ಮ ಖಾತೆಯ ಮುನ್ಸೂಚನೆಗಳು, ಚಟುವಟಿಕೆಗಳು ಮತ್ತು ಉಳಿಸಿದ ಆದ್ಯತೆಗಳನ್ನು ನೋಡಲು ಸೈನ್ ಇನ್ ಮಾಡಿ.",
    "Public browsing remains available without an account.": "ಖಾತೆಯಿಲ್ಲದೆಯೂ ಸಾರ್ವಜನಿಕವಾಗಿ ವೀಕ್ಷಿಸಬಹುದು.",
    "Your password is stored as a secure hash.": "ನಿಮ್ಮ ಪಾಸ್‌ವರ್ಡ್ ಸುರಕ್ಷಿತ ಹ್ಯಾಶ್ ರೂಪದಲ್ಲಿ ಸಂಗ್ರಹಿಸಲಾಗುತ್ತದೆ.",
    "Role": "ಪಾತ್ರ",
    "Farmer": "ರೈತ",
    "Not set": "ಹೊಂದಿಸಲಾಗಿಲ್ಲ",
    "Manage preferences": "ಆದ್ಯತೆಗಳನ್ನು ನಿರ್ವಹಿಸಿ",
    "Search crop or location": "ಬೆಳೆ ಅಥವಾ ಸ್ಥಳ ಹುಡುಕಿ",
    "Model": "ಮಾದರಿ",
    "All models": "ಎಲ್ಲಾ ಮಾದರಿಗಳು",
    "Original Climate Model": "ಮೂಲ ಹವಾಮಾನ ಮಾದರಿ",
    "Year": "ವರ್ಷ",
    "Clear": "ತೆರವುಗೊಳಿಸಿ",
    "Enter a valid email address.": "ಮಾನ್ಯ ಇಮೇಲ್ ವಿಳಾಸವನ್ನು ನಮೂದಿಸಿ.",
    "Use a password between 8 and 128 characters.": "8 ರಿಂದ 128 ಅಕ್ಷರಗಳ ಪಾಸ್‌ವರ್ಡ್ ಬಳಸಿ.",
    "The password confirmation does not match.": "ಪಾಸ್‌ವರ್ಡ್ ದೃಢೀಕರಣ ಹೊಂದಿಕೆಯಾಗುತ್ತಿಲ್ಲ.",
    "An account with that email already exists.": "ಈ ಇಮೇಲ್ ವಿಳಾಸದ ಖಾತೆ ಈಗಾಗಲೇ ಇದೆ.",
    "Email or password is incorrect.": "ಇಮೇಲ್ ಅಥವಾ ಪಾಸ್‌ವರ್ಡ್ ತಪ್ಪಾಗಿದೆ.",
    "Your farmer account was created. You can now sign in.": "ನಿಮ್ಮ ರೈತರ ಖಾತೆ ಸೃಷ್ಟಿಸಲಾಗಿದೆ. ಈಗ ಸೈನ್ ಇನ್ ಮಾಡಬಹುದು.",
    "You are signed in.": "ನೀವು ಸೈನ್ ಇನ್ ಆಗಿದ್ದೀರಿ.",
    "You are signed out.": "ನೀವು ಸೈನ್ ಔಟ್ ಆಗಿದ್ದೀರಿ.",
    "Sign in to view your account.": "ನಿಮ್ಮ ಖಾತೆಯನ್ನು ನೋಡಲು ಸೈನ್ ಇನ್ ಮಾಡಿ.",
    "Choose Karnataka as the state.": "ರಾಜ್ಯವಾಗಿ ಕರ್ನಾಟಕವನ್ನು ಆಯ್ಕೆಮಾಡಿ.",
    "Enter a district name up to 80 characters.": "80 ಅಕ್ಷರಗಳೊಳಗಿನ ಜಿಲ್ಲೆಯ ಹೆಸರನ್ನು ನಮೂದಿಸಿ.",
    "Taluk names must be 80 characters or fewer.": "ತಾಲೂಕಿನ ಹೆಸರು 80 ಅಕ್ಷರಗಳಿಗಿಂತ ಹೆಚ್ಚು ಇರಬಾರದು.",
    "Your Karnataka location was saved.": "ನಿಮ್ಮ ಕರ್ನಾಟಕದ ಸ್ಥಳವನ್ನು ಉಳಿಸಲಾಗಿದೆ.",
    "Your Karnataka location could not be saved.": "ನಿಮ್ಮ ಕರ್ನಾಟಕದ ಸ್ಥಳವನ್ನು ಉಳಿಸಲಾಗಲಿಲ್ಲ.",
    "Farm-focused tools for Karnataka, with unavailable forecasts and diagnoses clearly identified.": "ಲಭ್ಯವಿಲ್ಲದ ಮುನ್ಸೂಚನೆಗಳು ಮತ್ತು ರೋಗ ಪತ್ತೆ ಸ್ಪಷ್ಟವಾಗಿ ಗುರುತಿಸಲಾದ ಕರ್ನಾಟಕದ ರೈತಕೇಂದ್ರಿತ ಸಾಧನಗಳು.",
    "Agriculture tools for more informed decisions, starting with Karnataka.": "ಕರ್ನಾಟಕದಿಂದ ಆರಂಭಿಸಿ ಉತ್ತಮ ನಿರ್ಧಾರಗಳಿಗೆ ಸಹಾಯ ಮಾಡುವ ಕೃಷಿ ಸಾಧನಗಳು.",
    "Demo modules labelled": "ಡೆಮೊ ಘಟಕಗಳನ್ನು ಗುರುತಿಸಲಾಗಿದೆ",
    "Yield estimates may be less reliable in unfamiliar regions": "ಪರಿಚಯವಿಲ್ಲದ ಪ್ರದೇಶಗಳ ಇಳುವರಿ ಅಂದಾಜುಗಳು ಕಡಿಮೆ ವಿಶ್ವಾಸಾರ್ಹವಾಗಿರಬಹುದು",
    "The original model learned from the countries and regions in its training data. Results for unfamiliar regions may be less reliable, and neither model has been validated for Karnataka districts. Treat predictions as estimates, not guarantees.": "ಮೂಲ ಮಾದರಿ ತನ್ನ ತರಬೇತಿ ಡೇಟಾದ ದೇಶಗಳು ಮತ್ತು ಪ್ರದೇಶಗಳಿಂದ ಕಲಿತಿದೆ. ಪರಿಚಯವಿಲ್ಲದ ಪ್ರದೇಶಗಳ ಫಲಿತಾಂಶಗಳು ಕಡಿಮೆ ವಿಶ್ವಾಸಾರ್ಹವಾಗಿರಬಹುದು; ಕರ್ನಾಟಕ ಜಿಲ್ಲೆಗಳಿಗಾಗಿ ಯಾವುದೇ ಮಾದರಿಯನ್ನು ದೃಢೀಕರಿಸಿಲ್ಲ. ಮುನ್ಸೂಚನೆಗಳನ್ನು ಅಂದಾಜುಗಳೆಂದು ಪರಿಗಣಿಸಿ, ಖಾತರಿಯೆಂದು ಅಲ್ಲ.",
    "No ranking model; no recommendations are generated.": "ಶ್ರೇಯಾಂಕ ಮಾದರಿ ಇಲ್ಲ; ಶಿಫಾರಸುಗಳನ್ನು ರಚಿಸಲಾಗುವುದಿಲ್ಲ.",
    "Browse crop guides": "ಬೆಳೆ ಮಾರ್ಗದರ್ಶಿಗಳನ್ನು ವೀಕ್ಷಿಸಿ",
    "Saved account reports · soil-test interpretation is not configured.": "ಖಾತೆಯಲ್ಲಿ ಉಳಿಸಿದ ವರದಿಗಳು · ಮಣ್ಣಿನ ಪರೀಕ್ಷೆಯ ವಿಶ್ಲೇಷಣೆ ಹೊಂದಿಸಲಾಗಿಲ್ಲ.",
    "Open soil guide": "ಮಣ್ಣಿನ ಮಾರ್ಗದರ್ಶಿ ತೆರೆಯಿರಿ",
    "No diagnosis is produced. Image previews and notes stay local to your browser.": "ಯಾವುದೇ ರೋಗನಿರ್ಣಯ ರಚಿಸಲಾಗುವುದಿಲ್ಲ. ಚಿತ್ರ ಪೂರ್ವವೀಕ್ಷಣೆಗಳು ಮತ್ತು ಟಿಪ್ಪಣಿಗಳು ನಿಮ್ಮ ಬ್ರೌಸರ್‌ನಲ್ಲೇ ಇರುತ್ತವೆ.",
    "Open disease tool": "ರೋಗ ಪತ್ತೆ ಸಾಧನ ತೆರೆಯಿರಿ",
    "Check weather": "ಹವಾಮಾನ ಪರಿಶೀಲಿಸಿ",
    "Activity is unavailable because saved records could not be loaded.": "ಉಳಿಸಿದ ದಾಖಲೆಗಳನ್ನು ಲೋಡ್ ಮಾಡಲು ಸಾಧ್ಯವಾಗದ ಕಾರಣ ಚಟುವಟಿಕೆ ಲಭ್ಯವಿಲ್ಲ.",
    "Add a farm activity": "ಕೃಷಿ ಚಟುವಟಿಕೆ ಸೇರಿಸಿ",
    "Crop": "ಬೆಳೆ",
    "Activity": "ಚಟುವಟಿಕೆ",
    "Choose an activity": "ಚಟುವಟಿಕೆಯನ್ನು ಆಯ್ಕೆಮಾಡಿ",
    "Your planned date": "ನೀವು ಯೋಜಿಸಿದ ದಿನಾಂಕ",
    "Notes": "ಟಿಪ್ಪಣಿಗಳು",
    "optional": "ಐಚ್ಛಿಕ",
    "Save activity": "ಚಟುವಟಿಕೆಯನ್ನು ಉಳಿಸಿ",
    "Previous month": "ಹಿಂದಿನ ತಿಂಗಳು",
    "Next month": "ಮುಂದಿನ ತಿಂಗಳು",
    "Remove": "ತೆಗೆದುಹಾಕಿ",
    "No activities are planned for this month yet. Add one using the form.": "ಈ ತಿಂಗಳಿಗೆ ಇನ್ನೂ ಚಟುವಟಿಕೆಗಳನ್ನು ಯೋಜಿಸಿಲ್ಲ. ಫಾರ್ಮ್ ಬಳಸಿ ಒಂದನ್ನು ಸೇರಿಸಿ.",
    "Your saved location could not be loaded.": "ನಿಮ್ಮ ಉಳಿಸಿದ ಸ್ಥಳವನ್ನು ಲೋಡ್ ಮಾಡಲು ಸಾಧ್ಯವಾಗಲಿಲ್ಲ.",
    "Saved prediction and planner activity could not be loaded.": "ಉಳಿಸಿದ ಮುನ್ಸೂಚನೆ ಮತ್ತು ಯೋಜಕ ಚಟುವಟಿಕೆಗಳನ್ನು ಲೋಡ್ ಮಾಡಲು ಸಾಧ್ಯವಾಗಲಿಲ್ಲ.",
    "Saved records for your account only.": "ನಿಮ್ಮ ಖಾತೆಯ ಉಳಿಸಿದ ದಾಖಲೆಗಳು ಮಾತ್ರ.",
    "Saved records for this browser only.": "ಈ ಬ್ರೌಸರ್‌ನ ಉಳಿಸಿದ ದಾಖಲೆಗಳು ಮಾತ್ರ.",
}

KARNATAKA_DISTRICTS = (
    "Bagalkot",
    "Ballari",
    "Belagavi",
    "Bengaluru Rural",
    "Bengaluru Urban",
    "Bidar",
    "Chamarajanagar",
    "Chikkaballapur",
    "Chikkamagaluru",
    "Chitradurga",
    "Dakshina Kannada",
    "Davanagere",
    "Dharwad",
    "Gadag",
    "Hassan",
    "Haveri",
    "Kalaburagi",
    "Kodagu",
    "Kolar",
    "Koppal",
    "Mandya",
    "Mysuru",
    "Raichur",
    "Ramanagara",
    "Shivamogga",
    "Tumakuru",
    "Udupi",
    "Uttara Kannada",
    "Vijayapura",
    "Vijayanagara",
    "Yadgir",
)

NUMERIC_FIELDS = {
    "Year": "Year",
    "average_rain_fall_mm_per_year": "Average annual rainfall",
    "pesticides_tonnes": "Pesticides used",
    "avg_temp": "Average temperature",
}
NUMERIC_BOUNDS = {
    "Year": (1990, 2013),
    "average_rain_fall_mm_per_year": (51, 3240),
    "pesticides_tonnes": (0.04, 367778),
    "avg_temp": (1.3, 30.65),
}
CALENDAR_ACTIVITIES = (
    "Land preparation",
    "Sowing or nursery",
    "Transplanting",
    "Irrigation",
    "Field inspection",
    "Weeding",
    "Soil or nutrient task",
    "Pest or disease monitoring",
    "Harvest",
    "Other",
)


def _predictor():
    return current_app.extensions["yield_predictor"]


def _faostat_predictor():
    return current_app.extensions["faostat_yield_predictor"]


def _browser_id():
    browser_id = session.get("history_browser_id")
    if browser_id is None:
        browser_id = secrets.token_urlsafe(32)
        session["history_browser_id"] = browser_id
    session.permanent = True
    return browser_id


def _render_yield(**context):
    context.setdefault("form_values", {})
    context.setdefault("prediction", None)
    context.setdefault("selected_model", "original")
    faostat_predictor = _faostat_predictor()
    context.setdefault(
        "faostat_form_values",
        {"Year": str(faostat_predictor.max_year), "Area": "India", "Item": ""},
    )
    context.setdefault("faostat_prediction", None)
    return render_template(
        "yield_prediction.html",
        page_title="Yield Prediction",
        active_page="yield-prediction",
        areas=_predictor().areas,
        crops=_predictor().crops,
        faostat_areas=faostat_predictor.areas,
        faostat_crops=faostat_predictor.crops,
        faostat_crops_by_area={
            area: sorted(
                crop
                for supported_area, crop in faostat_predictor.combinations
                if supported_area == area
            )
            for area in faostat_predictor.areas
        },
        faostat_min_year=faostat_predictor.min_year,
        faostat_max_year=faostat_predictor.max_year,
        model_performance=current_app.extensions[
            "dashboard_dataset_info"
        ]["performance"],
        **context,
    )


def _match_category(value, categories):
    normalized = value.strip().casefold()
    return next(
        (category for category in categories if category.casefold() == normalized),
        None,
    )


def _current_experience():
    experience = session.get("user_experience", "public")
    return experience if experience in EXPERIENCE_LABELS else "public"


def _current_user_id():
    user = getattr(g, "current_user", None)
    return user["id"] if user is not None else None


def _csrf_token():
    token = session.get("_csrf_token")
    if token is None:
        token = secrets.token_urlsafe(32)
        session["_csrf_token"] = token
    return token


def _validate_csrf_token():
    expected = session.get("_csrf_token")
    supplied = request.form.get("csrf_token", "")
    if not expected or not supplied or not hmac.compare_digest(expected, supplied):
        abort(400, description="The form expired. Reload the page and try again.")


def _login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if getattr(g, "current_user", None) is None:
            flash("Sign in to view your account.", "error")
            return redirect(url_for("main.login"))
        return view(*args, **kwargs)

    return wrapped


def _render_auth_page(template, page_title, **context):
    return render_template(
        template,
        page_title=page_title,
        active_page="account",
        **context,
    )


def _calendar_month(values):
    today = date.today()
    try:
        year = int(values.get("year", today.year))
        month = int(values.get("month", today.month))
    except (TypeError, ValueError):
        abort(400, description="Choose a valid calendar month.")
    if not 1900 <= year <= 2100 or not 1 <= month <= 12:
        abort(400, description="Choose a valid calendar month.")
    return year, month


def _render_crop_calendar(year, month, form_values=None, error=None, status=200):
    calendar_weeks = Calendar(firstweekday=0).monthdatescalendar(year, month)
    start_date = calendar_weeks[0][0].isoformat()
    end_date = calendar_weeks[-1][-1].isoformat()
    try:
        tasks = list_calendar_tasks(
            _browser_id(),
            start_date,
            end_date,
            user_id=_current_user_id(),
        )
    except SQLAlchemyError:
        current_app.logger.exception("Failed to load crop calendar tasks")
        error = "Your calendar could not be loaded. Please try again."
        status = 500
        tasks = []

    tasks_by_date = {}
    for task in tasks:
        tasks_by_date.setdefault(task["activity_date"], []).append(task)
    weeks = [
        [
            {
                "date": day,
                "in_month": day.month == month,
                "tasks": tasks_by_date.get(day.isoformat(), []),
            }
            for day in week
        ]
        for week in calendar_weeks
    ]
    return (
        render_template(
            "crop_calendar.html",
            page_title="Crop Calendar",
            active_page="crop-calendar",
            year=year,
            month=month,
            month_label=date(year, month, 1).strftime("%B %Y"),
            crop_references=CROP_PRACTICE_REFERENCES,
            source_index=UAS_RAICHUR_PRACTICES_INDEX,
            previous_month=(
                (year - 1, 12) if month == 1 else (year, month - 1)
            ),
            next_month=(
                (year + 1, 1) if month == 12 else (year, month + 1)
            ),
            weeks=weeks,
            tasks=tasks,
            activities=CALENDAR_ACTIVITIES,
            today=date.today().isoformat(),
            form_values=form_values or {},
            error=error,
        ),
        status,
    )


@main.before_app_request
def load_current_user():
    g.current_user = None
    raw_user_id = session.get("user_id")
    if raw_user_id is None:
        return
    try:
        user_id = int(raw_user_id)
    except (TypeError, ValueError):
        session.pop("user_id", None)
        return
    try:
        g.current_user = get_user(user_id)
    except SQLAlchemyError:
        current_app.logger.exception("Failed to load authenticated user")
        abort(503, description="Account data is temporarily unavailable.")
    if g.current_user is None:
        session.pop("user_id", None)


@main.app_context_processor
def inject_user_experience():
    experience = _current_experience()
    try:
        profile = get_browser_profile(
            _browser_id(),
            user_id=_current_user_id(),
        )
        language = profile.get("language", "en")
    except SQLAlchemyError:
        current_app.logger.exception("Failed to load saved language")
        language = "en"
    if language not in SUPPORTED_LANGUAGES:
        language = "en"

    def translate(message):
        if language != "kn":
            return message
        translated = KANNADA_TRANSLATIONS.get(message)
        if translated is not None:
            return translated

        missing_fields = re.fullmatch(r"Complete all fields: (.+)\.", message)
        if missing_fields:
            fields = ", ".join(
                KANNADA_TRANSLATIONS.get(field, field)
                for field in missing_fields.group(1).split(", ")
            )
            return f"ಎಲ್ಲಾ ಕ್ಷೇತ್ರಗಳನ್ನು ಭರ್ತಿ ಮಾಡಿ: {fields}."

        numeric_error = re.fullmatch(r"(.+) must be a valid number\.", message)
        if numeric_error:
            field = KANNADA_TRANSLATIONS.get(
                numeric_error.group(1),
                numeric_error.group(1),
            )
            return f"{field} ಸರಿಯಾದ ಸಂಖ್ಯೆಯಾಗಿರಬೇಕು."

        finite_error = re.fullmatch(r"(.+) must be a finite number\.", message)
        if finite_error:
            field = KANNADA_TRANSLATIONS.get(
                finite_error.group(1),
                finite_error.group(1),
            )
            return f"{field} ಸೀಮಿತ ಸಂಖ್ಯೆಯಾಗಿರಬೇಕು."

        range_error = re.fullmatch(
            r"(.+) must be between (.+) and (.+), the model's training range\.",
            message,
        )
        if range_error:
            field = KANNADA_TRANSLATIONS.get(range_error.group(1), range_error.group(1))
            return (
                f"ಮಾದರಿಯ ತರಬೇತಿ ವ್ಯಾಪ್ತಿಯಲ್ಲಿ {field} "
                f"{range_error.group(2)} ಮತ್ತು {range_error.group(3)} ನಡುವೆ ಇರಬೇಕು."
            )

        faostat_year_error = re.fullmatch(
            r"Choose a year from (\d+) to (\d+); that is the official data range\.",
            message,
        )
        if faostat_year_error:
            return (
                f"ಅಧಿಕೃತ ಡೇಟಾ ವ್ಯಾಪ್ತಿಯ ವರ್ಷವನ್ನು ಆಯ್ಕೆಮಾಡಿ: "
                f"{faostat_year_error.group(1)} ರಿಂದ {faostat_year_error.group(2)}."
            )
        return message

    return {
        "user_experience": experience,
        "experience_label": EXPERIENCE_LABELS[experience],
        "language": language,
        "current_user": getattr(g, "current_user", None),
        "user_role": (
            g.current_user["role"]
            if getattr(g, "current_user", None) is not None
            else "public"
        ),
        "csrf_token": _csrf_token,
        "t": translate,
    }


@main.get("/")
def dashboard():
    browser_id = _browser_id()
    dashboard_error = None
    profile_error = None
    try:
        dashboard_data = get_dashboard_data(
            browser_id,
            user_id=_current_user_id(),
        )
    except SQLAlchemyError:
        current_app.logger.exception("Failed to load dashboard activity")
        dashboard_data = None
        dashboard_error = (
            "Saved prediction and planner activity could not be loaded."
        )
    try:
        profile = get_browser_profile(
            browser_id,
            user_id=_current_user_id(),
        )
    except SQLAlchemyError:
        current_app.logger.exception("Failed to load browser profile")
        profile = {
            "state": "Karnataka",
            "district": "",
            "taluk": "",
            "language": "en",
        }
        profile_error = "Your saved location could not be loaded."

    weather_status = get_integration_status("weather")
    if weather_status is None:
        raise RuntimeError("A dashboard integration status is not configured.")

    return render_template(
        "index.html",
        page_title="Dashboard",
        active_page="dashboard",
        dashboard_data=dashboard_data,
        dashboard_error=dashboard_error,
        dataset_info=current_app.extensions["dashboard_dataset_info"],
        weather_status=weather_status,
        profile=profile,
        profile_error=profile_error,
        karnataka_districts=KARNATAKA_DISTRICTS,
        market_api_configured=bool(
            current_app.config.get("DATA_GOV_API_KEY", "").strip()
        ),
    )


@main.route("/register", methods=["GET", "POST"])
def register():
    if getattr(g, "current_user", None) is not None:
        return redirect(url_for("main.account"))
    error = None
    email = ""
    if request.method == "POST":
        _validate_csrf_token()
        email = request.form.get("email", "").strip().casefold()
        password = request.form.get("password", "")
        password_confirmation = request.form.get("password_confirmation", "")

        if (
            len(email) > 254
            or re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email) is None
        ):
            error = "Enter a valid email address."
        elif len(password) < 8 or len(password) > 128:
            error = "Use a password between 8 and 128 characters."
        elif password != password_confirmation:
            error = "The password confirmation does not match."
        else:
            try:
                create_user(
                    email,
                    generate_password_hash(password, method="scrypt"),
                    role="farmer",
                )
            except IntegrityError:
                error = "An account with that email already exists."
            except SQLAlchemyError:
                current_app.logger.exception("Failed to register farmer account")
                abort(503, description="Registration is temporarily unavailable.")
            else:
                flash("Your farmer account was created. You can now sign in.", "success")
                return redirect(url_for("main.login"))

    return _render_auth_page(
        "auth.html",
        "Farmer registration",
        mode="register",
        email=email,
        error=error,
    )


@main.route("/login", methods=["GET", "POST"])
def login():
    if getattr(g, "current_user", None) is not None:
        return redirect(url_for("main.account"))
    error = None
    email = ""
    if request.method == "POST":
        _validate_csrf_token()
        email = request.form.get("email", "").strip().casefold()
        password = request.form.get("password", "")
        try:
            user = get_auth_user_by_email(email) if len(email) <= 254 else None
        except SQLAlchemyError:
            current_app.logger.exception("Failed to look up login account")
            abort(503, description="Sign-in is temporarily unavailable.")

        password_matches = (
            user is not None
            and len(password) <= 128
            and check_password_hash(user["password_hash"], password)
        )
        if not password_matches:
            error = "Email or password is incorrect."
        else:
            browser_id = session.get("history_browser_id")
            session.clear()
            if browser_id is not None:
                session["history_browser_id"] = browser_id
            session["user_id"] = user["id"]
            session["user_experience"] = (
                "farmer" if user["role"] == "farmer" else "public"
            )
            session["_csrf_token"] = secrets.token_urlsafe(32)
            session.permanent = True
            flash("You are signed in.", "success")
            return redirect(url_for("main.dashboard"))

    return _render_auth_page(
        "auth.html",
        "Sign in",
        mode="login",
        email=email,
        error=error,
    )


@main.post("/logout")
def logout():
    _validate_csrf_token()
    browser_id = session.get("history_browser_id")
    session.clear()
    if browser_id is not None:
        session["history_browser_id"] = browser_id
    flash("You are signed out.", "success")
    return redirect(url_for("main.dashboard"))


@main.get("/account")
@_login_required
def account():
    try:
        profile = get_browser_profile(
            _browser_id(),
            user_id=_current_user_id(),
        )
    except SQLAlchemyError:
        current_app.logger.exception("Failed to load account preferences")
        abort(503, description="Account preferences are temporarily unavailable.")
    return render_template(
        "account.html",
        page_title="My Account",
        active_page="account",
        user=g.current_user,
        profile=profile,
    )


@main.post("/language")
def change_language():
    _validate_csrf_token()
    language = request.form.get("language", "").strip().casefold()
    if language not in SUPPORTED_LANGUAGES:
        abort(400, description="Choose English or Kannada.")
    try:
        save_browser_language(
            _browser_id(),
            language,
            user_id=_current_user_id(),
        )
    except SQLAlchemyError:
        current_app.logger.exception("Failed to save language preference")
        abort(503, description="Your language preference could not be saved.")
    return redirect(url_for("main.dashboard"))


@main.post("/location")
def save_location():
    _validate_csrf_token()
    state = request.form.get("state", "").strip()
    district = request.form.get("district", "").strip()
    taluk = request.form.get("taluk", "").strip()
    if state != "Karnataka":
        flash("Choose Karnataka as the state.", "error")
        return redirect(url_for("main.dashboard"))
    if district not in KARNATAKA_DISTRICTS:
        flash("Choose a Karnataka district from the list.", "error")
        return redirect(url_for("main.dashboard"))
    if len(taluk) > 80:
        flash("Taluk names must be 80 characters or fewer.", "error")
        return redirect(url_for("main.dashboard"))
    try:
        save_browser_location(
            _browser_id(),
            state,
            district,
            taluk,
            user_id=_current_user_id(),
        )
    except SQLAlchemyError:
        current_app.logger.exception("Failed to save Karnataka location")
        abort(503, description="Your location could not be saved.")
    flash("Your Karnataka location was saved.", "success")
    return redirect(url_for("main.dashboard"))


@main.get("/yield-prediction")
def yield_prediction():
    return _render_yield()


@main.route("/crop-recommendation", methods=["GET", "POST"])
def crop_recommendation():
    ranking = None
    form_values = {}
    error = None
    status_code = 200

    if request.method == "POST":
        _validate_csrf_token()
        form_values = request.form.to_dict()
        required_fields = (
            "Year",
            "average_rain_fall_mm_per_year",
            "pesticides_tonnes",
            "avg_temp",
            "Area",
        )
        missing = [field for field in required_fields if not form_values.get(field, "").strip()]
        if missing:
            error = "Complete all required fields."
            status_code = 400
        else:
            try:
                values = {
                    "Year": int(form_values["Year"]),
                    "average_rain_fall_mm_per_year": float(
                        form_values["average_rain_fall_mm_per_year"]
                    ),
                    "pesticides_tonnes": float(form_values["pesticides_tonnes"]),
                    "avg_temp": float(form_values["avg_temp"]),
                    "Area": _match_category(
                        form_values["Area"],
                        _predictor().areas,
                    ),
                }
                if values["Area"] is None:
                    raise ValueError("unsupported-area")
                if not 1990 <= values["Year"] <= 2013:
                    raise ValueError("year")
                for field in (
                    "average_rain_fall_mm_per_year",
                    "pesticides_tonnes",
                    "avg_temp",
                ):
                    if not math.isfinite(values[field]):
                        raise ValueError(field)
            except (TypeError, ValueError):
                error = "Enter valid values and choose a supported country or region."
                status_code = 400
            else:
                try:
                    ranking = []
                    for crop in _predictor().crops:
                        prediction_values = {**values, "Item": crop}
                        estimate = _predictor().predict(prediction_values)
                        ranking.append(
                            {
                                "crop": crop,
                                "yield_hg_per_ha": estimate,
                                "yield_tonnes_per_ha": estimate / 10000,
                            }
                        )
                    ranking.sort(
                        key=lambda item: item["yield_hg_per_ha"],
                        reverse=True,
                    )
                    ranking = ranking[:10]
                except (ValueError, RuntimeError):
                    current_app.logger.exception("Crop ranking prediction failed")
                    error = "The yield-ranking model could not process these inputs."
                    status_code = 500

    crop_key = request.args.get("crop", "").strip().casefold()
    references = {item["key"]: item for item in CROP_PRACTICE_REFERENCES}
    source = references.get(crop_key)
    if crop_key and source is None:
        error = "Choose a crop from the official reference list."
        status_code = 400

    return (
        render_template(
            "crop_recommendation.html",
            page_title="Crop Recommendation",
            active_page="crop-recommendation",
            references=CROP_PRACTICE_REFERENCES,
            source=source,
            source_index=UAS_RAICHUR_PRACTICES_INDEX,
            areas=_predictor().areas,
            form_values=form_values,
            ranking=ranking,
            error=error,
        ),
        status_code,
    )


def _soil_status(name, value):
    if name == "ph":
        status = "Acidic" if value < 6.5 else "Alkaline" if value > 7.5 else "Near neutral"
    elif name == "ec_ds_per_m":
        status = "High screening range" if value > 2 else "Low salinity screening range"
    elif name == "nitrogen_kg_per_ha":
        status = "Low" if value < 280 else "High" if value >= 560 else "Medium"
    elif name == "phosphorus_kg_per_ha":
        status = "Low" if value < 10 else "High" if value >= 24 else "Medium"
    elif name == "potassium_kg_per_ha":
        status = "Low" if value < 110 else "High" if value >= 280 else "Medium"
    elif name == "organic_carbon_percent":
        status = "Low" if value < 0.5 else "High" if value >= 0.75 else "Medium"
    else:
        status = "Not classified"
    return {"name": name, "value": value, "status": status}




@main.route("/predict", methods=["GET", "POST"])
def predict():
    if request.method == "GET":
        return _render_yield()

    form_values = request.form.to_dict()
    missing_fields = [
        label
        for field, label in NUMERIC_FIELDS.items()
        if not form_values.get(field, "").strip()
    ]
    if not form_values.get("Area", "").strip():
        missing_fields.append("Country or region")
    if not form_values.get("Item", "").strip():
        missing_fields.append("Crop")
    if missing_fields:
        return _render_yield(
            error="Complete all fields: " + ", ".join(missing_fields) + ".",
            form_values=form_values,
        ), 400

    numeric_values = {}
    for field, label in NUMERIC_FIELDS.items():
        try:
            value = float(form_values[field])
        except ValueError:
            return _render_yield(
                error=f"{label} must be a valid number.",
                form_values=form_values,
            ), 400
        if not math.isfinite(value):
            return _render_yield(
                error=f"{label} must be a finite number.",
                form_values=form_values,
            ), 400
        if field == "Year" and not value.is_integer():
            return _render_yield(
                error="Year must be a whole number.",
                form_values=form_values,
            ), 400
        minimum, maximum = NUMERIC_BOUNDS[field]
        if value < minimum or value > maximum:
            return _render_yield(
                error=(
                    f"{label} must be between {minimum:g} and {maximum:g}, "
                    "the model's training range."
                ),
                form_values=form_values,
            ), 400
        numeric_values[field] = value

    area = _match_category(form_values.get("Area", ""), _predictor().areas)
    crop = _match_category(form_values.get("Item", ""), _predictor().crops)
    if area is None or crop is None:
        form_values["Area"] = area or ""
        form_values["Item"] = crop or ""
        return _render_yield(
            error="Choose a supported country or region and crop from the lists.",
            form_values=form_values,
        ), 400

    form_values["Area"] = area
    form_values["Item"] = crop
    prediction = _predictor().predict(
        {
            **numeric_values,
            "Area": area,
            "Item": crop,
        }
    )
    try:
        original_record_id = save_prediction(
            _browser_id(),
            {
                **numeric_values,
                "Area": area,
                "Item": crop,
            },
            prediction,
            user_id=_current_user_id(),
        )
    except SQLAlchemyError:
        current_app.logger.exception("Failed to save yield prediction history")
        return _render_yield(
            prediction=prediction,
            form_values=form_values,
            selected_model="original",
            history_warning=(
                "The estimate succeeded, but it could not be saved to your "
                "history. Please try again later."
            ),
        )
    return _render_yield(
        prediction=prediction,
        form_values=form_values,
        selected_model="original",
        original_record_id=original_record_id,
    )


@main.post("/faostat-predict")
def faostat_predict():
    form_values = request.form.to_dict()
    if not form_values.get("Year", "").strip():
        return _render_yield(
            faostat_error="Enter a year.",
            selected_model="faostat",
            faostat_form_values=form_values,
        ), 400
    try:
        year = int(form_values["Year"])
    except ValueError:
        return _render_yield(
            faostat_error="Year must be a whole number.",
            selected_model="faostat",
            faostat_form_values=form_values,
        ), 400

    predictor = _faostat_predictor()
    if year < predictor.min_year or year > predictor.max_year:
        return _render_yield(
            faostat_error=(
                f"Choose a year from {predictor.min_year} to "
                f"{predictor.max_year}; that is the official data range."
            ),
            selected_model="faostat",
            faostat_form_values=form_values,
        ), 400

    area = _match_category(form_values.get("Area", ""), predictor.areas)
    crop = _match_category(form_values.get("Item", ""), predictor.crops)
    if area is None or crop is None:
        return _render_yield(
            faostat_error="Choose a supported country or crop.",
            selected_model="faostat",
            faostat_form_values=form_values,
        ), 400
    if not predictor.supports(area, crop):
        return _render_yield(
            faostat_error=(
                "No official FAOSTAT yield observations are available for "
                "that country and crop combination."
            ),
            selected_model="faostat",
            faostat_form_values=form_values,
        ), 400

    form_values.update({"Year": str(year), "Area": area, "Item": crop})
    prediction = predictor.predict(year, area, crop)
    try:
        faostat_record_id = save_faostat_prediction(
            _browser_id(),
            year,
            area,
            crop,
            prediction,
            user_id=_current_user_id(),
        )
    except SQLAlchemyError:
        current_app.logger.exception("Failed to save FAOSTAT yield history")
        return _render_yield(
            faostat_prediction=prediction,
            selected_model="faostat",
            faostat_form_values=form_values,
            faostat_history_warning=(
                "The estimate succeeded, but it could not be saved to your "
                "history. Please try again later."
            ),
        )
    return _render_yield(
        faostat_prediction=prediction,
        selected_model="faostat",
        faostat_form_values=form_values,
        faostat_record_id=faostat_record_id,
    )


@main.get("/history")
def history():
    search = request.args.get("q", "").strip()
    model_filter = request.args.get("model", "all").strip().casefold()
    year_text = request.args.get("year", "").strip()
    year = None
    if len(search) > 80:
        abort(400, description="Search text must be 80 characters or fewer.")
    if model_filter not in {"all", "original", "faostat"}:
        abort(400, description="Choose a supported prediction model.")
    if year_text:
        try:
            year = int(year_text)
        except ValueError:
            abort(400, description="Enter a valid year.")
        if not 1900 <= year <= 2100:
            abort(400, description="Choose a year between 1900 and 2100.")
    try:
        user_id = _current_user_id()
        predictions = (
            list_predictions(
                _browser_id(),
                user_id=user_id,
                search=search or None,
                year=year,
            )
            if model_filter in {"all", "original"}
            else []
        )
        faostat_predictions = (
            list_faostat_predictions(
                _browser_id(),
                user_id=user_id,
                search=search or None,
                year=year,
            )
            if model_filter in {"all", "faostat"}
            else []
        )
    except SQLAlchemyError:
        current_app.logger.exception("Failed to load yield prediction history")
        return (
            render_template(
                "history.html",
                page_title="My History",
                active_page="history",
                predictions=(),
                history_scope=(
                    "your account"
                    if _current_user_id() is not None
                    else "this browser"
                ),
                search_query=search,
                year_filter=year_text,
                model_filter=model_filter,
                history_error=(
                    "Your history could not be loaded. Please try again later."
                ),
            ),
            503,
        )
    for prediction in predictions:
        prediction["model"] = prediction["model_name"]
        prediction["report_model"] = "original"
    for prediction in faostat_predictions:
        prediction["model"] = prediction["model_name"]
        prediction["report_model"] = "faostat"
    predictions.extend(faostat_predictions)
    predictions.sort(key=lambda prediction: prediction["created_at"], reverse=True)
    predictions = predictions[:100]
    return render_template(
        "history.html",
        page_title="My History",
        active_page="history",
        predictions=predictions,
        history_scope=(
            "your account" if _current_user_id() is not None else "this browser"
        ),
        search_query=search,
        year_filter=year_text,
        model_filter=model_filter,
    )


@main.get("/prediction-reports/<model>/<int:record_id>.pdf")
def download_prediction_report(model, record_id):
    try:
        prediction = get_prediction(
            _browser_id(),
            model,
            record_id,
            user_id=_current_user_id(),
        )
    except SQLAlchemyError:
        current_app.logger.exception("Failed to load prediction report data")
        abort(503, description="Prediction report data is temporarily unavailable.")
    if prediction is None:
        abort(404)
    report_bytes = create_prediction_pdf(prediction)
    return send_file(
        BytesIO(report_bytes),
        mimetype="application/pdf",
        as_attachment=True,
        download_name=f"smartagri-{model}-prediction-{record_id}.pdf",
    )


@main.route("/crop-calendar", methods=["GET", "POST"])
def crop_calendar():
    if request.method == "GET":
        year, month = _calendar_month(request.args)
        return _render_crop_calendar(year, month)

    _validate_csrf_token()
    year, month = _calendar_month(request.form)
    form_values = {
        "activity_date": request.form.get("activity_date", "").strip(),
        "crop": request.form.get("crop", "").strip(),
        "activity": request.form.get("activity", "").strip(),
        "notes": request.form.get("notes", "").strip(),
    }
    error = None
    try:
        activity_date = date.fromisoformat(form_values["activity_date"])
    except ValueError:
        activity_date = None
        error = "Enter a valid activity date."
    if activity_date and not 1900 <= activity_date.year <= 2100:
        activity_date = None
        error = "Choose a date between 1900 and 2100."

    if not form_values["crop"] or len(form_values["crop"]) > 80:
        error = "Enter a crop name using 1 to 80 characters."
    elif form_values["activity"] not in CALENDAR_ACTIVITIES:
        error = "Choose an activity from the list."
    elif len(form_values["notes"]) > 500:
        error = "Notes must be 500 characters or fewer."

    if error:
        view_date = activity_date or date(year, month, 1)
        return _render_crop_calendar(
            view_date.year,
            view_date.month,
            form_values=form_values,
            error=error,
            status=400,
        )

    try:
        save_calendar_task(
            _browser_id(),
            activity_date.isoformat(),
            form_values["crop"],
            form_values["activity"],
            form_values["notes"],
            user_id=_current_user_id(),
        )
    except SQLAlchemyError:
        current_app.logger.exception("Failed to save crop calendar task")
        return _render_crop_calendar(
            activity_date.year,
            activity_date.month,
            form_values=form_values,
            error="Your activity could not be saved. Please try again.",
            status=500,
        )

    flash("Farm activity saved.", "success")
    return redirect(
        url_for(
            "main.crop_calendar",
            year=activity_date.year,
            month=activity_date.month,
        )
    )


@main.post("/crop-calendar/<int:task_id>/delete")
def delete_crop_calendar_task(task_id):
    _validate_csrf_token()
    year, month = _calendar_month(request.args)
    try:
        deleted = delete_calendar_task(
            _browser_id(),
            task_id,
            user_id=_current_user_id(),
        )
    except SQLAlchemyError:
        current_app.logger.exception("Failed to delete crop calendar task")
        return _render_crop_calendar(
            year,
            month,
            error="Your activity could not be removed. Please try again.",
            status=500,
        )
    if not deleted:
        abort(404)
    flash("Farm activity removed.", "success")
    return redirect(
        url_for("main.crop_calendar", year=year, month=month)
    )


@main.route("/settings", methods=["GET", "POST"])
def settings():
    if request.method == "POST":
        _validate_csrf_token()
    experience = _current_experience()
    notice = None
    error = None
    status_code = 200
    try:
        language = get_browser_profile(
            _browser_id(),
            user_id=_current_user_id(),
        ).get("language", "en")
    except SQLAlchemyError:
        current_app.logger.exception("Failed to load settings profile")
        language = "en"
        error = "Your saved preferences could not be loaded."
        status_code = 500

    if request.method == "POST" and status_code == 200:
        requested_experience = request.form.get("experience", "").strip().casefold()
        requested_language = request.form.get("language", "").strip().casefold()
        if requested_experience not in EXPERIENCE_LABELS:
            error = "Choose either the Farmer view or the Public view."
            status_code = 400
        elif requested_language not in SUPPORTED_LANGUAGES:
            error = "Choose English or Kannada."
            status_code = 400
        else:
            try:
                save_browser_language(
                    _browser_id(),
                    requested_language,
                    user_id=_current_user_id(),
                )
            except SQLAlchemyError:
                current_app.logger.exception("Failed to save browser language")
                error = "Your language preference could not be saved."
                status_code = 500
            else:
                experience = requested_experience
                language = requested_language
                session["user_experience"] = experience
                session.permanent = True
                notice = (
                    "Your account preference was saved."
                    if _current_user_id() is not None
                    else "Your preference was saved to this browser."
                )

    return (
        render_template(
            "settings.html",
            page_title="Settings",
            active_page="settings",
            experience=experience,
            experience_options=EXPERIENCE_OPTIONS,
            language=language if language in SUPPORTED_LANGUAGES else "en",
            preference_scope=(
                "your account"
                if _current_user_id() is not None
                else "this browser"
            ),
            notice=notice,
            error=error,
        ),
        status_code,
    )


@main.get("/api/v1/integrations/<slug>/status")
def integration_status_api(slug):
    status = get_integration_status(
        slug,
        current_app.config.get("DATA_GOV_API_KEY", ""),
    )
    if status is None:
        return jsonify({"error": "Unknown integration."}), 404
    return jsonify(status)


@main.get("/api/v1/weather")
def weather_api():
    legacy_location = request.args.get("location", "").strip()
    state = request.args.get("state", "").strip()
    district = request.args.get("district", "").strip()
    taluk = request.args.get("taluk", "").strip()
    if legacy_location:
        if state or district or taluk:
            return jsonify(
                {"error": "Use either the legacy location or the Karnataka fields."}
            ), 400
        state = "Karnataka"
        district = legacy_location
        location_query = legacy_location
    else:
        if state != "Karnataka":
            return jsonify({"error": "Choose Karnataka as the state."}), 400
        if district not in KARNATAKA_DISTRICTS:
            return jsonify(
                {"error": "Choose a Karnataka district from the supported list."}
            ), 400
        if len(taluk) > 80:
            return jsonify(
                {
                    "error": (
                        "Enter a district up to 80 characters and an optional "
                        "taluk up to 80 characters."
                    )
                }
            ), 400
        location_query = ", ".join(
            value for value in (taluk, district) if value
        )
    try:
        weather = get_current_weather(location_query)
    except WeatherLocationNotFound as error:
        return jsonify({"error": str(error)}), 404
    except WeatherProviderError as error:
        current_app.logger.warning("Weather provider request failed: %s", error)
        return jsonify({"error": str(error)}), 502
    try:
        user_id = _current_user_id()
        if user_id is None:
            save_weather_lookup(
                _browser_id(),
                state,
                district,
                taluk,
                weather,
            )
        else:
            save_weather_lookup(
                _browser_id(),
                state,
                district,
                taluk,
                weather,
                user_id=user_id,
            )
    except SQLAlchemyError:
        current_app.logger.exception("Failed to save weather lookup history")
        weather["history_warning"] = (
            "Live weather was returned but could not be saved to your activity."
        )
    return jsonify(weather)


@main.get("/api/v1/market-prices")
def market_prices_api():
    api_key = current_app.config.get("DATA_GOV_API_KEY", "").strip()
    if not api_key:
        return jsonify(
            {
                "error": (
                    "Market prices need a data.gov.in API key. "
                    "See INTEGRATIONS.md for setup."
                )
            }
        ), 503

    commodity = request.args.get("commodity", "").strip()
    district = request.args.get("district", "").strip()
    if not commodity or len(commodity) > 80 or len(district) > 80:
        return jsonify(
            {
                "error": (
                    "Enter a commodity name and an optional district; "
                    "each must be 80 characters or fewer."
                )
            }
        ), 400
    try:
        prices = get_market_prices(api_key, commodity, district)
    except ValueError as error:
        return jsonify({"error": str(error)}), 400
    except MarketProviderError as error:
        current_app.logger.warning(
            "Market-price provider request failed: %s",
            error,
        )
        return jsonify({"error": str(error)}), 502
    return jsonify(prices)


@main.route("/ai-assistant", methods=["GET", "POST"])
def ai_assistant():
    question = ""
    answer = None
    error = None
    if request.method == "POST":
        question = request.form.get("question", "").strip()
        if not question:
            error = "Enter a question to search the verified knowledge base."
        elif len(question) > 500:
            error = "Keep your question to 500 characters or fewer."
        else:
            answer = find_answer(question)

    return render_template(
        "ai_assistant.html",
        page_title="AI Agriculture Assistant",
        active_page="ai-assistant",
        question=question,
        answer=answer,
        error=error,
    )


@main.get("/<slug>")
def module_page(slug):
    page = MODULE_PAGES.get(slug)
    if page is None:
        abort(404)
    if slug == "weather-market":
        api_key = current_app.config.get("DATA_GOV_API_KEY", "")
        try:
            profile = get_browser_profile(
                _browser_id(),
                user_id=_current_user_id(),
            )
        except SQLAlchemyError:
            current_app.logger.exception("Failed to load saved weather location")
            return (
                "Your saved location could not be loaded. Please try again.",
                503,
            )
        return render_template(
            "weather_market.html",
            page_title=page["title"],
            active_page=page["active_page"],
            integrations=get_module_integrations(slug, api_key),
            market_api_configured=bool(api_key.strip()),
            profile=profile,
            karnataka_districts=KARNATAKA_DISTRICTS,
            crop_references=CROP_PRACTICE_REFERENCES,
        )
    return render_template(
        "module_status.html",
        page_title=page["title"],
        active_page=page["active_page"],
        module=page,
        integrations=get_module_integrations(
            slug,
            current_app.config.get("DATA_GOV_API_KEY", ""),
        ),
        source_index=None,
    )
