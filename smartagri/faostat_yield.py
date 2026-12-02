from __future__ import annotations

import argparse
from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
import pickle
from typing import Any
import zipfile

import numpy as np
import pandas as pd
import sklearn
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import RandomForestRegressor
from sklearn.linear_model import LinearRegression
from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import OneHotEncoder
from sklearn.tree import DecisionTreeRegressor

from .model_service import ensure_compatible_sklearn


FAOSTAT_SOURCE_URL = (
    "https://bulks-faostat.fao.org/production/"
    "Production_Crops_Livestock_E_All_Data_(Normalized).zip"
)
FAOSTAT_CSV_NAME = "Production_Crops_Livestock_E_All_Data_(Normalized).csv"
FEATURE_COLUMNS = ("Year", "Area", "Item")
TARGET_COLUMN = "hg/ha_yield"
MIN_YEAR = 1990
HOLDOUT_YEARS = 6
OFFICIAL_FLAG = "A"
YIELD_UNIT = "kg/ha"

FAOSTAT_CROP_ITEMS = {
    "Cassava": "Cassava, fresh",
    "Maize": "Maize (corn)",
    "Plantains and others": "Plantains and cooking bananas",
    "Potatoes": "Potatoes",
    "Rice, paddy": "Rice",
    "Sorghum": "Sorghum",
    "Soybeans": "Soya beans",
    "Sweet potatoes": "Sweet potatoes",
    "Wheat": "Wheat",
    "Yams": "Yams",
}
FAOSTAT_AREA_ALIASES = {
    "Netherlands": "Netherlands (Kingdom of the)",
    "Turkey": "T\u00fcrkiye",
    "United Kingdom": "United Kingdom of Great Britain and Northern Ireland",
}


@dataclass(frozen=True)
class FaostatYieldPredictor:
    model: Any
    areas: tuple[str, ...]
    crops: tuple[str, ...]
    combinations: frozenset[tuple[str, str]]
    min_year: int
    max_year: int

    def supports(self, area: str, crop: str) -> bool:
        return (area, crop) in self.combinations

    def predict(self, year: int, area: str, crop: str) -> float:
        features = pd.DataFrame(
            [{"Year": year, "Area": area, "Item": crop}],
            columns=FEATURE_COLUMNS,
        )
        return float(self.model.predict(features)[0])


def build_faostat_yield_dataset(
    raw: pd.DataFrame,
    supported_areas: tuple[str, ...] | list[str],
    supported_crops: tuple[str, ...] | list[str],
) -> pd.DataFrame:
    required = {"Area", "Item", "Element", "Year", "Unit", "Value", "Flag"}
    missing = required.difference(raw.columns)
    if missing:
        raise ValueError(
            "FAOSTAT data is missing columns: " + ", ".join(sorted(missing))
        )

    crop_items = {
        crop: FAOSTAT_CROP_ITEMS[crop]
        for crop in supported_crops
        if crop in FAOSTAT_CROP_ITEMS
    }
    if len(crop_items) != len(supported_crops):
        raise ValueError("The historical dataset has an unsupported crop label.")
    source_to_crop = {source: crop for crop, source in crop_items.items()}
    source_areas = set(raw["Area"].dropna().astype(str))
    area_map = {}
    for area in supported_areas:
        source_area = FAOSTAT_AREA_ALIASES.get(area, area)
        if source_area in source_areas:
            area_map[source_area] = area

    frame = raw.loc[
        raw["Element"].eq("Yield")
        & raw["Flag"].eq(OFFICIAL_FLAG)
        & raw["Unit"].eq(YIELD_UNIT)
        & raw["Item"].isin(source_to_crop)
        & raw["Area"].isin(area_map)
    ].copy()
    frame["Year"] = pd.to_numeric(frame["Year"], errors="coerce")
    frame["Value"] = pd.to_numeric(frame["Value"], errors="coerce")
    frame = frame.loc[frame["Year"].ge(MIN_YEAR)]
    frame = frame.loc[
        np.isfinite(frame["Year"])
        & np.isfinite(frame["Value"])
        & frame["Value"].gt(0)
    ].copy()
    if frame.empty:
        raise ValueError(
            "No official FAOSTAT yield records matched the supported areas "
            "and crops."
        )
    if not frame["Year"].mod(1).eq(0).all():
        raise ValueError("FAOSTAT yield records contain non-integer years.")

    frame["Year"] = frame["Year"].astype(int)
    frame["FAOSTAT_area"] = frame["Area"]
    frame["FAOSTAT_item"] = frame["Item"]
    frame["FAOSTAT_flag"] = frame["Flag"]
    frame["FAOSTAT_value_kg_ha"] = frame["Value"].astype(float)
    frame["Area"] = frame["Area"].map(area_map)
    frame["Item"] = frame["Item"].map(source_to_crop)
    frame[TARGET_COLUMN] = frame["FAOSTAT_value_kg_ha"] * 10

    columns = [
        "Area",
        "Item",
        "Year",
        TARGET_COLUMN,
        "FAOSTAT_area",
        "FAOSTAT_item",
        "FAOSTAT_flag",
        "FAOSTAT_value_kg_ha",
    ]
    result = frame.loc[:, columns].sort_values(
        ["Area", "Item", "Year"],
        kind="stable",
    )
    if result.duplicated(["Area", "Item", "Year"]).any():
        raise ValueError(
            "FAOSTAT contains duplicate official yields for an area, crop, "
            "and year."
        )
    return result.reset_index(drop=True)


def _pipeline(estimator):
    preprocessor = ColumnTransformer(
        transformers=[
            ("categories", OneHotEncoder(handle_unknown="ignore"), ["Area", "Item"]),
            ("year", "passthrough", ["Year"]),
        ]
    )
    return make_pipeline(preprocessor, estimator)


def evaluate_faostat_model(dataset: pd.DataFrame) -> dict[str, object]:
    frame = _validate_model_dataset(dataset)
    latest_year = int(frame["Year"].max())
    test_start_year = latest_year - HOLDOUT_YEARS + 1
    training = frame.loc[frame["Year"] < test_start_year]
    testing = frame.loc[frame["Year"] >= test_start_year]
    if training.empty or testing.empty:
        raise ValueError("Not enough years for a time-ordered validation split.")

    candidates = {
        "Linear Regression": LinearRegression(),
        "Decision Tree": DecisionTreeRegressor(
            min_samples_leaf=5,
            random_state=42,
        ),
        "Random Forest": RandomForestRegressor(
            n_estimators=200,
            min_samples_leaf=2,
            max_features=0.8,
            n_jobs=-1,
            random_state=42,
        ),
    }
    scores = []
    for name, estimator in candidates.items():
        model = _pipeline(estimator)
        model.fit(training.loc[:, FEATURE_COLUMNS], training[TARGET_COLUMN])
        predicted = model.predict(testing.loc[:, FEATURE_COLUMNS])
        scores.append(
            {
                "model": name,
                "mae_hg_ha": float(
                    mean_absolute_error(testing[TARGET_COLUMN], predicted)
                ),
                "rmse_hg_ha": float(
                    mean_squared_error(
                        testing[TARGET_COLUMN],
                        predicted,
                    )
                    ** 0.5
                ),
                "r2": float(r2_score(testing[TARGET_COLUMN], predicted)),
            }
        )

    return {
        "validation": "time-ordered holdout",
        "training_years": [
            int(training["Year"].min()),
            int(training["Year"].max()),
        ],
        "test_years": [
            int(testing["Year"].min()),
            int(testing["Year"].max()),
        ],
        "training_rows": int(len(training)),
        "test_rows": int(len(testing)),
        "scores": scores,
        "selected_model": "Random Forest",
    }


def _validate_model_dataset(dataset: pd.DataFrame) -> pd.DataFrame:
    required = {*FEATURE_COLUMNS, TARGET_COLUMN}
    missing = required.difference(dataset.columns)
    if missing:
        raise ValueError(
            "FAOSTAT model data is missing columns: "
            + ", ".join(sorted(missing))
        )
    frame = dataset.loc[:, FEATURE_COLUMNS + (TARGET_COLUMN,)].copy()
    frame["Year"] = pd.to_numeric(frame["Year"], errors="coerce")
    frame[TARGET_COLUMN] = pd.to_numeric(frame[TARGET_COLUMN], errors="coerce")
    if frame[["Year", TARGET_COLUMN]].isna().any().any():
        raise ValueError("FAOSTAT model data contains missing numeric values.")
    if not np.isfinite(frame[["Year", TARGET_COLUMN]].to_numpy(dtype=float)).all():
        raise ValueError("FAOSTAT model data contains non-finite numeric values.")
    if not frame["Year"].between(MIN_YEAR, 2100).all():
        raise ValueError("FAOSTAT model years are outside the supported range.")
    if not frame["Year"].mod(1).eq(0).all():
        raise ValueError("FAOSTAT model years must be whole numbers.")
    if not frame[TARGET_COLUMN].gt(0).all():
        raise ValueError("FAOSTAT yields must be positive.")
    for column in ("Area", "Item"):
        frame[column] = frame[column].astype("string").str.strip()
        if frame[column].isna().any() or frame[column].eq("").any():
            raise ValueError(f"FAOSTAT model data contains a blank {column}.")
        frame[column] = frame[column].astype(str)
    if frame.duplicated(["Year", "Area", "Item"]).any():
        raise ValueError("FAOSTAT model data contains duplicate observations.")
    return frame


def _archive_sha256(source_zip: Path) -> str:
    digest = hashlib.sha256()
    with source_zip.open("rb") as source_file:
        for block in iter(lambda: source_file.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def build_and_train(
    source_zip: Path,
    historical_csv: Path,
    dataset_path: Path,
    model_path: Path,
    report_path: Path,
) -> dict[str, object]:
    history = pd.read_csv(historical_csv, usecols=["Area", "Item"])
    supported_areas = tuple(sorted(history["Area"].dropna().unique()))
    supported_crops = tuple(sorted(history["Item"].dropna().unique()))

    with zipfile.ZipFile(source_zip) as archive:
        if FAOSTAT_CSV_NAME not in archive.namelist():
            raise ValueError(
                f"Archive does not contain the expected file {FAOSTAT_CSV_NAME}."
            )
        with archive.open(FAOSTAT_CSV_NAME) as source_file:
            raw = pd.read_csv(source_file, encoding="utf-8-sig", low_memory=False)

    dataset = build_faostat_yield_dataset(
        raw,
        supported_areas=supported_areas,
        supported_crops=supported_crops,
    )
    model_data = _validate_model_dataset(dataset)
    validation = evaluate_faostat_model(model_data)
    final_model = _pipeline(
        RandomForestRegressor(
            n_estimators=200,
            min_samples_leaf=2,
            max_features=0.8,
            n_jobs=-1,
            random_state=42,
        )
    )
    final_model.fit(model_data.loc[:, FEATURE_COLUMNS], model_data[TARGET_COLUMN])

    dataset_path.parent.mkdir(parents=True, exist_ok=True)
    model_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.parent.mkdir(parents=True, exist_ok=True)
    dataset.to_csv(dataset_path, index=False)
    with model_path.open("wb") as model_file:
        pickle.dump(final_model, model_file)

    report = {
        "source_url": FAOSTAT_SOURCE_URL,
        "source_archive_sha256": _archive_sha256(source_zip),
        "rows": int(len(model_data)),
        "year_min": int(model_data["Year"].min()),
        "year_max": int(model_data["Year"].max()),
        "areas": int(model_data["Area"].nunique()),
        "crops": int(model_data["Item"].nunique()),
        "official_flag": OFFICIAL_FLAG,
        "source_unit": YIELD_UNIT,
        "stored_target_unit": "hg/ha",
        "yield_conversion_factor": 10,
        "validation": validation,
        "dataset_path": str(dataset_path),
        "model_path": str(model_path),
    }
    report_path.write_text(
        json.dumps(report, indent=2, ensure_ascii=True) + "\n",
        encoding="utf-8",
    )
    return report


def load_faostat_yield_predictor(
    model_path: Path,
    dataset_path: Path,
) -> FaostatYieldPredictor:
    ensure_compatible_sklearn(sklearn.__version__)
    dataset = pd.read_csv(dataset_path)
    model_data = _validate_model_dataset(dataset)
    with model_path.open("rb") as model_file:
        model = pickle.load(model_file)
    return FaostatYieldPredictor(
        model=model,
        areas=tuple(sorted(model_data["Area"].unique())),
        crops=tuple(sorted(model_data["Item"].unique())),
        combinations=frozenset(
            zip(model_data["Area"], model_data["Item"])
        ),
        min_year=int(model_data["Year"].min()),
        max_year=int(model_data["Year"].max()),
    )


def main() -> None:
    project_root = Path(__file__).resolve().parent.parent
    parser = argparse.ArgumentParser(
        description=(
            "Build a time-validated yield model from official FAOSTAT "
            "country-level crop yield observations."
        )
    )
    parser.add_argument("--source-zip", type=Path, required=True)
    parser.add_argument(
        "--historical-csv",
        type=Path,
        default=project_root / "notebook and dataset" / "yield_df.csv",
    )
    parser.add_argument(
        "--dataset-output",
        type=Path,
        default=(
            project_root
            / "notebook and dataset"
            / "faostat_official_yield.csv"
        ),
    )
    parser.add_argument(
        "--model-output",
        type=Path,
        default=project_root / "models" / "faostat_yield_model.pkl",
    )
    parser.add_argument(
        "--report-output",
        type=Path,
        default=(
            project_root
            / "analysis"
            / "faostat_yield"
            / "validation_report.json"
        ),
    )
    args = parser.parse_args()
    report = build_and_train(
        source_zip=args.source_zip,
        historical_csv=args.historical_csv,
        dataset_path=args.dataset_output,
        model_path=args.model_output,
        report_path=args.report_output,
    )
    print(json.dumps(report, indent=2, ensure_ascii=True))


if __name__ == "__main__":
    main()
