from dataclasses import dataclass
from pathlib import Path
import pickle
from typing import Any, Mapping

import pandas as pd
import sklearn


EXPECTED_SKLEARN_VERSION = "1.5.1"
FEATURE_COLUMNS = (
    "Year",
    "average_rain_fall_mm_per_year",
    "pesticides_tonnes",
    "avg_temp",
    "Area",
    "Item",
)


def ensure_compatible_sklearn(version: str) -> None:
    if version != EXPECTED_SKLEARN_VERSION:
        raise RuntimeError(
            "The saved crop-yield artifacts require scikit-learn "
            f"{EXPECTED_SKLEARN_VERSION}; found {version}. "
            "Activate the documented .venv-smartagri environment."
        )


@dataclass(frozen=True)
class YieldPredictor:
    model: Any
    preprocessor: Any
    areas: tuple[str, ...]
    crops: tuple[str, ...]

    def predict(self, values: Mapping[str, float | str]) -> float:
        features = pd.DataFrame(
            [[values[column] for column in FEATURE_COLUMNS]],
            columns=FEATURE_COLUMNS,
        )
        transformed = self.preprocessor.transform(features)
        return float(self.model.predict(transformed)[0])


def load_yield_predictor(model_directory: Path) -> YieldPredictor:
    ensure_compatible_sklearn(sklearn.__version__)

    with (model_directory / "dtr.pkl").open("rb") as model_file:
        model = pickle.load(model_file)
    with (model_directory / "preprocessor.pkl").open("rb") as preprocessor_file:
        preprocessor = pickle.load(preprocessor_file)

    encoder = preprocessor.named_transformers_["OHE"]
    areas = tuple(str(category) for category in encoder.categories_[0])
    crops = tuple(str(category) for category in encoder.categories_[1])
    return YieldPredictor(model, preprocessor, areas, crops)
