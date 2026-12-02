from contextlib import closing
import math
import re
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import ANY, patch

import numpy as np
import pandas as pd
import sklearn
from sqlalchemy.exc import SQLAlchemyError

from smartagri import create_app
from smartagri.dataset_eda import (
    analyze_dataset,
    create_eda_pdf,
    save_eda_outputs,
)
from smartagri.database import list_predictions
from smartagri.faostat_yield import build_faostat_yield_dataset
from smartagri.model_evaluation import evaluate_models, validate_dataset
from smartagri.model_service import load_yield_predictor
from smartagri.market_service import get_market_prices
from smartagri.model_performance import (
    _grouped_metrics,
    _scores,
    evaluate_model_performance,
)
from smartagri.weather_service import (
    WeatherLocationNotFound,
    WeatherProviderError,
    build_weather_alerts,
    get_current_weather,
)


class ModelPerformanceDiagnosticsTests(unittest.TestCase):
    def test_grouped_metrics_marks_singleton_r2_as_undefined(self):
        metrics = _grouped_metrics(
            pd.Series(["single-a", "single-b"]),
            np.array([10.0, 20.0]),
            np.array([12.0, 19.0]),
        )

        self.assertEqual(metrics["single-a"]["record_count"], 1)
        self.assertIsNone(metrics["single-a"]["r2"])
        self.assertEqual(metrics["single-b"]["record_count"], 1)
        self.assertIsNone(metrics["single-b"]["r2"])
        self.assertIsNone(_scores(np.array([5.0]), np.array([4.0]))["r2"])

    def test_evaluator_reports_grouped_diagnostics_and_candidates(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            root = Path(temporary_directory)
            data_directory = root / "notebook and dataset"
            data_directory.mkdir()
            areas = ["Area A", "Area B", "Area C", "Area D", "Area E"]
            crops = ["Maize", "Rice"]
            original_records = []
            faostat_records = []

            for area_index, area in enumerate(areas):
                for year in range(1990, 2014):
                    for crop_index, crop in enumerate(crops):
                        original_records.append(
                            {
                                "Year": year,
                                "average_rain_fall_mm_per_year": (
                                    500 + area_index * 40 + year - 1990
                                ),
                                "pesticides_tonnes": (
                                    10 + area_index + (year - 1990) * 0.1
                                ),
                                "avg_temp": (
                                    15 + area_index + (year - 1990) * 0.05
                                ),
                                "Area": area,
                                "Item": crop,
                                "hg/ha_yield": (
                                    10000
                                    + area_index * 1000
                                    + crop_index * 3000
                                    + (year - 1990) * 100
                                ),
                            }
                        )

                for year in range(1990, 2025):
                    for crop_index, crop in enumerate(crops):
                        faostat_records.append(
                            {
                                "Year": year,
                                "Area": area,
                                "Item": crop,
                                "hg/ha_yield": (
                                    20000
                                    + area_index * 500
                                    + crop_index * 2000
                                    + (year - 1990) * 100
                                ),
                            }
                        )

            pd.DataFrame(original_records).to_csv(
                data_directory / "yield_df.csv",
                index=False,
            )
            pd.DataFrame(faostat_records).to_csv(
                data_directory / "faostat_official_yield.csv",
                index=False,
            )
            report = evaluate_model_performance(
                root,
                output_directory=root / "report",
                chart_directory=root / "charts",
            )

        original = report["original"]
        self.assertIn("algorithm_comparison", original)
        self.assertEqual(
            set(original["geographic_validation"]["per_area_metrics"]),
            set(areas),
        )
        self.assertEqual(
            set(original["geographic_validation"]["per_crop_metrics"]),
            set(crops),
        )
        self.assertEqual(
            set(original["algorithm_comparison"]["models"]),
            {"Decision Tree Regressor", "Ridge Regression"},
        )
        self.assertEqual(
            set(report["faostat"]["algorithm_comparison"]["geographic_validation"]),
            {"Random Forest", "Decision Tree", "Linear Regression"},
        )
        self.assertEqual(
            set(report["faostat"]["algorithm_comparison"]["time_validation"]),
            {"Random Forest", "Decision Tree", "Linear Regression"},
        )
        self.assertEqual(
            report["original"]["geographic_validation"]["chart"],
            "img/model_performance/original_geographic.png",
        )


class SmartAgriAppTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp_directory = tempfile.TemporaryDirectory()
        cls.app = create_app(
            {
                "TESTING": True,
                "SECRET_KEY": "test-secret-key",
                "DATA_GOV_API_KEY": "",
                "DATABASE": str(Path(cls.temp_directory.name) / "test.sqlite3"),
            }
        )
        cls.client = cls.app.test_client()

    @classmethod
    def tearDownClass(cls):
        cls.temp_directory.cleanup()

    def prediction_form(self):
        return {
            "Year": "1990",
            "average_rain_fall_mm_per_year": "1485",
            "pesticides_tonnes": "121",
            "avg_temp": "16.37",
            "Area": "Albania",
            "Item": "Maize",
        }

    def csrf_token(self, client, path):
        response = client.get(path)
        self.assertEqual(response.status_code, 200)
        match = re.search(
            rb'name="csrf_token" value="([^"]+)"',
            response.data,
        )
        self.assertIsNotNone(match)
        return match.group(1).decode("ascii")

    def register_farmer(self, client, email, password="secure-test-pass-12"):
        token = self.csrf_token(client, "/register")
        return client.post(
            "/register",
            data={
                "csrf_token": token,
                "email": email,
                "password": password,
                "password_confirmation": password,
            },
        )

    def login_farmer(self, client, email, password="secure-test-pass-12"):
        token = self.csrf_token(client, "/login")
        return client.post(
            "/login",
            data={
                "csrf_token": token,
                "email": email,
                "password": password,
            },
        )

    def test_dashboard_and_shared_navigation_render(self):
        response = self.client.get("/")
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"SmartAgri", response.data)
        self.assertIn(b"Yield Prediction", response.data)
        self.assertIn(b"Total yield predictions", response.data)
        self.assertIn(b"Crop recommendations", response.data)
        self.assertIn(b"Current weather status", response.data)
        self.assertIn(b"Crop Calendar", response.data)
        self.assertIn(b"HISTORY READY", response.data)
        self.assertIn(b"LOCAL KNOWLEDGE BASE", response.data)
        self.assertIn(b"Recent Activity", response.data)
        self.assertIn(b"Original Climate Model Coverage", response.data)
        self.assertIn(b"FAOSTAT Historical Model Coverage", response.data)
        self.assertIn(b"Time-based validation", response.data)
        self.assertIn("1990–2013".encode("utf-8"), response.data)
        self.assertIn("1990–2024".encode("utf-8"), response.data)
        self.assertIn(b"0.401", response.data)
        self.assertIn(b"0.949", response.data)
        self.assertIn(b"WEATHER READY", response.data)
        self.assertIn(b"MARKET KEY REQUIRED", response.data)
        self.assertIn(b"PERSONAL PLANNER", response.data)

    def test_all_agriculture_cards_open_their_pages(self):
        response = self.client.get("/")
        card_paths = re.findall(
            rb'<a class="tool-card[^"]*" href="([^"]+)"',
            response.data,
        )
        expected_paths = {
            b"/yield-prediction",
            b"/crop-recommendation",
            b"/weather-market",
            b"/ai-assistant",
            b"/crop-calendar",
            b"/history",
        }
        self.assertCountEqual(card_paths, expected_paths)
        for path in card_paths:
            with self.subTest(path=path):
                self.assertEqual(
                    self.client.get(path.decode("ascii")).status_code,
                    200,
                )

    def test_dashboard_counts_and_recent_activity_are_browser_scoped(self):
        with tempfile.TemporaryDirectory() as directory:
            app = create_app(
                {
                    "TESTING": True,
                    "SECRET_KEY": "dashboard-test",
                    "DATABASE": str(Path(directory) / "dashboard.sqlite3"),
                }
            )
            client = app.test_client()
            client.get("/")
            client.post("/predict", data=self.prediction_form())
            client.post(
                "/faostat-predict",
                data={"Year": "2024", "Area": "India", "Item": "Maize"},
            )
            calendar_token = self.csrf_token(client, "/crop-calendar")
            client.post(
                "/crop-calendar",
                data={
                    "csrf_token": calendar_token,
                    "year": "2026",
                    "month": "11",
                    "activity_date": "2026-11-20",
                    "crop": "Paddy",
                    "activity": "Field inspection",
                    "notes": "Check the north field",
                },
            )

            dashboard = client.get("/")
            self.assertIn(
                b'<strong class="summary-value">2</strong>',
                dashboard.data,
            )
            self.assertIn(b"FAOSTAT yield estimate saved", dashboard.data)
            self.assertIn(b"Climate-model yield estimate saved", dashboard.data)
            self.assertIn(b"Calendar activity saved", dashboard.data)
            self.assertIn(b"Check the north field", dashboard.data)

            another_browser = app.test_client()
            other_dashboard = another_browser.get("/")
            self.assertIn(
                b'<strong class="summary-value">0</strong>',
                other_dashboard.data,
            )
            self.assertIn(b"No saved yield predictions", other_dashboard.data)

    def test_karnataka_location_is_persisted_for_its_browser(self):
        with tempfile.TemporaryDirectory() as directory:
            app = create_app(
                {
                    "TESTING": True,
                    "SECRET_KEY": "location-test",
                    "DATABASE": str(Path(directory) / "location.sqlite3"),
                }
            )
            client = app.test_client()
            csrf_token = self.csrf_token(client, "/")
            response = client.post(
                "/location",
                data={
                    "csrf_token": csrf_token,
                    "state": "Karnataka",
                    "district": "Raichur",
                    "taluk": "Lingasugur",
                },
            )
            self.assertEqual(response.status_code, 302)
            dashboard = client.get("/")
            self.assertIn(b"Your Karnataka location was saved", dashboard.data)
            self.assertIn(
                b'<option value="Raichur" selected',
                dashboard.data,
            )
            self.assertIn(b'value="Lingasugur"', dashboard.data)

            other_browser = app.test_client()
            other_dashboard = other_browser.get("/")
            self.assertNotIn(
                b'<option value="Raichur" selected',
                other_dashboard.data,
            )

    def test_persistent_preferences_and_calendar_changes_require_csrf(self):
        client = self.app.test_client()
        requests = (
            (
                "/location",
                {
                    "state": "Karnataka",
                    "district": "Raichur",
                    "taluk": "Lingasugur",
                },
            ),
            (
                "/settings",
                {"experience": "farmer", "language": "kn"},
            ),
            (
                "/crop-calendar",
                {
                    "year": "2026",
                    "month": "11",
                    "activity_date": "2026-11-20",
                    "crop": "Paddy",
                    "activity": "Field inspection",
                    "notes": "",
                },
            ),
        )
        for path, data in requests:
            with self.subTest(path=path):
                response = client.post(path, data=data)
                self.assertEqual(response.status_code, 400)

        delete_response = client.post(
            "/crop-calendar/1/delete?year=2026&month=11"
        )
        self.assertEqual(delete_response.status_code, 400)
        calendar = client.get("/crop-calendar?year=2026&month=11")
        self.assertIn(b"No activities are planned", calendar.data)

    def test_dashboard_dataset_metadata_comes_from_project_data(self):
        metadata = self.app.extensions["dashboard_dataset_info"]
        self.assertEqual(metadata["original"]["record_count"], 28242)
        self.assertEqual(metadata["original"]["year_min"], 1990)
        self.assertEqual(metadata["original"]["year_max"], 2013)
        self.assertEqual(metadata["faostat"]["record_count"], 15491)
        self.assertEqual(metadata["faostat"]["year_max"], 2024)
        self.assertAlmostEqual(
            metadata["faostat"]["validation"]["time"]["metrics"]["r2"],
            0.9492560885316924,
        )
        self.assertAlmostEqual(
            metadata["original"]["validation"]["geographic"][
                "fold_metrics"
            ]["r2"]["mean"],
            0.4008290909019892,
        )
        for model in ("original", "faostat"):
            for validation in ("geographic_validation", "time_validation"):
                chart = (
                    self.app.config["PROJECT_ROOT"]
                    / "static"
                    / self.app.extensions["dashboard_dataset_info"][
                        "performance"
                    ][model][validation]["chart"]
                )
                self.assertTrue(chart.is_file())

    def test_dashboard_database_error_is_not_shown_as_zero_activity(self):
        with patch(
            "smartagri.routes.get_dashboard_data",
            side_effect=SQLAlchemyError("database unavailable"),
        ):
            response = self.client.get("/")
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"could not be loaded", response.data)
        self.assertIn(b"Unavailable", response.data)
        self.assertNotIn(
            b"No saved yield predictions or crop-calendar activities",
            response.data,
        )

    def test_calendar_schema_migration_does_not_invent_old_timestamps(self):
        with tempfile.TemporaryDirectory() as directory:
            database_path = Path(directory) / "existing.sqlite3"
            with closing(sqlite3.connect(database_path)) as connection:
                with connection:
                    connection.execute(
                        """
                        CREATE TABLE crop_calendar_tasks (
                            id INTEGER PRIMARY KEY AUTOINCREMENT,
                            browser_id TEXT NOT NULL,
                            activity_date TEXT NOT NULL,
                            crop TEXT NOT NULL,
                            activity TEXT NOT NULL,
                            notes TEXT NOT NULL DEFAULT ''
                        )
                        """
                    )
                    connection.execute(
                        """
                        INSERT INTO crop_calendar_tasks (
                            browser_id, activity_date, crop, activity, notes
                        ) VALUES ('old-browser', '2026-11-20', 'Paddy',
                                  'Harvest', '')
                        """
                    )
            create_app(
                {
                    "TESTING": True,
                    "SECRET_KEY": "migration-test",
                    "DATABASE": str(database_path),
                }
            )
            with closing(sqlite3.connect(database_path)) as connection:
                columns = {
                    row[1]
                    for row in connection.execute(
                        "PRAGMA table_info(crop_calendar_tasks)"
                    )
                }
                created_at = connection.execute(
                    "SELECT created_at FROM crop_calendar_tasks WHERE id = 1"
                ).fetchone()[0]
            self.assertIn("created_at", columns)
            self.assertIsNone(created_at)

    def test_sqlalchemy_startup_preserves_legacy_prediction_rows(self):
        with tempfile.TemporaryDirectory() as directory:
            database_path = Path(directory) / "legacy.sqlite3"
            with closing(sqlite3.connect(database_path)) as connection:
                connection.execute(
                    """
                    CREATE TABLE prediction_history (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        browser_id TEXT NOT NULL,
                        created_at TEXT NOT NULL,
                        year INTEGER NOT NULL,
                        area TEXT NOT NULL,
                        crop TEXT NOT NULL,
                        rainfall_mm REAL NOT NULL,
                        pesticide_tonnes REAL NOT NULL,
                        avg_temp_c REAL NOT NULL,
                        yield_hg_per_ha REAL NOT NULL
                    )
                    """
                )
                connection.execute(
                    """
                    INSERT INTO prediction_history (
                        browser_id, created_at, year, area, crop, rainfall_mm,
                        pesticide_tonnes, avg_temp_c, yield_hg_per_ha
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        "legacy-browser",
                        "2026-01-02T03:04:05+00:00",
                        1990,
                        "Albania",
                        "Maize",
                        1485,
                        121,
                        16.37,
                        36613,
                    ),
                )
                connection.commit()

            app = create_app(
                {
                    "TESTING": True,
                    "SECRET_KEY": "legacy-history",
                    "DATABASE": str(database_path),
                }
            )
            with app.app_context():
                records = list_predictions("legacy-browser")
            self.assertEqual(len(records), 1)
            self.assertEqual(records[0]["area"], "Albania")
            self.assertEqual(records[0]["yield_hg_per_ha"], 36613)
            self.assertEqual(
                records[0]["model_name"],
                "Original Climate Model · Decision Tree Regressor",
            )
            with closing(sqlite3.connect(database_path)) as connection:
                self.assertIsNone(
                    connection.execute(
                        "SELECT user_id FROM prediction_history WHERE id = 1"
                    ).fetchone()[0]
                )
                tables = {
                    row[0]
                    for row in connection.execute(
                        "SELECT name FROM sqlite_master WHERE type='table'"
                    )
                }
            self.assertTrue(
                {
                    "users",
                    "user_preferences",
                    "soil_reports",
                    "feedback",
                }.issubset(tables)
            )

    def test_yield_form_is_available_on_legacy_and_new_routes(self):
        for path in ("/yield-prediction", "/predict"):
            with self.subTest(path=path):
                response = self.client.get(path)
                self.assertEqual(response.status_code, 200)
                self.assertIn(b'name="yield-model-choice"', response.data)
                self.assertIn(b"Original Climate Model", response.data)
                self.assertIn(b"FAOSTAT Historical Model", response.data)
                self.assertIn(b"Use this when:", response.data)
                self.assertIn(b"original fitted preprocessor", response.data)
                self.assertIn(b"future forecast", response.data)
                self.assertIn(b'<option value="India"', response.data)
                self.assertIn(b'<option value="Maize"', response.data)
                self.assertIn(b'data-yield-model-panel="faostat" hidden', response.data)
                self.assertEqual(response.data.count(b'class="required-marker"'), 9)
                self.assertEqual(response.data.count(b'class="button-spinner"'), 2)
                self.assertIn(b"5009 records", response.data)
                self.assertIn(b"23233 records", response.data)
                self.assertIn(b"2549 records", response.data)
                self.assertIn(b"12942 records", response.data)
                self.assertIn(b"farther from the dashed exact-agreement line", response.data)
                self.assertIn(b"R\xc2\xb2 summarizes held-out fit and is not a confidence score", response.data)

    def test_faostat_model_is_listed_with_its_actual_data_range(self):
        response = self.client.get("/yield-prediction")
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Updated historical yield model", response.data)
        self.assertIn(b"1990", response.data)
        self.assertIn(b"2024", response.data)

        health = self.client.get("/health")
        self.assertEqual(health.json["faostat_yield_model"], "ready")
        self.assertEqual(health.json["faostat_year_range"], [1990, 2024])

    def test_faostat_prediction_is_saved_without_invented_climate_inputs(self):
        client = self.app.test_client()
        original_response = client.post("/predict", data=self.prediction_form())
        self.assertEqual(original_response.status_code, 200)

        response = client.post(
            "/faostat-predict",
            data={"Year": "2024", "Area": "India", "Item": "Maize"},
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"FAOSTAT HISTORICAL ESTIMATE", response.data)
        self.assertIn(
            b"not the official observed value",
            response.data,
        )
        self.assertIn(b"FAOSTAT Historical Random Forest", response.data)
        self.assertIn(b"Country or region</dt><dd>India", response.data)
        self.assertIn(b"Year</dt><dd>2024", response.data)
        self.assertIn(b"Crop</dt><dd>Maize", response.data)

        history = client.get("/history")
        self.assertEqual(history.status_code, 200)
        self.assertIn(b"Original six-input model", history.data)
        self.assertIn(b"FAOSTAT official-yield model", history.data)
        self.assertIn(b"1,485 mm rain", history.data)
        self.assertIn(b"No climate inputs used", history.data)
        self.assertIn(b"Download PDF", history.data)
        match = re.search(
            rb'href="([^"]+prediction-reports/faostat/\d+\.pdf)"',
            history.data,
        )
        self.assertIsNotNone(match)
        report = client.get(match.group(1).decode("ascii"))
        self.assertEqual(report.status_code, 200)
        self.assertEqual(report.mimetype, "application/pdf")
        self.assertTrue(report.data.startswith(b"%PDF-"))

    def test_prediction_pdf_is_saved_and_private_to_its_browser(self):
        client = self.app.test_client()
        prediction = client.post(
            "/predict",
            data=self.prediction_form(),
        )
        self.assertEqual(prediction.status_code, 200)
        match = re.search(
            rb'href="([^"]+prediction-reports/original/\d+\.pdf)"',
            prediction.data,
        )
        self.assertIsNotNone(match)
        report_path = match.group(1).decode("ascii")
        report = client.get(report_path)
        self.assertEqual(report.status_code, 200)
        self.assertEqual(report.mimetype, "application/pdf")
        self.assertTrue(report.data.startswith(b"%PDF-"))
        self.assertIn("attachment;", report.headers["Content-Disposition"])

        another_browser = self.app.test_client()
        self.assertEqual(another_browser.get(report_path).status_code, 404)

    def test_faostat_prediction_rejects_out_of_range_years_and_unsupported_pairs(self):
        client = self.app.test_client()
        base_form = {"Year": "2024", "Area": "India", "Item": "Maize"}

        for year in ("2025", "2024.5", "not-a-year"):
            with self.subTest(year=year):
                response = client.post(
                    "/faostat-predict",
                    data={**base_form, "Year": year},
                )
                self.assertEqual(response.status_code, 400)

        predictor = self.app.extensions["faostat_yield_predictor"]
        unsupported_pair = next(
            (area, crop)
            for area in predictor.areas
            for crop in predictor.crops
            if not predictor.supports(area, crop)
        )
        response = client.post(
            "/faostat-predict",
            data={
                "Year": "2024",
                "Area": unsupported_pair[0],
                "Item": unsupported_pair[1],
            },
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn(b"No official FAOSTAT yield observations", response.data)

    def test_faostat_dataset_keeps_official_yield_records_and_converts_units(self):
        source = pd.DataFrame(
            [
                ["India", "Maize (corn)", "Yield", 1990, "kg/ha", 2500, "A"],
                ["India", "Maize (corn)", "Yield", 1991, "kg/ha", 3000, "E"],
                ["India", "Maize (corn)", "Production", 1992, "kg/ha", 3500, "A"],
                ["India", "Maize (corn)", "Yield", 1993, "tonnes/ha", 4000, "A"],
                ["India", "Wheat", "Yield", 1994, "kg/ha", 4500, "A"],
            ],
            columns=["Area", "Item", "Element", "Year", "Unit", "Value", "Flag"],
        )

        dataset = build_faostat_yield_dataset(
            source,
            supported_areas=["India"],
            supported_crops=["Maize"],
        )

        self.assertEqual(len(dataset), 1)
        self.assertEqual(dataset.iloc[0]["FAOSTAT_flag"], "A")
        self.assertEqual(dataset.iloc[0]["FAOSTAT_value_kg_ha"], 2500)
        self.assertEqual(dataset.iloc[0]["hg/ha_yield"], 25000)

    def test_existing_prediction_still_matches_notebook_reference(self):
        response = self.client.post("/predict", data=self.prediction_form())
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"36,613", response.data)
        self.assertIn(b"hg/ha", response.data)
        self.assertIn(b"Original Climate Decision Tree", response.data)
        self.assertIn(b"Country or region</dt><dd>Albania", response.data)
        self.assertIn(b"Crop</dt><dd>Maize", response.data)
        self.assertIn(b"Year</dt><dd>1990", response.data)

    def test_supported_categories_are_case_insensitive(self):
        form = self.prediction_form()
        form["Area"] = "albania"
        form["Item"] = "maize"
        response = self.client.post("/predict", data=form)
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"36,613", response.data)

    def test_out_of_range_and_invalid_categories_are_rejected(self):
        form = self.prediction_form()
        form["Area"] = "Atlantis"
        response = self.client.post("/predict", data=form)
        self.assertEqual(response.status_code, 400)
        self.assertIn(b"Choose a supported country or region", response.data)

        form = self.prediction_form()
        form["avg_temp"] = "99"
        response = self.client.post("/predict", data=form)
        self.assertEqual(response.status_code, 400)
        self.assertIn(b"training range", response.data)

        form = self.prediction_form()
        form["Item"] = "Unknown crop"
        response = self.client.post("/predict", data=form)
        self.assertEqual(response.status_code, 400)
        self.assertIn(b"Choose a supported country or region", response.data)

        form = self.prediction_form()
        form["Year"] = "2013.5"
        response = self.client.post("/predict", data=form)
        self.assertEqual(response.status_code, 400)
        self.assertIn(b"whole number", response.data)

    def test_missing_and_non_finite_inputs_are_rejected(self):
        response = self.client.post("/predict", data={"Year": "2013"})
        self.assertEqual(response.status_code, 400)
        self.assertIn(b"Complete all fields", response.data)

        form = self.prediction_form()
        form["avg_temp"] = "nan"
        response = self.client.post("/predict", data=form)
        self.assertEqual(response.status_code, 400)
        self.assertIn(b"finite number", response.data)

    def test_unconfigured_modules_are_explicitly_labelled(self):
        self.assertEqual(self.client.get("/soil-analysis").status_code, 404)
        self.assertEqual(self.client.get("/disease-detection").status_code, 404)
        weather_page = self.client.get("/weather-market").data
        self.assertIn(b"Ready to Query", weather_page)
        self.assertIn(b"API Key Required", weather_page)
        self.assertIn(b"Open-Meteo", weather_page)
        self.assertIn(b"SMARTAGRI_DATA_GOV_API_KEY", weather_page)
        self.assertIn(b"your-key", weather_page)
        self.assertIn(
            b"Set-Location .\\Predicting-Crop-Yields-Crop-Yield-Prediction-Enhancing-Agriculture-with-Machine-Learning-Hindi-master",
            weather_page,
        )
        self.assertIn(b"python.exe app.py", weather_page)

    def test_integration_status_api_reports_availability_without_live_data(self):
        expected = {
            "weather": "ready_to_query",
            "market-prices": "api_key_required",
        }
        for slug, state in expected.items():
            with self.subTest(slug=slug):
                response = self.client.get(
                    f"/api/v1/integrations/{slug}/status"
                )
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.json["state"], state)
                self.assertEqual(
                    response.json["available"],
                    slug == "weather",
                )
                self.assertNotIn("result", response.json)

        unknown = self.client.get("/api/v1/integrations/unknown/status")
        self.assertEqual(unknown.status_code, 404)
        self.assertEqual(
            self.client.post("/api/v1/disease-detection/analyze").status_code,
            404,
        )

    def test_weather_api_validates_location_and_returns_provider_data(self):
        missing_location = self.client.get("/api/v1/weather")
        self.assertEqual(missing_location.status_code, 400)

        payload = {
            "location": "Raichur, Karnataka, India",
            "current": {"temperature": 29.1},
            "source": "Open-Meteo",
        }
        with patch(
            "smartagri.routes.get_current_weather",
            return_value=payload,
        ) as weather_lookup:
            with patch("smartagri.routes.save_weather_lookup") as saved_lookup:
                response = self.client.get("/api/v1/weather?location=Raichur")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json, payload)
        weather_lookup.assert_called_once_with("Raichur")
        saved_lookup.assert_called_once_with(
            ANY,
            "Karnataka",
            "Raichur",
            "",
            payload,
        )

    def test_successful_weather_lookup_is_saved_to_dashboard_activity(self):
        with tempfile.TemporaryDirectory() as directory:
            app = create_app(
                {
                    "TESTING": True,
                    "SECRET_KEY": "weather-activity-test",
                    "DATABASE": str(Path(directory) / "weather.sqlite3"),
                }
            )
            client = app.test_client()
            payload = {
                "location": "Raichur, Karnataka, India",
                "current": {
                    "condition": "Clear",
                    "temperature": 29.1,
                },
                "observed_at": "2026-11-30T12:00",
                "source": "Open-Meteo",
            }
            with patch(
                "smartagri.routes.get_current_weather",
                return_value=payload,
            ):
                response = client.get(
                    "/api/v1/weather?state=Karnataka&district=Raichur"
                )
            self.assertEqual(response.status_code, 200)

            dashboard = client.get("/")
            self.assertIn(b"1 saved provider lookups", dashboard.data)
            self.assertIn(b"Weather lookup fetched", dashboard.data)
            self.assertIn(b"Clear", dashboard.data)
            self.assertNotIn(
                b"Weather lookups and local disease-observation notes are not stored",
                dashboard.data,
            )

            other_browser = app.test_client()
            self.assertIn(
                b"No weather checks yet",
                other_browser.get("/").data,
            )

    def test_weather_api_accepts_saved_karnataka_location_fields(self):
        payload = {
            "location": "Lingasugur, Raichur, Karnataka, India",
            "current": {"temperature": 29.1},
            "source": "Open-Meteo",
        }
        with patch(
            "smartagri.routes.get_current_weather",
            return_value=payload,
        ) as weather_lookup:
            with patch("smartagri.routes.save_weather_lookup") as saved_lookup:
                response = self.client.get(
                    "/api/v1/weather?state=Karnataka&district=Raichur"
                    "&taluk=Lingasugur"
                )
        self.assertEqual(response.status_code, 200)
        weather_lookup.assert_called_once_with("Lingasugur, Raichur")
        saved_lookup.assert_called_once_with(
            ANY,
            "Karnataka",
            "Raichur",
            "Lingasugur",
            payload,
        )

        invalid_state = self.client.get(
            "/api/v1/weather?state=Goa&district=Raichur"
        )
        self.assertEqual(invalid_state.status_code, 400)

    def test_weather_alerts_are_threshold_based_and_district_selection_is_validated(self):
        alerts = build_weather_alerts(
            {
                "temperature": 41,
                "wind_speed": 45,
                "condition": "Thunderstorm",
            },
            {
                "precipitation_probability_max": 80,
                "precipitation_sum": 12,
            },
            [],
        )
        titles = {alert["title"] for alert in alerts}
        self.assertIn("High-temperature advisory", titles)
        self.assertIn("Thunderstorm advisory", titles)
        self.assertIn("Strong-wind advisory", titles)

        invalid_district = self.client.get(
            "/api/v1/weather?state=Karnataka&district=NotARealDistrict"
        )
        self.assertEqual(invalid_district.status_code, 400)
        weather_page = self.client.get("/weather-market")
        self.assertIn(b"Choose a Karnataka district", weather_page.data)
        self.assertIn(b"Relevant crop information", weather_page.data)

    def test_weather_api_reports_location_and_provider_errors(self):
        with patch(
            "smartagri.routes.get_current_weather",
            side_effect=WeatherLocationNotFound(
                "No matching location in Karnataka."
            ),
        ):
            not_found = self.client.get(
                "/api/v1/weather?location=Somewhere"
            )
        self.assertEqual(not_found.status_code, 404)

        with patch(
            "smartagri.routes.get_current_weather",
            side_effect=WeatherProviderError("Open-Meteo is unavailable."),
        ):
            unavailable = self.client.get(
                "/api/v1/weather?location=Raichur"
            )
        self.assertEqual(unavailable.status_code, 502)
        self.assertIn("unavailable", unavailable.json["error"])

    def test_weather_service_rejects_locations_outside_karnataka(self):
        with patch(
            "smartagri.weather_service._fetch_json",
            return_value={
                "results": [
                    {
                        "name": "Goa",
                        "country_code": "IN",
                        "admin1": "Goa",
                    }
                ]
            },
        ) as geocode:
            with self.assertRaises(WeatherLocationNotFound):
                get_current_weather("Goa")
        geocode.assert_called_once()

    def test_weather_service_returns_provider_hourly_timestamps(self):
        forecast_times = list(
            pd.date_range(
                "2026-11-30T10:00",
                periods=24,
                freq="h",
            ).strftime("%Y-%m-%dT%H:%M")
        )
        current = {
            "time": forecast_times[0],
            "temperature_2m": 29.1,
            "relative_humidity_2m": 65,
            "apparent_temperature": 30.2,
            "is_day": 1,
            "precipitation": 0.1,
            "weather_code": 2,
            "wind_speed_10m": 10.5,
            "wind_direction_10m": 160,
        }
        current_units = {
            "temperature_2m": "°C",
            "relative_humidity_2m": "%",
            "apparent_temperature": "°C",
            "is_day": "",
            "precipitation": "mm",
            "weather_code": "wmo code",
            "wind_speed_10m": "km/h",
            "wind_direction_10m": "°",
        }
        daily = {
            "time": ["2026-11-30", "2026-12-01"],
            "temperature_2m_max": [31.0, 30.0],
            "temperature_2m_min": [22.0, 21.0],
            "precipitation_sum": [0.2, 0.0],
            "precipitation_probability_max": [10, 0],
        }
        daily_units = {
            "temperature_2m_max": "°C",
            "temperature_2m_min": "°C",
            "precipitation_sum": "mm",
            "precipitation_probability_max": "%",
        }
        hourly = {
            "time": forecast_times,
            "temperature_2m": [25.0] * 24,
            "precipitation_probability": [0] * 24,
            "precipitation": [0.0] * 24,
            "weather_code": [1] * 24,
        }
        hourly_units = {
            "temperature_2m": "°C",
            "precipitation_probability": "%",
            "precipitation": "mm",
            "weather_code": "wmo code",
        }
        responses = [
            {
                "results": [
                    {
                        "name": "Raichur",
                        "country_code": "IN",
                        "country": "India",
                        "admin1": "Karnataka",
                        "latitude": 16.2,
                        "longitude": 77.3,
                    }
                ]
            },
            {
                "timezone": "Asia/Kolkata",
                "current": current,
                "current_units": current_units,
                "daily": daily,
                "daily_units": daily_units,
                "hourly": hourly,
                "hourly_units": hourly_units,
            },
        ]
        with patch(
            "smartagri.weather_service._fetch_json",
            side_effect=responses,
        ):
            result = get_current_weather("Lingasugur, Raichur")

        self.assertEqual(result["observed_at"], forecast_times[0])
        self.assertEqual(result["today"]["date"], "2026-11-30")
        self.assertEqual(len(result["hourly_forecast"]), 24)
        self.assertEqual(
            result["hourly_forecast"][0]["time"],
            forecast_times[0],
        )
        self.assertEqual(result["hourly_forecast"][-1]["time"], forecast_times[-1])

    def test_market_api_requires_key_and_returns_provider_records(self):
        without_key = self.client.get(
            "/api/v1/market-prices?commodity=Tomato"
        )
        self.assertEqual(without_key.status_code, 503)
        self.assertIn("API key", without_key.json["error"])

        payload = {
            "commodity": "Tomato",
            "records": [
                {
                    "arrival_date": "2026-11-27",
                    "market": "Raichur",
                    "modal_price": "2400",
                }
            ],
            "record_count": 1,
        }
        self.app.config["DATA_GOV_API_KEY"] = "test-api-key"
        try:
            with patch(
                "smartagri.routes.get_market_prices",
                return_value=payload,
            ) as market_lookup:
                response = self.client.get(
                    "/api/v1/market-prices"
                    "?commodity=Tomato&district=Raichur"
                )
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.json, payload)
            market_lookup.assert_called_once_with(
                "test-api-key",
                "Tomato",
                "Raichur",
            )
            status = self.client.get(
                "/api/v1/integrations/market-prices/status"
            )
            self.assertEqual(status.json["state"], "configured")
            self.assertTrue(status.json["available"])
        finally:
            self.app.config["DATA_GOV_API_KEY"] = ""

    def test_market_service_returns_only_provider_records(self):
        source_record = {
            "state": "Karnataka",
            "district": "Raichur",
            "market": "Raichur",
            "commodity": "Tomato",
            "variety": "Local",
            "arrival_date": "2026-11-27",
            "min_price": "1800",
            "max_price": "2600",
            "modal_price": "2400",
        }
        with patch(
            "smartagri.market_service._fetch_json",
            return_value=[source_record],
        ) as fetch_records:
            response = get_market_prices(
                "server-only-key",
                "Tomato",
                "Raichur",
            )
        self.assertEqual(response["records"], [source_record])
        self.assertEqual(response["record_count"], 1)
        fetch_records.assert_called_once_with(
            "server-only-key",
            "Tomato",
            "Raichur",
        )

    def test_crop_lookup_links_official_guidance_without_recommending(self):
        response = self.client.get("/crop-recommendation?crop=maize")
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"DEMO MODE", response.data)
        self.assertIn(b"Maize irrigation and dryland package", response.data)
        self.assertIn(
            b"uasraichur.karnataka.gov.in/storage/pdf-files/",
            response.data,
        )
        self.assertIn(b"not an app-generated crop recommendation", response.data)

        invalid_response = self.client.get(
            "/crop-recommendation?crop=unsupported"
        )
        self.assertEqual(invalid_response.status_code, 400)
        self.assertIn(
            b"Choose a crop from the official reference list",
            invalid_response.data,
        )

    def test_crop_yield_ranking_uses_original_model_without_suitability_claim(self):
        token = self.csrf_token(self.client, "/crop-recommendation")
        response = self.client.post(
            "/crop-recommendation",
            data={
                "csrf_token": token,
                "Year": "2013",
                "average_rain_fall_mm_per_year": "1485",
                "pesticides_tonnes": "121",
                "avg_temp": "16.37",
                "Area": "Albania",
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Top model yield estimates", response.data)
        self.assertIn(b"does not prove that a crop is suitable", response.data)
        self.assertIn(b"hg/ha", response.data)

    def test_crop_calendar_shows_manual_planner_and_official_sources(self):
        response = self.client.get("/crop-calendar")
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Personal planner, not a planting recommendation", response.data)
        self.assertIn(
            b"SmartAgri does not generate sowing windows",
            response.data,
        )
        self.assertIn(
            b"UAS Raichur package-of-practices guides",
            response.data,
        )

    def test_crop_calendar_tasks_are_persisted_and_browser_scoped(self):
        owner = self.app.test_client()
        other_browser = self.app.test_client()
        csrf_token = self.csrf_token(owner, "/crop-calendar?year=2026&month=11")

        response = owner.post(
            "/crop-calendar",
            data={
                "csrf_token": csrf_token,
                "year": "2026",
                "month": "11",
                "activity_date": "2026-11-20",
                "crop": "Paddy",
                "activity": "Field inspection",
                "notes": "Check the north field",
            },
            follow_redirects=True,
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Field inspection", response.data)
        self.assertIn(b"Check the north field", response.data)

        task_match = re.search(
            rb'action="/crop-calendar/(\d+)/delete',
            response.data,
        )
        self.assertIsNotNone(task_match)
        task_id = task_match.group(1).decode("ascii")
        other_csrf_token = self.csrf_token(
            other_browser,
            "/crop-calendar?year=2026&month=11",
        )
        unauthorized_delete = other_browser.post(
            f"/crop-calendar/{task_id}/delete?year=2026&month=11",
            data={"csrf_token": other_csrf_token},
        )
        self.assertEqual(unauthorized_delete.status_code, 404)
        self.assertIn(
            b"Field inspection",
            owner.get("/crop-calendar?year=2026&month=11").data,
        )

        deleted = owner.post(
            f"/crop-calendar/{task_id}/delete?year=2026&month=11",
            data={"csrf_token": csrf_token},
            follow_redirects=True,
        )
        self.assertEqual(deleted.status_code, 200)
        self.assertIn(b"Farm activity removed", deleted.data)
        self.assertNotIn(b"Check the north field", deleted.data)

    def test_crop_calendar_rejects_invalid_date_and_activity(self):
        csrf_token = self.csrf_token(self.client, "/crop-calendar")
        data = {
            "csrf_token": csrf_token,
            "year": "2026",
            "month": "11",
            "activity_date": "not-a-date",
            "crop": "Paddy",
            "activity": "Invented task",
            "notes": "",
        }
        response = self.client.post("/crop-calendar", data=data)
        self.assertEqual(response.status_code, 400)
        self.assertIn(b"Choose an activity from the list", response.data)
        self.assertNotIn(b"Invented task", response.data)

        data["activity_date"] = "1800-01-01"
        data["activity"] = "Harvest"
        response = self.client.post("/crop-calendar", data=data)
        self.assertEqual(response.status_code, 400)
        self.assertIn(b"between 1900 and 2100", response.data)

    def test_settings_preference_is_validated_and_browser_scoped(self):
        client = self.app.test_client()
        initial = client.get("/settings")
        self.assertEqual(initial.status_code, 200)
        self.assertIn(b"Public view", initial.data)
        csrf_token = self.csrf_token(client, "/settings")

        saved = client.post(
            "/settings",
            data={
                "csrf_token": csrf_token,
                "experience": "farmer",
                "language": "kn",
            },
        )
        self.assertEqual(saved.status_code, 200)
        self.assertIn(
            "ನಿಮ್ಮ ಆದ್ಯತೆಯನ್ನು ಈ ಬ್ರೌಸರ್‌ನಲ್ಲಿ ಉಳಿಸಲಾಗಿದೆ".encode("utf-8"),
            saved.data,
        )
        dashboard = client.get("/")
        self.assertIn("ನಿಮ್ಮ ಕೃಷಿ ಕಾರ್ಯಕ್ಷೇತ್ರ".encode("utf-8"), dashboard.data)
        self.assertIn("ಇಳುವರಿ ಮುನ್ಸೂಚನೆ".encode("utf-8"), dashboard.data)
        self.assertIn(b'<html lang="kn">', dashboard.data)

        session_cookie = client.get_cookie("session")
        self.assertIsNotNone(session_cookie)
        another_browser = self.app.test_client()
        another_browser.set_cookie("session", session_cookie.value)
        self.assertIn("ರೈತರ ವೀಕ್ಷಣೆ".encode("utf-8"), another_browser.get("/settings").data)
        self.assertIn(b'value="kn" selected', another_browser.get("/settings").data)
        self.assertIn(b"Public view", self.app.test_client().get("/settings").data)

        invalid = client.post(
            "/settings",
            data={
                "csrf_token": csrf_token,
                "experience": "administrator",
                "language": "kn",
            },
        )
        self.assertEqual(invalid.status_code, 400)
        self.assertIn("ರೈತರ ವೀಕ್ಷಣೆ".encode("utf-8"), invalid.data)
        self.assertIn("ರೈತರ ವೀಕ್ಷಣೆ".encode("utf-8"), client.get("/settings").data)

        invalid_language = client.post(
            "/settings",
            data={
                "csrf_token": csrf_token,
                "experience": "farmer",
                "language": "xx",
            },
        )
        self.assertEqual(invalid_language.status_code, 400)
        self.assertIn("ಇಂಗ್ಲಿಷ್ ಅಥವಾ ಕನ್ನಡ".encode("utf-8"), invalid_language.data)

    def test_farmer_authentication_and_prediction_history_are_user_scoped(self):
        with tempfile.TemporaryDirectory() as directory:
            database_path = Path(directory) / "accounts.sqlite3"
            app = create_app(
                {
                    "TESTING": True,
                    "SECRET_KEY": "account-test",
                    "DATABASE": str(database_path),
                }
            )
            farmer = app.test_client()

            self.assertEqual(farmer.get("/").status_code, 200)
            self.assertEqual(farmer.get("/weather-market").status_code, 200)
            protected = farmer.get("/account")
            self.assertEqual(protected.status_code, 302)
            self.assertTrue(protected.location.endswith("/login"))

            # Existing guest records remain browser-owned and are not claimed
            # by the account created afterward.
            farmer.post("/predict", data=self.prediction_form())
            created = self.register_farmer(farmer, "Farmer@Example.com")
            self.assertEqual(created.status_code, 302)
            login = self.login_farmer(farmer, "farmer@example.com")
            self.assertEqual(login.status_code, 302)
            self.assertIn(
                b"No saved predictions yet",
                farmer.get("/history").data,
            )

            with closing(sqlite3.connect(database_path)) as connection:
                password_hash = connection.execute(
                    "SELECT password_hash FROM users WHERE email = ?",
                    ("farmer@example.com",),
                ).fetchone()[0]
            self.assertNotEqual(password_hash, "secure-test-pass-12")
            self.assertTrue(password_hash.startswith("scrypt:"))

            original_response = farmer.post(
                "/predict",
                data=self.prediction_form(),
            )
            faostat_response = farmer.post(
                "/faostat-predict",
                data={"Year": "2024", "Area": "India", "Item": "Maize"},
            )
            self.assertEqual(original_response.status_code, 200)
            self.assertEqual(faostat_response.status_code, 200)

            history = farmer.get("/history")
            self.assertIn(b"Original Climate Model", history.data)
            self.assertIn(b"FAOSTAT Historical Model", history.data)
            self.assertIn(b"Original six-input model", history.data)
            self.assertIn(b"FAOSTAT official-yield model", history.data)
            india_history = farmer.get("/history?q=India")
            self.assertIn(b"India", india_history.data)
            self.assertNotIn(b"<span>Albania</span>", india_history.data)
            original_only = farmer.get("/history?model=original")
            self.assertIn(b"Albania", original_only.data)
            self.assertNotIn(b"<span>India</span>", original_only.data)

            report_match = re.search(
                rb'href="/prediction-reports/original/(\d+)\.pdf"',
                history.data,
            )
            self.assertIsNotNone(report_match)
            report_path = (
                "/prediction-reports/original/"
                + report_match.group(1).decode("ascii")
                + ".pdf"
            )
            self.assertEqual(farmer.get(report_path).status_code, 200)
            account_page = farmer.get("/account")
            self.assertEqual(account_page.status_code, 200)
            self.assertIn(b"farmer@example.com", account_page.data)
            farmer_dashboard = farmer.get("/")
            self.assertIn(b"Climate-model yield estimate saved", farmer_dashboard.data)
            self.assertIn(b'<strong class="summary-value">2</strong>', farmer_dashboard.data)

            # A different signed-in user cannot see rows or reports belonging
            # to the first user.
            other_farmer = app.test_client()
            self.register_farmer(other_farmer, "other@example.com")
            self.login_farmer(other_farmer, "other@example.com")
            other_history = other_farmer.get("/history")
            self.assertIn(b"No saved predictions yet", other_history.data)
            self.assertNotIn(b"Albania", other_history.data)
            self.assertNotIn(b"<span>India</span>", other_history.data)
            self.assertEqual(other_farmer.get(report_path).status_code, 404)
            other_dashboard = other_farmer.get("/")
            self.assertIn(b'<strong class="summary-value">0</strong>', other_dashboard.data)
            self.assertNotIn(b"Climate-model yield estimate saved", other_dashboard.data)

            # User-owned records survive an app restart with the signed-in
            # session, while the existing model prediction paths still work.
            session_cookie = farmer.get_cookie("session")
            restarted_app = create_app(
                {
                    "TESTING": True,
                    "SECRET_KEY": "account-test",
                    "DATABASE": str(database_path),
                }
            )
            restarted_client = restarted_app.test_client()
            restarted_client.set_cookie("session", session_cookie.value)
            self.assertIn(b"FAOSTAT Historical Model", restarted_client.get("/history").data)
            self.assertEqual(restarted_client.get("/account").status_code, 200)

            logout_token = self.csrf_token(restarted_client, "/")
            logged_out = restarted_client.post(
                "/logout",
                data={"csrf_token": logout_token},
            )
            self.assertEqual(logged_out.status_code, 302)
            self.assertEqual(restarted_client.get("/account").status_code, 302)
            guest_history = restarted_client.get("/history")
            self.assertIn(b"<span>Albania</span>", guest_history.data)
            self.assertNotIn(b"<span>India</span>", guest_history.data)

    def test_language_and_karnataka_location_persist_on_farmer_account(self):
        with tempfile.TemporaryDirectory() as directory:
            app = create_app(
                {
                    "TESTING": True,
                    "SECRET_KEY": "preferences-test",
                    "DATABASE": str(Path(directory) / "preferences.sqlite3"),
                }
            )
            client = app.test_client()
            self.register_farmer(client, "preferences@example.com")
            self.login_farmer(client, "preferences@example.com")

            language_token = self.csrf_token(client, "/")
            saved_language = client.post(
                "/language",
                data={"csrf_token": language_token, "language": "kn"},
            )
            self.assertEqual(saved_language.status_code, 302)
            saved_location = client.post(
                "/location",
                data={
                    "csrf_token": self.csrf_token(client, "/"),
                    "state": "Karnataka",
                    "district": "Raichur",
                    "taluk": "Lingasugur",
                },
            )
            self.assertEqual(saved_location.status_code, 302)
            account = client.get("/account")
            self.assertIn(b"Raichur", account.data)
            self.assertIn(b"Lingasugur", account.data)
            self.assertIn(b'<html lang="kn">', account.data)

            login_token = self.csrf_token(client, "/")
            client.post("/logout", data={"csrf_token": login_token})
            self.login_farmer(client, "preferences@example.com")
            restored_preferences = client.get("/")
            self.assertIn(b'<html lang="kn">', restored_preferences.data)
            self.assertIn(b'value="Raichur"', restored_preferences.data)
            self.assertIn(b'value="Lingasugur"', restored_preferences.data)

    def test_database_backup_cli_copies_persisted_tables(self):
        with tempfile.TemporaryDirectory() as directory:
            database_path = Path(directory) / "source.sqlite3"
            backup_path = Path(directory) / "backups" / "copy.sqlite3"
            app = create_app(
                {
                    "TESTING": True,
                    "SECRET_KEY": "backup-test",
                    "DATABASE": str(database_path),
                }
            )
            client = app.test_client()
            self.register_farmer(client, "backup@example.com")
            result = app.test_cli_runner().invoke(
                args=["backup-db", "--destination", str(backup_path)]
            )
            self.assertEqual(result.exit_code, 0, result.output)
            self.assertTrue(backup_path.is_file())
            with closing(sqlite3.connect(backup_path)) as connection:
                self.assertEqual(
                    connection.execute("SELECT COUNT(*) FROM users").fetchone()[0],
                    1,
                )
                self.assertTrue(
                    connection.execute(
                        "SELECT COUNT(*) FROM sqlite_master "
                        "WHERE type='table' AND name='soil_reports'"
                    ).fetchone()[0]
                )

    def test_prediction_history_is_persisted_and_browser_scoped(self):
        first_browser = self.app.test_client()
        response = first_browser.post("/predict", data=self.prediction_form())
        self.assertEqual(response.status_code, 200)

        history_response = first_browser.get("/history")
        self.assertEqual(history_response.status_code, 200)
        self.assertIn(b"Albania", history_response.data)
        self.assertIn(b"36,613", history_response.data)

        second_browser = self.app.test_client()
        second_history = second_browser.get("/history")
        self.assertEqual(second_history.status_code, 200)
        self.assertIn(b"No saved predictions yet", second_history.data)
        self.assertNotIn(b"Albania", second_history.data)

    def test_prediction_history_survives_app_restart_with_session_cookie(self):
        client = self.app.test_client()
        client.post("/predict", data=self.prediction_form())
        session_cookie = client.get_cookie("session")
        self.assertIsNotNone(session_cookie)

        restarted_app = create_app(
            {
                "TESTING": True,
                "SECRET_KEY": "test-secret-key",
                "DATABASE": self.app.config["DATABASE"],
            }
        )
        restarted_client = restarted_app.test_client()
        restarted_client.set_cookie("session", session_cookie.value)
        history_response = restarted_client.get("/history")

        self.assertEqual(history_response.status_code, 200)
        self.assertIn(b"Albania", history_response.data)
        self.assertIn(b"36,613", history_response.data)

    def test_invalid_prediction_is_not_saved_to_history(self):
        client = self.app.test_client()
        form = self.prediction_form()
        form["Area"] = "Atlantis"
        response = client.post("/predict", data=form)
        self.assertEqual(response.status_code, 400)
        self.assertIn(b"No saved predictions yet", client.get("/history").data)

    def test_prediction_survives_history_database_write_error_with_warning(self):
        with patch(
            "smartagri.routes.save_prediction",
            side_effect=SQLAlchemyError("disk unavailable"),
        ):
            response = self.app.test_client().post(
                "/predict",
                data=self.prediction_form(),
            )
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"36,613", response.data)
        self.assertIn(b"could not be saved to your history", response.data)

    def test_history_database_read_error_is_reported(self):
        with patch(
            "smartagri.routes.list_predictions",
            side_effect=SQLAlchemyError("database unavailable"),
        ):
            response = self.app.test_client().get("/history")
        self.assertEqual(response.status_code, 503)
        self.assertIn(b"history could not be loaded", response.data)

    def test_assistant_returns_curated_answers_with_citations(self):
        response = self.app.test_client().post(
            "/ai-assistant",
            data={"question": "How should I approach soil testing?"},
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"FAO describes soil-information systems", response.data)
        self.assertIn(b"fao.org/global-soil-partnership/soil-data", response.data)
        self.assertIn(b"does not guess nutrient doses", response.data)

        pest_response = self.app.test_client().post(
            "/ai-assistant",
            data={"question": "What should I know about insects?"},
        )
        self.assertEqual(pest_response.status_code, 200)
        self.assertIn(b"integrated pest management (IPM)", pest_response.data)
        self.assertIn(b"Integrated Pest Management", pest_response.data)

    def test_assistant_does_not_invent_answers_for_uncovered_topics(self):
        response = self.app.test_client().post(
            "/ai-assistant",
            data={"question": "What is today's market price for rice?"},
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"No answer was generated", response.data)
        self.assertIn(b"does not invent an answer", response.data)

    def test_assistant_rejects_empty_and_oversized_questions(self):
        client = self.app.test_client()
        empty_response = client.post("/ai-assistant", data={"question": "  "})
        self.assertIn(b"Enter a question", empty_response.data)

        long_response = client.post(
            "/ai-assistant",
            data={"question": "a" * 501},
        )
        self.assertIn(b"500 characters or fewer", long_response.data)

    def test_health_endpoint_and_unknown_routes(self):
        response = self.client.get("/health")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json["yield_model"], "ready")
        self.assertEqual(self.client.get("/not-a-module").status_code, 404)

    def test_incompatible_version_is_rejected_before_unpickling(self):
        with patch("smartagri.model_service.sklearn.__version__", "1.9.1"):
            with patch("smartagri.model_service.pickle.load") as pickle_load:
                with self.assertRaisesRegex(RuntimeError, "require scikit-learn 1.5.1"):
                    load_yield_predictor(Path("not-used"))
                pickle_load.assert_not_called()

    def test_running_environment_matches_artifact_version(self):
        self.assertEqual(sys.version_info[:3], (3, 12, 14))
        self.assertEqual(sklearn.__version__, "1.5.1")

    def test_model_evaluation_validates_and_runs_area_held_out_cv(self):
        rows = []
        for area_index in range(4):
            for observation in range(4):
                rows.append(
                    {
                        "Year": 1990 + observation,
                        "average_rain_fall_mm_per_year": 800 + area_index * 100,
                        "pesticides_tonnes": 10 + observation,
                        "avg_temp": 15 + area_index,
                        "Area": f"Area {area_index}",
                        "Item": "Maize" if observation % 2 else "Rice",
                        "hg/ha_yield": (
                            1000 + area_index * 200 + observation * 50
                        ),
                    }
                )

        scores = evaluate_models(pd.DataFrame(rows), folds=2)
        self.assertEqual(len(scores), 8)
        self.assertIn("Area-held-out", scores[-1].validation)
        self.assertTrue(all(math.isfinite(score.r2_mean) for score in scores))
        with self.assertRaisesRegex(ValueError, "missing required columns"):
            validate_dataset(pd.DataFrame({"Area": ["Area 1"]}), folds=2)

    def test_dataset_eda_profiles_data_without_changing_source(self):
        frame = pd.DataFrame(
            {
                "Unnamed: 0": [0, 1, 2, 3],
                "Area": ["Area A", "Area A", "Area B", "Area B"],
                "Item": ["Maize", "Rice", "Maize", "Rice"],
                "Year": [2000, 2001, 2000, 2001],
                "hg/ha_yield": [1000, 2000, 3000, 4000],
                "average_rain_fall_mm_per_year": [500, 600, 700, 800],
                "pesticides_tonnes": [10, 20, 30, 40],
                "avg_temp": [20, 21, 22, 23],
            }
        )
        original = frame.copy(deep=True)

        result = analyze_dataset(frame)

        self.assertTrue(frame.equals(original))
        self.assertEqual(result.summary["dataset_shape"]["rows"], 4)
        self.assertEqual(result.summary["quality"]["areas"], 2)
        self.assertEqual(result.summary["quality"]["crops"], 2)
        self.assertEqual(result.summary["yield_hg_per_ha"]["mean"], 2500)
        self.assertNotIn("Unnamed: 0", result.data.columns)
        self.assertEqual(result.summary["excluded_index_columns"], ["Unnamed: 0"])

    def test_dataset_eda_rejects_missing_required_columns(self):
        with self.assertRaisesRegex(ValueError, "Missing required columns"):
            analyze_dataset(pd.DataFrame({"Area": ["Area A"]}))

    def test_dataset_eda_creates_standalone_pdf(self):
        frame = pd.DataFrame(
            {
                "Area": ["Area A", "Area A", "Area B", "Area B"],
                "Item": ["Maize", "Rice", "Maize", "Rice"],
                "Year": [2000, 2001, 2000, 2001],
                "hg/ha_yield": [1000, 2000, 3000, 4000],
                "average_rain_fall_mm_per_year": [500, 600, 700, 800],
                "pesticides_tonnes": [10, 20, 30, 40],
                "avg_temp": [20, 21, 22, 23],
            }
        )
        result = analyze_dataset(frame)
        with tempfile.TemporaryDirectory() as output_directory:
            output_path = Path(output_directory)
            save_eda_outputs(result, output_path)
            pdf_path = output_path / "SmartAgri_EDA_Report.pdf"
            pdf_bytes = create_eda_pdf(
                result,
                output_path,
                pdf_path,
                Path("test-yield-dataset.csv"),
            )
            self.assertTrue(pdf_path.is_file())
            self.assertEqual(pdf_bytes[:4], b"%PDF")
            self.assertGreater(pdf_path.stat().st_size, 1000)

    def test_dataset_eda_saves_machine_readable_tables_and_plots(self):
        frame = pd.DataFrame(
            {
                "Area": ["Area A", "Area A", "Area B", "Area B"],
                "Item": ["Maize", "Rice", "Maize", "Rice"],
                "Year": [2000, 2001, 2000, 2001],
                "hg/ha_yield": [1000, 2000, 3000, 4000],
                "average_rain_fall_mm_per_year": [500, 600, 700, 800],
                "pesticides_tonnes": [10, 20, 30, 40],
                "avg_temp": [20, 21, 22, 23],
            }
        )
        result = analyze_dataset(frame)
        expected_files = {
            "dataset_summary.json",
            "column_profile.csv",
            "numeric_summary.csv",
            "area_counts.csv",
            "crop_counts.csv",
            "yield_by_crop.csv",
            "yield_by_area.csv",
            "yield_by_year.csv",
            "numeric_correlations.csv",
            "yield_distribution.png",
            "records_by_crop.png",
            "mean_yield_by_crop.png",
            "top_areas_by_records.png",
            "yield_by_year.png",
            "numeric_correlations.png",
        }

        with tempfile.TemporaryDirectory() as output_directory:
            save_eda_outputs(result, Path(output_directory))

            self.assertEqual(
                {path.name for path in Path(output_directory).iterdir()},
                expected_files,
            )


if __name__ == "__main__":
    unittest.main()
