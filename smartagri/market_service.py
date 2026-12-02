import json
from datetime import datetime, timezone
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen


RESOURCE_ID = "9ef84268-d588-465a-a308-a864a43d0070"
RESOURCE_URL = f"https://api.data.gov.in/resource/{RESOURCE_ID}"
REQUEST_TIMEOUT_SECONDS = 10


class MarketProviderError(Exception):
    pass


def _fetch_json(api_key, commodity, district):
    parameters = [
        ("api-key", api_key),
        ("format", "json"),
        ("limit", "100"),
        ("sort[arrival_date]", "desc"),
        ("filters[state]", "Karnataka"),
        ("filters[commodity]", commodity),
    ]
    if district:
        parameters.append(("filters[district]", district))
    request = Request(
        f"{RESOURCE_URL}?{urlencode(parameters)}",
        headers={"Accept": "application/json", "User-Agent": "SmartAgri/1.0"},
    )
    try:
        with urlopen(request, timeout=REQUEST_TIMEOUT_SECONDS) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except HTTPError as error:
        raise MarketProviderError(
            f"data.gov.in returned HTTP {error.code}; check the API key and provider access."
        ) from None
    except (URLError, TimeoutError, OSError, json.JSONDecodeError):
        raise MarketProviderError(
            "data.gov.in could not be reached or returned invalid data."
        ) from None
    if not isinstance(payload, dict) or not isinstance(payload.get("records"), list):
        raise MarketProviderError(
            "data.gov.in returned an unexpected market-price response."
        )
    return payload["records"]


def get_market_prices(api_key, commodity, district=""):
    api_key = api_key.strip()
    commodity = commodity.strip()
    district = district.strip()
    if not api_key:
        raise MarketProviderError("A data.gov.in API key is required.")
    if not commodity or len(commodity) > 80:
        raise ValueError("Enter a commodity name up to 80 characters.")
    if len(district) > 80:
        raise ValueError("District names must be 80 characters or fewer.")

    source_records = _fetch_json(api_key, commodity, district)
    fields = (
        "state",
        "district",
        "market",
        "commodity",
        "variety",
        "arrival_date",
        "min_price",
        "max_price",
        "modal_price",
    )
    records = [
        {
            field: str(record.get(field, "")).strip()
            if record.get(field) is not None
            else ""
            for field in fields
        }
        for record in source_records
        if isinstance(record, dict)
    ]
    return {
        "state": "Karnataka",
        "commodity": commodity,
        "district": district or None,
        "records": records,
        "record_count": len(records),
        "source": "data.gov.in · AGMARKNET",
        "source_url": "https://www.data.gov.in/",
        "retrieved_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }
