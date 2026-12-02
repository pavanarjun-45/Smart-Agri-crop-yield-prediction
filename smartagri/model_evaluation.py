import argparse
from dataclasses import dataclass
from pathlib import Path
import warnings

import numpy as np
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.exceptions import ConvergenceWarning
from sklearn.linear_model import Lasso, LinearRegression, Ridge
from sklearn.model_selection import GroupKFold, KFold, cross_validate
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler
from sklearn.tree import DecisionTreeRegressor


NUMERIC_FEATURES = (
    "Year",
    "average_rain_fall_mm_per_year",
    "pesticides_tonnes",
    "avg_temp",
)
CATEGORICAL_FEATURES = ("Area", "Item")
TARGET_COLUMN = "hg/ha_yield"
FEATURE_COLUMNS = (*NUMERIC_FEATURES, *CATEGORICAL_FEATURES)


@dataclass(frozen=True)
class ModelScore:
    validation: str
    model: str
    mae_mean: float
    mae_std: float
    rmse_mean: float
    rmse_std: float
    r2_mean: float
    r2_std: float


def validate_dataset(data: pd.DataFrame, folds: int = 5) -> pd.DataFrame:
    if folds < 2:
        raise ValueError("Cross-validation requires at least two folds.")
    if data.empty:
        raise ValueError("The dataset is empty.")

    required_columns = (*FEATURE_COLUMNS, TARGET_COLUMN)
    missing_columns = set(required_columns).difference(data.columns)
    if missing_columns:
        missing = ", ".join(sorted(missing_columns))
        raise ValueError(f"Dataset is missing required columns: {missing}.")

    frame = data.loc[:, required_columns].copy()
    for column in (*NUMERIC_FEATURES, TARGET_COLUMN):
        frame[column] = pd.to_numeric(frame[column], errors="coerce")
        if not np.isfinite(frame[column].to_numpy(dtype=float)).all():
            raise ValueError(f"Column {column} contains missing or non-finite values.")

    for column in CATEGORICAL_FEATURES:
        frame[column] = frame[column].astype("string").str.strip()
        if frame[column].isna().any() or frame[column].eq("").any():
            raise ValueError(f"Column {column} contains missing or blank values.")
        frame[column] = frame[column].astype(str)

    if frame["Area"].nunique() < folds:
        raise ValueError(
            f"Area-held-out validation requires at least {folds} unique areas."
        )
    return frame


def _preprocessor() -> ColumnTransformer:
    return ColumnTransformer(
        transformers=[
            ("numeric", StandardScaler(), NUMERIC_FEATURES),
            (
                "categorical",
                OneHotEncoder(handle_unknown="ignore"),
                CATEGORICAL_FEATURES,
            ),
        ]
    )


def build_pipeline(estimator):
    return make_pipeline(_preprocessor(), estimator)


def evaluate_models(data: pd.DataFrame, folds: int = 5) -> tuple[ModelScore, ...]:
    frame = validate_dataset(data, folds=folds)
    features = frame.loc[:, FEATURE_COLUMNS]
    target = frame[TARGET_COLUMN]
    models = (
        ("Linear Regression", LinearRegression()),
        ("Lasso", Lasso(max_iter=10000)),
        ("Ridge", Ridge()),
        ("Decision Tree", DecisionTreeRegressor(random_state=42)),
    )
    validations = (
        (
            f"Shuffled {folds}-fold (known areas)",
            KFold(n_splits=folds, shuffle=True, random_state=42),
            None,
        ),
        (
            f"Area-held-out {folds}-fold",
            GroupKFold(n_splits=folds),
            frame["Area"],
        ),
    )
    scoring = {
        "mae": "neg_mean_absolute_error",
        "rmse": "neg_root_mean_squared_error",
        "r2": "r2",
    }
    scores = []
    for validation, cross_validator, groups in validations:
        for model_name, estimator in models:
            pipeline = build_pipeline(estimator)
            with warnings.catch_warnings():
                warnings.filterwarnings(
                    "error",
                    category=ConvergenceWarning,
                )
                # Held-out-area folds intentionally transform unseen categories.
                warnings.filterwarnings(
                    "ignore",
                    message="Found unknown categories.*",
                    category=UserWarning,
                )
                result = cross_validate(
                    pipeline,
                    features,
                    target,
                    cv=cross_validator,
                    groups=groups,
                    scoring=scoring,
                    n_jobs=1,
                    error_score="raise",
                )
            mae = -result["test_mae"]
            rmse = -result["test_rmse"]
            r2 = result["test_r2"]
            scores.append(
                ModelScore(
                    validation=validation,
                    model=model_name,
                    mae_mean=float(mae.mean()),
                    mae_std=float(mae.std(ddof=1)),
                    rmse_mean=float(rmse.mean()),
                    rmse_std=float(rmse.std(ddof=1)),
                    r2_mean=float(r2.mean()),
                    r2_std=float(r2.std(ddof=1)),
                )
            )
    return tuple(scores)


def main(argv: list[str] | None = None) -> None:
    project_root = Path(__file__).resolve().parents[1]
    default_dataset = project_root / "notebook and dataset" / "yield_df.csv"
    parser = argparse.ArgumentParser(
        description="Compare yield models using shuffled and area-held-out CV."
    )
    parser.add_argument("--dataset", type=Path, default=default_dataset)
    parser.add_argument("--folds", type=int, default=5)
    arguments = parser.parse_args(argv)
    try:
        data = pd.read_csv(arguments.dataset)
        scores = evaluate_models(data, folds=arguments.folds)
    except (OSError, pd.errors.ParserError, ValueError) as error:
        parser.error(str(error))

    frame = validate_dataset(data, folds=arguments.folds)
    print(
        f"Rows: {len(frame)} | Areas: {frame['Area'].nunique()} | "
        f"Crops: {frame['Item'].nunique()} | Years: "
        f"{int(frame['Year'].min())}-{int(frame['Year'].max())}"
    )
    for score in scores:
        print(
            f"{score.validation} | {score.model} | "
            f"MAE {score.mae_mean:.1f} ± {score.mae_std:.1f} hg/ha | "
            f"RMSE {score.rmse_mean:.1f} ± {score.rmse_std:.1f} hg/ha | "
            f"R² {score.r2_mean:.4f} ± {score.r2_std:.4f}"
        )


if __name__ == "__main__":
    main()
