import json
from pathlib import Path

import pandas as pd


def _dataset_summary(path: Path, project_root: Path) -> dict[str, int | str]:
    frame = pd.read_csv(path, usecols=["Year", "Area", "Item"])
    if frame.empty:
        raise ValueError(f"Dataset has no records: {path}")
    years = pd.to_numeric(frame["Year"], errors="raise")
    return {
        "source_file": path.relative_to(project_root).as_posix(),
        "record_count": len(frame),
        "area_count": int(frame["Area"].nunique()),
        "crop_count": int(frame["Item"].nunique()),
        "year_min": int(years.min()),
        "year_max": int(years.max()),
    }


def load_dashboard_dataset_info(project_root: Path) -> dict[str, dict]:
    data_directory = project_root / "notebook and dataset"
    original = _dataset_summary(
        data_directory / "yield_df.csv",
        project_root,
    )
    faostat = _dataset_summary(
        data_directory / "faostat_official_yield.csv",
        project_root,
    )
    performance_path = (
        project_root
        / "analysis"
        / "model_performance"
        / "validation_report.json"
    )
    performance = json.loads(
        performance_path.read_text(encoding="utf-8")
    )
    if performance["original"]["record_count"] != original["record_count"]:
        raise ValueError(
            "Original-model validation report does not match the dataset."
        )
    if performance["faostat"]["record_count"] != faostat["record_count"]:
        raise ValueError(
            "FAOSTAT-model validation report does not match the dataset."
        )

    original.update(
        {
            "model_name": "Decision Tree Regressor",
            "source_label": "Supplied project yield dataset",
            "validation": {
                "geographic": performance["original"][
                    "geographic_validation"
                ],
                "time": performance["original"]["time_validation"],
            },
        }
    )

    faostat.update(
        {
            "model_name": performance["faostat"]["model"],
            "source_label": "FAOSTAT official-flag yield records",
            "source_url": "https://www.fao.org/faostat/en/#data/QCL",
            "validation": {
                "geographic": performance["faostat"][
                    "geographic_validation"
                ],
                "time": performance["faostat"]["time_validation"],
            },
        }
    )
    return {
        "original": original,
        "faostat": faostat,
        "performance": performance,
    }
