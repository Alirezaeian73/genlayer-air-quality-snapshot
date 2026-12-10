# AirQualitySnapshot

AirQualitySnapshot stores a current air-quality snapshot for selected coordinates using the Open-Meteo Air Quality API.

The returned values are model-based estimates. They are not measurements from a local sensor or official monitoring station.

## Measurements

- `pm2_5_ug_m3`: PM2.5 concentration in micrograms per cubic meter.
- `pm10_ug_m3`: PM10 concentration in micrograms per cubic meter.
- `us_aqi`: US Air Quality Index value.
- `grid_latitude` and `grid_longitude`: Coordinates of the API's returned grid cell. These may differ from the requested coordinates.

## How it works

1. The caller supplies latitude and longitude.
2. The contract requests PM2.5, PM10, and US AQI from Open-Meteo.
3. Independent evaluations compare the requested coordinates, returned grid coordinates, timestamp, values, units, and timezone.
4. The contract stores the result, source URL, and response SHA-256 on-chain.

## Possible results

- `RECORDED`: All three values were returned and stored.
- `NO_DATA`: The source returned no values for the requested metrics.
- `DATA_INCOMPLETE`: One or more requested values were missing or outside the accepted range.
- `SOURCE_UNAVAILABLE`: The API could not be reached.
- `UNCLEAR`: The response could not be reliably interpreted.

## Contract interface

### `record_snapshot(latitude, longitude)`

Fetches and stores a snapshot. The function returns the record ID.

Example inputs:

    latitude: 50.1109
    longitude: 8.6821

### `get_record(record_id)`

Returns the stored record as a JSON string.

### `get_record_count()`

Returns the number of stored records.

## Data source

Open-Meteo Air Quality API:

`https://air-quality-api.open-meteo.com/v1/air-quality`

The contract requests current PM2.5, PM10, and US AQI values in UTC. Open-Meteo uses modeled data; values can differ from local conditions and sensor readings.

## Deployment and live check

- Contract address: [`0xa31f8578399681C49B8cA5E1581d3087bbB319c5`](https://explorer-studio.genlayer.com/address/0xa31f8578399681C49B8cA5E1581d3087bbB319c5)
- Deployment transaction: [`0x6a95f7934d468410547336039921ee5d6e7e0c2c04042346df4d281eb9960291`](https://explorer-studio.genlayer.com/tx/0x6a95f7934d468410547336039921ee5d6e7e0c2c04042346df4d281eb9960291)
- Live snapshot transaction: [`0x28fdf009a99f110e8055330fa185e3b77c83188364c0e74676bb7bc7ec848924`](https://explorer-studio.genlayer.com/tx/0x28fdf009a99f110e8055330fa185e3b77c83188364c0e74676bb7bc7ec848924)

The live example requested coordinates `50.1109, 8.6821`. The API returned grid coordinates `50.1, 8.7`, PM2.5 of `4.6 μg/m³`, PM10 of `6.1 μg/m³`, and US AQI of `29`. The record ID is `0`. The source response SHA-256 is `abf6a863f9ad01bb241f2d15fe48954299be7b20502f2753d3ea734efc9231dd`.

## Run local tests

    python -m pip install -r requirements-dev.txt
    python -m pytest -q

## Disclaimer

This project provides informational, model-based estimates. It is not a medical tool, health advisory, or substitute for local monitoring data.
