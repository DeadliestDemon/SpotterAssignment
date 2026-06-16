import json
import socket
from types import SimpleNamespace
from urllib.parse import parse_qs, urlparse

from apps.stations.clients import GoogleGeocoderClient


class FakeResponse:
    def __init__(self, payload):
        self.payload = payload
        self.status = 200

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return None

    def read(self):
        return json.dumps(self.payload).encode()


def station():
    return SimpleNamespace(
        opis_truckstop_id="123",
        name="Example Truck Stop",
        address="I-44, EXIT 283 & US-69",
        city="Big Cabin",
        state="OK",
    )


def google_result(latitude=36.53, longitude=-95.22):
    return {
        "status": "OK",
        "results": [
            {
                "geometry": {
                    "location": {
                        "lat": latitude,
                        "lng": longitude,
                    }
                }
            }
        ],
    }


def test_google_geocoder_uses_full_query_and_returns_coordinates(monkeypatch):
    requests = []

    def fake_urlopen(request, timeout):
        requests.append((request, timeout))
        return FakeResponse(google_result())

    monkeypatch.setattr("apps.stations.clients.urlopen", fake_urlopen)

    result = GoogleGeocoderClient(
        api_key="google-key",
        timeout=7,
    ).geocode(station())

    query = parse_qs(urlparse(requests[0][0].full_url).query)
    assert query["address"] == [
        "Example Truck Stop, I-44, EXIT 283 & US-69, Big Cabin, OK, USA"
    ]
    assert query["components"] == ["country:US"]
    assert query["key"] == ["google-key"]
    assert requests[0][1] == 7
    assert result.latitude == 36.53
    assert result.longitude == -95.22
    assert result.succeeded


def test_google_geocoder_uses_address_fallback_after_zero_results(monkeypatch):
    requested_queries = []
    responses = iter(
        [
            {"status": "ZERO_RESULTS", "results": []},
            google_result(),
        ]
    )

    def fake_urlopen(request, timeout):
        requested_queries.append(
            parse_qs(urlparse(request.full_url).query)["address"][0]
        )
        return FakeResponse(next(responses))

    monkeypatch.setattr("apps.stations.clients.urlopen", fake_urlopen)

    result = GoogleGeocoderClient(api_key="google-key").geocode(station())

    assert requested_queries == [
        "Example Truck Stop, I-44, EXIT 283 & US-69, Big Cabin, OK, USA",
        "I-44, EXIT 283 & US-69, Big Cabin, OK, USA",
    ]
    assert result.succeeded


def test_google_geocoder_handles_timeout(monkeypatch):
    def fake_urlopen(request, timeout):
        raise socket.timeout()

    monkeypatch.setattr("apps.stations.clients.urlopen", fake_urlopen)

    result = GoogleGeocoderClient(api_key="google-key").geocode(station())

    assert not result.succeeded
    assert result.error == "Geocoder request timed out"


def test_google_geocoder_stops_on_quota_limit(monkeypatch):
    def fake_urlopen(request, timeout):
        return FakeResponse(
            {
                "status": "OVER_QUERY_LIMIT",
                "error_message": "Quota exceeded",
                "results": [],
            }
        )

    monkeypatch.setattr("apps.stations.clients.urlopen", fake_urlopen)

    result = GoogleGeocoderClient(api_key="google-key").geocode(station())

    assert not result.succeeded
    assert result.quota_exceeded
    assert result.error == "Quota exceeded"


def test_google_geocoder_returns_request_denied_as_fatal_error(monkeypatch):
    def fake_urlopen(request, timeout):
        return FakeResponse(
            {
                "status": "REQUEST_DENIED",
                "error_message": "API key is not authorized",
                "results": [],
            }
        )

    monkeypatch.setattr("apps.stations.clients.urlopen", fake_urlopen)

    result = GoogleGeocoderClient(api_key="google-key").geocode(station())

    assert not result.succeeded
    assert not result.quota_exceeded
    assert result.fatal_error
    assert result.error == "API key is not authorized"


def test_google_geocodes_request_location_once(monkeypatch):
    requests = []

    def fake_urlopen(request, timeout):
        requests.append(request)
        return FakeResponse(google_result(41.8781, -87.6298))

    monkeypatch.setattr("apps.stations.clients.urlopen", fake_urlopen)

    result = GoogleGeocoderClient(api_key="google-key").geocode_location(
        "Chicago, IL"
    )

    assert len(requests) == 1
    query = parse_qs(urlparse(requests[0].full_url).query)
    assert query["address"] == ["Chicago, IL, USA"]
    assert query["components"] == ["country:US"]
    assert result.latitude == 41.8781
    assert result.longitude == -87.6298
