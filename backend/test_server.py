import datetime as dt
import io
import os
import urllib.error
import unittest
from unittest.mock import Mock, patch

from server import (
    APIError,
    EarthdataRedirectHandler,
    RequestHandler,
    analyze_rainfall,
    accumulate_model,
    accumulate_rates,
    build_recent_intensity_series,
    build_scalar_expression,
    choose_analysis_end,
    iso_utc,
    nearest_axis_index,
    opendap_ascii_url,
    parse_ascii_values,
    parse_precipitation_schema,
    validate_end_date,
    validate_location,
)


class HttpResponseTests(unittest.TestCase):
    def test_client_disconnect_during_response_write_does_not_trigger_a_second_response(self):
        handler = object.__new__(RequestHandler)
        handler.send_response = Mock()
        handler.send_header = Mock()
        handler.end_headers = Mock()
        handler.wfile = Mock()
        handler.wfile.write.side_effect = ConnectionAbortedError(10053, "client disconnected")
        handler.close_connection = False

        with patch("server.analyze_rainfall", return_value={"ok": True}) as analyze:
            handler._serve_analysis({"lat": ["13.0"], "lon": ["80.2"]})

        self.assertTrue(handler.close_connection)
        analyze.assert_called_once_with(13.0, 80.2, "Selected location", None)
        handler.send_response.assert_called_once_with(200)
        handler.wfile.write.assert_called_once_with(b'{"ok": true}')


class ModelReadinessRouteTests(unittest.TestCase):
    def test_readiness_route_returns_the_backend_status_without_a_prediction(self):
        handler = object.__new__(RequestHandler)
        handler.path = "/api/model/readiness"
        handler._send_json = Mock()
        status = {
            "status": "awaiting_validated_labels",
            "predictions_enabled": False,
            "prediction": None,
        }

        with patch("server.get_model_readiness", return_value=status):
            handler.do_GET()

        handler._send_json.assert_called_once_with(200, status)


class RainfallCalculationTests(unittest.TestCase):
    def test_rate_is_converted_to_30_minute_accumulation_before_sum(self):
        end = dt.datetime(2026, 12, 24, 12, tzinfo=dt.timezone.utc)
        start = end - dt.timedelta(hours=24)
        intervals = {
            start + dt.timedelta(minutes=30 * index): 2.0
            for index in range(48)
        }
        result = accumulate_rates(intervals, end, 24)
        self.assertEqual(result["value_mm"], 48.0)
        self.assertEqual(result["available_intervals"], 48)
        self.assertTrue(result["complete"])

    def test_missing_satellite_intervals_are_not_summed_as_zero(self):
        end = dt.datetime(2026, 12, 24, 12, tzinfo=dt.timezone.utc)
        start = end - dt.timedelta(hours=24)
        intervals = {
            start + dt.timedelta(minutes=30 * index): 2.0
            for index in range(48)
        }
        intervals[start + dt.timedelta(minutes=30 * 17)] = None
        result = accumulate_rates(intervals, end, 24)
        self.assertIsNone(result["value_mm"])
        self.assertAlmostEqual(result["coverage_fraction"], 47 / 48, places=4)
        self.assertFalse(result["complete"])

    def test_model_precipitation_is_summed_as_hourly_amounts(self):
        end = dt.datetime(2026, 12, 24, 12, tzinfo=dt.timezone.utc)
        start = end - dt.timedelta(hours=24)
        model = {start + dt.timedelta(hours=index): 1.25 for index in range(1, 25)}
        result = accumulate_model(model, end, 24)
        self.assertEqual(result["value_mm"], 30.0)
        self.assertEqual(result["available_hours"], 24)

    def test_missing_model_hour_does_not_become_zero(self):
        end = dt.datetime(2026, 12, 24, 12, tzinfo=dt.timezone.utc)
        start = end - dt.timedelta(hours=24)
        model = {start + dt.timedelta(hours=index): 1.0 for index in range(1, 25)}
        model[start + dt.timedelta(hours=7)] = None
        result = accumulate_model(model, end, 24)
        self.assertIsNone(result["value_mm"])
        self.assertFalse(result["complete"])

    def test_recent_series_keeps_exact_windows_and_missing_slots(self):
        end = dt.datetime(2026, 12, 24, 0, tzinfo=dt.timezone.utc)
        start = end - dt.timedelta(days=1)
        rate_by_start = {}
        granules = []
        missing_index = 10
        for index in range(48):
            interval_start = start + dt.timedelta(minutes=30 * index)
            rate_by_start[interval_start] = 0.0 if index == 0 else 1.0
            if index != missing_index:
                granules.append(
                    {
                        "start": iso_utc(interval_start),
                        "end": iso_utc(
                            interval_start + dt.timedelta(minutes=30) - dt.timedelta(milliseconds=1)
                        ),
                    }
                )
        rate_by_start[start + dt.timedelta(minutes=30 * missing_index)] = None

        series = build_recent_intensity_series(rate_by_start, granules, {}, end)

        self.assertEqual(len(series), 48)
        self.assertEqual(series[0]["time_start_utc"], iso_utc(start))
        self.assertEqual(series[-1]["time_start_utc"], iso_utc(end - dt.timedelta(minutes=30)))
        self.assertEqual(series[0]["rate_mm_per_hour"], 0.0)
        self.assertFalse(series[0]["missing"])
        self.assertTrue(series[missing_index]["missing"])
        self.assertIsNone(series[missing_index]["rate_mm_per_hour"])

    def test_opendap_ascii_scalar_and_axis_values_are_parsed(self):
        axis_text = "Dataset { Float32 Grid/lat[lat = 2]; }\n----------------\nGrid/lat\n[0] 13.05\n[1] 12.95\n"
        scalar_text = "Dataset { Float32 Grid/precipitationCal; }\n----------------\nGrid/precipitationCal\n[0][1][2] 3.25\n"
        assigned_scalar_text = "Dataset { Float32 Grid/precipitationCal; }\n----------------\nGrid/precipitationCal[0][1][2] = 3.25;\n"
        current_axis_text = "Dataset: granule /Grid/lat, -89.95, -89.85, 13.05"
        current_scalar_text = (
            "Dataset: granule /Grid/precipitation.lat, 13.05 "
            "/Grid/precipitation.precipitation[/Grid/precipitation.time=123]"
            "[/Grid/precipitation.lon=80.25], 3.25"
        )
        self.assertEqual(parse_ascii_values(axis_text), [13.05, 12.95])
        self.assertEqual(parse_ascii_values(scalar_text), [3.25])
        self.assertEqual(parse_ascii_values(assigned_scalar_text), [3.25])
        self.assertEqual(parse_ascii_values(current_axis_text), [-89.95, -89.85, 13.05])
        self.assertEqual(parse_ascii_values(current_scalar_text), [3.25])

    def test_schema_drives_array_index_order(self):
        dds = (
            "Dataset { Grid { Array: Float32 precipitation[time = 1][lon = 3600][lat = 1800]; "
            "Maps: Float32 lat[lat = 1800]; Float32 lon[lon = 3600]; "
            "} /Grid/precipitation; }"
        )
        variable, dimensions = parse_precipitation_schema(dds)
        self.assertEqual(variable, "Grid/precipitation")
        self.assertEqual(
            build_scalar_expression(variable, dimensions, 769, 803),
            "Grid/precipitation[0][803][769]",
        )

    def test_calibrated_rate_variable_is_preferred_when_present(self):
        dds = (
            "Dataset { Float32 Grid/precipitation[time = 1][lon = 4][lat = 3]; "
            "Float32 Grid/precipitationCal[time = 1][lon = 4][lat = 3]; }"
        )
        variable, _ = parse_precipitation_schema(dds)
        self.assertEqual(variable, "Grid/precipitationCal")

    def test_opendap_constraint_brackets_are_url_encoded(self):
        url = opendap_ascii_url("https://example.nasa.gov/granule", "Grid/precipitation[0][12][34]")
        self.assertIn("?/Grid/precipitation", url)
        self.assertIn("%5B0%5D%5B12%5D%5B34%5D", url)
        self.assertNotIn("[", url)

    def test_bearer_auth_is_removed_on_redirect_outside_https_earthdata(self):
        handler = EarthdataRedirectHandler()
        request = urllib.request.Request(
            "https://opendap.earthdata.nasa.gov/granule.dds",
            headers={"Authorization": "Bearer not-a-real-token"},
        )
        nasa_redirect = handler.redirect_request(
            request, None, 302, "Found", {}, "https://urs.earthdata.nasa.gov/authorize"
        )
        external_redirect = handler.redirect_request(
            request, None, 302, "Found", {}, "https://storage.example.net/object"
        )
        downgrade_redirect = handler.redirect_request(
            request, None, 302, "Found", {}, "http://opendap.earthdata.nasa.gov/object"
        )
        self.assertEqual(nasa_redirect.get_header("Authorization"), "Bearer not-a-real-token")
        self.assertIsNone(external_redirect.get_header("Authorization"))
        self.assertIsNone(downgrade_redirect.get_header("Authorization"))

    def test_protected_storage_denial_is_not_reported_as_bad_token(self):
        response = io.BytesIO(b'Error { message = "Failed to read the DMR++ from S3"; }')
        error = urllib.error.HTTPError(
            "https://opendap.earthdata.nasa.gov/granule.ascii", 403, "Forbidden", {}, response
        )
        with patch("server.urllib.request.build_opener") as build_opener:
            build_opener.return_value.open.side_effect = error
            with self.assertRaises(APIError) as raised:
                from server import fetch_text
                fetch_text("https://opendap.earthdata.nasa.gov/granule.ascii", "configured-token")
        self.assertEqual(raised.exception.status, 502)
        self.assertIn("protected storage", raised.exception.message)

    def test_analysis_window_ends_at_the_latest_complete_hour_boundary(self):
        granule = {
            "start": "2026-12-24T23:30:00Z",
            "end": "2026-12-24T23:59:59.999Z",
        }
        end, latest = choose_analysis_end([granule], None)
        self.assertEqual(end, dt.datetime(2026, 12, 25, 0, tzinfo=dt.timezone.utc))
        self.assertEqual(latest, granule)

    def test_coordinate_index_uses_returned_axis_values(self):
        self.assertEqual(nearest_axis_index([13.15, 13.05, 12.95], 13.08), 1)
        self.assertEqual(nearest_axis_index([359.95, 0.05, 0.15], -0.02, True), 0)

    def test_out_of_region_coordinates_are_rejected(self):
        with self.assertRaises(APIError):
            validate_location(20.0, 80.0)

    def test_date_range_validation(self):
        now = dt.datetime(2026, 12, 24, tzinfo=dt.timezone.utc)
        self.assertEqual(validate_end_date("2026-12-20", now), dt.date(2026, 12, 20))
        with self.assertRaises(APIError):
            validate_end_date("2027-01-01", now)
        with self.assertRaises(APIError):
            validate_end_date("not-a-date", now)

    @patch.dict(os.environ, {}, clear=True)
    def test_numeric_nasa_analysis_requires_a_backend_earthdata_token(self):
        with self.assertRaises(APIError) as raised:
            analyze_rainfall(10.8, 78.7, "Tiruchirappalli")
        self.assertEqual(raised.exception.status, 503)
        self.assertIn("NASA_EARTHDATA_TOKEN", raised.exception.message)


if __name__ == "__main__":
    unittest.main()
