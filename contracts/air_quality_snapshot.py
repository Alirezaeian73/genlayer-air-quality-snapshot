# { "Depends": "py-genlayer:1jb45aa8ynh2a9c9xn3b7qqh8sm5q93hwfp7jqmwsfhh8jpz09h6" }

from genlayer import *
import hashlib
import json
import re


MAX_RESPONSE_LENGTH = 10000


def _json(value) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"))


def _clean_coordinate(value: str, axis: str) -> str:
    if not isinstance(value, str):
        raise gl.vm.UserError(axis + " must be text")

    coordinate = value.strip()
    if re.fullmatch(r"-?\d{1,3}(?:\.\d{1,6})?", coordinate) is None:
        raise gl.vm.UserError(
            axis + " must be a decimal coordinate with up to six places"
        )

    numeric = float(coordinate)
    limit = 90 if axis == "Latitude" else 180
    if numeric < -limit or numeric > limit:
        raise gl.vm.UserError(axis + " is outside the valid range")

    normalized = format(numeric, ".6f").rstrip("0").rstrip(".")
    if normalized in ("", "-0"):
        normalized = "0"
    return normalized


def _number_text(value, minimum: float, maximum: float):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    if value < minimum or value > maximum:
        return None

    text = format(float(value), ".3f").rstrip("0").rstrip(".")
    if text in ("", "-0"):
        return "0"
    return text


def _valid_timestamp(value) -> bool:
    return (
        isinstance(value, str)
        and re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}", value)
        is not None
    )


def _extract_snapshot(payload_text: str, latitude: str, longitude: str):
    if (
        not isinstance(payload_text, str)
        or not payload_text.strip()
        or len(payload_text) > MAX_RESPONSE_LENGTH
    ):
        return None

    try:
        payload = json.loads(payload_text)
    except Exception:
        return None

    if not isinstance(payload, dict) or payload.get("error") is True:
        return None

    current = payload.get("current")
    units = payload.get("current_units")
    if not isinstance(current, dict) or not isinstance(units, dict):
        return None

    if units.get("pm2_5") != "μg/m³":
        return None
    if units.get("pm10") != "μg/m³":
        return None
    if units.get("us_aqi") != "USAQI":
        return None

    timestamp = current.get("time")
    interval = current.get("interval")
    timezone = payload.get("timezone")
    utc_offset = payload.get("utc_offset_seconds")

    if not _valid_timestamp(timestamp):
        return None
    if isinstance(interval, bool) or interval != 3600:
        return None
    if timezone not in ("GMT", "UTC") or utc_offset != 0:
        return None

    grid_latitude = _number_text(payload.get("latitude"), -90, 90)
    grid_longitude = _number_text(payload.get("longitude"), -180, 180)
    if grid_latitude is None or grid_longitude is None:
        return None

    raw_pm25 = current.get("pm2_5")
    raw_pm10 = current.get("pm10")
    raw_aqi = current.get("us_aqi")

    if raw_pm25 is None and raw_pm10 is None and raw_aqi is None:
        return {
            "status": "NO_DATA",
            "latitude": latitude,
            "longitude": longitude,
            "grid_latitude": grid_latitude,
            "grid_longitude": grid_longitude,
            "timestamp_utc": timestamp,
            "timezone": "UTC",
        }

    pm25 = _number_text(raw_pm25, 0, 2000)
    pm10 = _number_text(raw_pm10, 0, 2000)
    us_aqi = _number_text(raw_aqi, 0, 500)

    if pm25 is None or pm10 is None or us_aqi is None:
        return {
            "status": "DATA_INCOMPLETE",
            "latitude": latitude,
            "longitude": longitude,
            "grid_latitude": grid_latitude,
            "grid_longitude": grid_longitude,
            "timestamp_utc": timestamp,
            "timezone": "UTC",
        }

    return {
        "status": "OK",
        "latitude": latitude,
        "longitude": longitude,
        "grid_latitude": grid_latitude,
        "grid_longitude": grid_longitude,
        "timestamp_utc": timestamp,
        "pm2_5_ug_m3": pm25,
        "pm10_ug_m3": pm10,
        "us_aqi": us_aqi,
        "pm_unit": "μg/m³",
        "aqi_unit": "USAQI",
        "timezone": "UTC",
    }


class AirQualitySnapshot(gl.Contract):
    record_count: u256
    records: TreeMap[u256, str]

    def __init__(self):
        self.record_count = 0
        self.records = TreeMap()

    @gl.public.write
    def record_snapshot(self, latitude: str, longitude: str) -> u256:
        latitude = _clean_coordinate(latitude, "Latitude")
        longitude = _clean_coordinate(longitude, "Longitude")

        source_url = (
            "https://air-quality-api.open-meteo.com/v1/air-quality"
            "?latitude="
            + latitude
            + "&longitude="
            + longitude
            + "&current=pm2_5,pm10,us_aqi"
            + "&timezone=UTC"
        )

        def evaluate_source() -> str:
            try:
                response = gl.nondet.web.get(source_url)
                response_text = response.body.decode("utf-8")
            except Exception:
                return _json({"status": "SOURCE_UNAVAILABLE"})

            snapshot = _extract_snapshot(response_text, latitude, longitude)
            if snapshot is None:
                return _json({"status": "EXTRACTION_UNCLEAR"})

            snapshot["source_sha256"] = hashlib.sha256(
                response_text.encode("utf-8")
            ).hexdigest()
            return _json(snapshot)

        principle = (
            "Independently inspect the returned Open-Meteo air-quality JSON. Both "
            "results must agree on status. For status OK, require exact agreement "
            "on requested coordinates, returned grid coordinates, UTC timestamp, "
            "PM2.5, PM10, US AQI, units, and timezone. For NO_DATA or DATA_INCOMPLETE, "
            "require agreement on coordinates, grid coordinates, timestamp, and "
            "timezone. Ignore response hash differences only when all required "
            "facts agree. Do not infer or invent air-quality values."
        )

        consensus_output = gl.eq_principle.prompt_comparative(
            evaluate_source,
            principle=principle,
        )

        try:
            if isinstance(consensus_output, str):
                observed = json.loads(consensus_output)
            elif isinstance(consensus_output, dict):
                observed = consensus_output
            else:
                observed = {"status": "EXTRACTION_UNCLEAR"}
        except Exception:
            observed = {"status": "EXTRACTION_UNCLEAR"}

        status = "UNCLEAR"
        grid_latitude = ""
        grid_longitude = ""
        timestamp = ""
        pm25 = ""
        pm10 = ""
        us_aqi = ""
        source_sha256 = ""

        if isinstance(observed, dict):
            observed_status = observed.get("status")

            if observed_status == "SOURCE_UNAVAILABLE":
                status = "SOURCE_UNAVAILABLE"

            elif (
                observed_status in ("NO_DATA", "DATA_INCOMPLETE")
                and observed.get("latitude") == latitude
                and observed.get("longitude") == longitude
                and isinstance(observed.get("grid_latitude"), str)
                and isinstance(observed.get("grid_longitude"), str)
                and _valid_timestamp(observed.get("timestamp_utc"))
                and observed.get("timezone") == "UTC"
            ):
                status = observed_status
                grid_latitude = observed.get("grid_latitude", "")
                grid_longitude = observed.get("grid_longitude", "")
                timestamp = observed.get("timestamp_utc", "")
                source_sha256 = observed.get("source_sha256", "")

            elif (
                observed_status == "OK"
                and observed.get("latitude") == latitude
                and observed.get("longitude") == longitude
                and isinstance(observed.get("grid_latitude"), str)
                and isinstance(observed.get("grid_longitude"), str)
                and _valid_timestamp(observed.get("timestamp_utc"))
                and observed.get("timezone") == "UTC"
                and observed.get("pm_unit") == "μg/m³"
                and observed.get("aqi_unit") == "USAQI"
                and isinstance(observed.get("pm2_5_ug_m3"), str)
                and isinstance(observed.get("pm10_ug_m3"), str)
                and isinstance(observed.get("us_aqi"), str)
                and re.fullmatch(
                    r"\d+(?:\.\d+)?",
                    observed.get("pm2_5_ug_m3", ""),
                ) is not None
                and re.fullmatch(
                    r"\d+(?:\.\d+)?",
                    observed.get("pm10_ug_m3", ""),
                ) is not None
                and re.fullmatch(
                    r"\d+(?:\.\d+)?",
                    observed.get("us_aqi", ""),
                ) is not None
            ):
                status = "RECORDED"
                grid_latitude = observed.get("grid_latitude", "")
                grid_longitude = observed.get("grid_longitude", "")
                timestamp = observed.get("timestamp_utc", "")
                pm25 = observed.get("pm2_5_ug_m3", "")
                pm10 = observed.get("pm10_ug_m3", "")
                us_aqi = observed.get("us_aqi", "")
                source_sha256 = observed.get("source_sha256", "")

        record_id = self.record_count
        record = {
            "id": int(record_id),
            "status": status,
            "latitude": latitude,
            "longitude": longitude,
            "grid_latitude": grid_latitude,
            "grid_longitude": grid_longitude,
            "timestamp_utc": timestamp,
            "pm2_5_ug_m3": pm25,
            "pm10_ug_m3": pm10,
            "us_aqi": us_aqi,
            "pm_unit": "μg/m³",
            "aqi_unit": "USAQI",
            "timezone": "UTC",
            "source_name": "Open-Meteo Air Quality API",
            "source_url": source_url,
            "source_sha256": source_sha256,
            "notice": (
                "These are model-based air-quality estimates, not measurements from "
                "a local sensor or official monitoring station. Values may differ "
                "from local conditions. This record is informational and is not "
                "medical advice."
            ),
        }

        self.records[record_id] = _json(record)
        self.record_count += 1
        return record_id

    @gl.public.view
    def get_record(self, record_id: u256) -> str:
        return self.records.get(record_id, "")

    @gl.public.view
    def get_record_count(self) -> u256:
        return self.record_count
