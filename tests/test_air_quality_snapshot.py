import importlib.util
import json
import sys
import types
from pathlib import Path


class _Decorators:
    @staticmethod
    def write(function):
        return function

    @staticmethod
    def view(function):
        return function


class _UserError(Exception):
    pass


_fake_genlayer = types.ModuleType("genlayer")
_fake_genlayer.gl = types.SimpleNamespace(
    Contract=object,
    public=_Decorators(),
    vm=types.SimpleNamespace(UserError=_UserError),
)
_fake_genlayer.u256 = int
_fake_genlayer.TreeMap = dict

_contract_path = (
    Path(__file__).resolve().parents[1]
    / "contracts"
    / "air_quality_snapshot.py"
)

_previous_genlayer = sys.modules.get("genlayer")
sys.modules["genlayer"] = _fake_genlayer

try:
    _spec = importlib.util.spec_from_file_location(
        "air_quality_snapshot_under_test",
        _contract_path,
    )
    _contract = importlib.util.module_from_spec(_spec)
    _spec.loader.exec_module(_contract)
finally:
    if _previous_genlayer is None:
        sys.modules.pop("genlayer", None)
    else:
        sys.modules["genlayer"] = _previous_genlayer


def _response(pm25=4.6, pm10=6.1, aqi=29):
    return json.dumps(
        {
            "latitude": 50.1,
            "longitude": 8.700001,
            "utc_offset_seconds": 0,
            "timezone": "GMT",
            "current_units": {
                "time": "iso8601",
                "interval": "seconds",
                "pm2_5": "μg/m³",
                "pm10": "μg/m³",
                "us_aqi": "USAQI",
            },
            "current": {
                "time": "2026-12-10T21:00",
                "interval": 3600,
                "pm2_5": pm25,
                "pm10": pm10,
                "us_aqi": aqi,
            },
        },
        ensure_ascii=False,
    )


def test_clean_coordinate_normalizes_decimal_and_zero():
    assert _contract._clean_coordinate(
        " 50.110900 ",
        "Latitude",
    ) == "50.1109"
    assert _contract._clean_coordinate("-0.000", "Longitude") == "0"


def test_clean_coordinate_rejects_invalid_values():
    cases = (
        ("91", "Latitude"),
        ("181", "Longitude"),
        ("north", "Latitude"),
        ("50.1234567", "Latitude"),
        ("", "Longitude"),
    )

    for value, axis in cases:
        try:
            _contract._clean_coordinate(value, axis)
        except _UserError:
            pass
        else:
            raise AssertionError(
                f"Expected invalid coordinate to fail: {value!r}"
            )


def test_valid_timestamp_accepts_api_timestamp():
    assert _contract._valid_timestamp("2026-12-10T21:00")


def test_valid_timestamp_rejects_wrong_format():
    assert not _contract._valid_timestamp("2026-12-10 21:00")
    assert not _contract._valid_timestamp("2026-12-10T21:00:00Z")


def test_extract_snapshot_reads_values_and_grid_coordinates():
    result = _contract._extract_snapshot(
        _response(),
        "50.1109",
        "8.6821",
    )

    assert result == {
        "status": "OK",
        "latitude": "50.1109",
        "longitude": "8.6821",
        "grid_latitude": "50.1",
        "grid_longitude": "8.7",
        "timestamp_utc": "2026-12-10T21:00",
        "pm2_5_ug_m3": "4.6",
        "pm10_ug_m3": "6.1",
        "us_aqi": "29",
        "pm_unit": "μg/m³",
        "aqi_unit": "USAQI",
        "timezone": "UTC",
    }


def test_extract_snapshot_reports_no_data_if_all_metrics_are_null():
    result = _contract._extract_snapshot(
        _response(None, None, None),
        "50.1109",
        "8.6821",
    )

    assert result["status"] == "NO_DATA"
    assert result["timestamp_utc"] == "2026-12-10T21:00"


def test_extract_snapshot_reports_incomplete_if_a_metric_is_missing():
    result = _contract._extract_snapshot(
        _response(None, 6.1, 29),
        "50.1109",
        "8.6821",
    )

    assert result["status"] == "DATA_INCOMPLETE"


def test_extract_snapshot_rejects_wrong_units():
    payload = json.loads(_response())
    payload["current_units"]["pm2_5"] = "ppm"

    assert _contract._extract_snapshot(
        json.dumps(payload),
        "50.1109",
        "8.6821",
    ) is None


def test_extract_snapshot_rejects_non_utc_timezone_offset():
    payload = json.loads(_response())
    payload["utc_offset_seconds"] = 3600

    assert _contract._extract_snapshot(
        json.dumps(payload),
        "50.1109",
        "8.6821",
    ) is None


def test_extract_snapshot_marks_out_of_range_aqi_as_incomplete():
    result = _contract._extract_snapshot(
        _response(4.6, 6.1, 501),
        "50.1109",
        "8.6821",
    )

    assert result["status"] == "DATA_INCOMPLETE"


def test_extract_snapshot_rejects_malformed_json():
    assert _contract._extract_snapshot(
        "{bad json",
        "50.1109",
        "8.6821",
    ) is None


def test_extract_snapshot_rejects_oversized_payload():
    assert _contract._extract_snapshot(
        "x" * 10001,
        "50.1109",
        "8.6821",
    ) is None
