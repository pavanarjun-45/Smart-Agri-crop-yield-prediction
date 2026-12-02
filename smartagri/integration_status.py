from dataclasses import dataclass


@dataclass(frozen=True)
class IntegrationStatus:
    slug: str
    name: str
    state: str
    status: str
    status_kind: str
    available: bool
    message: str

    def to_dict(self) -> dict[str, str | bool]:
        return {
            "slug": self.slug,
            "name": self.name,
            "state": self.state,
            "status": self.status,
            "status_kind": self.status_kind,
            "available": self.available,
            "message": self.message,
        }


_INTEGRATIONS = {
    "weather": IntegrationStatus(
        slug="weather",
        name="Weather feed",
        state="ready_to_query",
        status="Ready to Query",
        status_kind="ready",
        available=True,
        message=(
            "Live weather queries use the public Open-Meteo API; provider "
            "availability is checked when a location is requested."
        ),
    ),
}

_MARKET_API_KEY_REQUIRED = IntegrationStatus(
    slug="market-prices",
    name="Market-price feed",
    state="api_key_required",
    status="API Key Required",
    status_kind="missing",
    available=False,
    message=(
        "Live prices use the data.gov.in AGMARKNET dataset. Configure "
        "SMARTAGRI_DATA_GOV_API_KEY in the server environment to enable queries."
    ),
)
_MARKET_CONFIGURED = IntegrationStatus(
    slug="market-prices",
    name="Market-price feed",
    state="configured",
    status="Configured",
    status_kind="ready",
    available=True,
    message=(
        "A data.gov.in API key is configured. Each request still depends on "
        "the provider being reachable and accepting that key."
    ),
)

_MODULE_INTEGRATIONS = {
    "weather-market": ("weather", "market-prices"),
}


def get_integration_status(
    slug: str,
    data_gov_api_key: str = "",
) -> dict[str, str | bool] | None:
    if slug == "market-prices":
        integration = (
            _MARKET_CONFIGURED if data_gov_api_key.strip()
            else _MARKET_API_KEY_REQUIRED
        )
        return integration.to_dict()
    integration = _INTEGRATIONS.get(slug)
    return integration.to_dict() if integration else None


def get_module_integrations(
    module_slug: str,
    data_gov_api_key: str = "",
) -> list[dict[str, str | bool]]:
    integrations = []
    for slug in _MODULE_INTEGRATIONS.get(module_slug, ()):
        integration = get_integration_status(slug, data_gov_api_key)
        if integration is not None:
            integrations.append(integration)
    return integrations
