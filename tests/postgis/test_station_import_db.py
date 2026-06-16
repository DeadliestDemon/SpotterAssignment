from decimal import Decimal
from io import StringIO

import pytest
from django.conf import settings

if "apps.stations" not in settings.INSTALLED_APPS:
    pytest.skip("PostGIS integration settings are not active", allow_module_level=True)

from django.contrib.gis.geos import Point
from django.core.management import call_command
from django.db import IntegrityError, connection, transaction
from django.test.utils import CaptureQueriesContext

from apps.stations.dtos import GeocodeResult
from apps.stations.geocoding import GeocodingService
from apps.stations.models import FuelStation
from apps.stations.route_queries import StationRouteService

pytestmark = pytest.mark.django_db(transaction=True)

CSV_HEADER = (
    "OPIS Truckstop ID,Truckstop Name,Address,City,State,Rack ID,Retail Price\n"
)


def write_csv(tmp_path, rows):
    csv_path = tmp_path / "fuel-prices.csv"
    csv_path.write_text(CSV_HEADER + "".join(rows), encoding="utf-8")
    return csv_path


def test_import_is_idempotent_and_preserves_geocoded_location(tmp_path):
    first_csv = write_csv(
        tmp_path,
        [
            '123,Example Stop,I-44 EXIT 283,Big Cabin,OK,307,3.489\n',
            '123,Example Truck Stop,"I-44, EXIT 283 & US-69",Big Cabin,OK,307,3.399\n',
            '123,Ignored Price,I-44 EXIT 283,Big Cabin,OK,307,invalid\n',
        ],
    )

    call_command("import_fuel_stations", first_csv, stdout=StringIO())

    station = FuelStation.objects.get(opis_truckstop_id="123")
    assert FuelStation.objects.count() == 1
    assert station.pk == "123"
    assert station.name == "Example Truck Stop"
    assert station.address == "I-44, EXIT 283 & US-69"
    assert station.retail_price == Decimal("3.399")
    assert station.geocode_status == "PENDING"

    station.latitude = 36.53
    station.longitude = -95.22
    station.location = Point(-95.22, 36.53, srid=4326)
    station.geocode_status = "GEOCODED"
    station.save()

    second_csv = write_csv(
        tmp_path,
        [
            '123,Example Truck Stop and Travel Center,"I-44, EXIT 283 & US-69 near Main Street",Big Cabin,OK,307,3.500\n',
        ],
    )

    call_command("import_fuel_stations", second_csv, stdout=StringIO())
    call_command("import_fuel_stations", second_csv, stdout=StringIO())

    station.refresh_from_db()
    assert FuelStation.objects.count() == 1
    assert station.name == "Example Truck Stop and Travel Center"
    assert station.address == "I-44, EXIT 283 & US-69 near Main Street"
    assert station.retail_price == Decimal("3.500")
    assert station.latitude == 36.53
    assert station.longitude == -95.22
    assert station.location.equals(Point(-95.22, 36.53, srid=4326))
    assert station.geocode_status == "GEOCODED"


def test_import_skips_new_station_when_all_prices_are_invalid(tmp_path):
    csv_path = write_csv(
        tmp_path,
        [
            "invalid-1,Invalid Price Stop,Main Street,Tulsa,OK,307,invalid\n",
            "invalid-1,Invalid Price Stop,Longer Main Street,Tulsa,OK,307,\n",
        ],
    )

    output = StringIO()
    call_command("import_fuel_stations", csv_path, stdout=output)

    assert not FuelStation.objects.filter(pk="invalid-1").exists()
    assert "1 skipped" in output.getvalue()


def test_reimport_does_not_duplicate_station(tmp_path):
    csv_path = write_csv(
        tmp_path,
        [
            "repeat-1,Repeat Stop,Main Street,Tulsa,OK,307,3.100\n",
        ],
    )

    call_command("import_fuel_stations", csv_path, stdout=StringIO())
    call_command("import_fuel_stations", csv_path, stdout=StringIO())

    assert FuelStation.objects.filter(pk="repeat-1").count() == 1


def test_opis_id_is_unique():
    fields = {
        "opis_truckstop_id": "123",
        "name": "Example",
        "address": "Main Street",
        "city": "Tulsa",
        "state": "OK",
        "retail_price": Decimal("3.100"),
    }
    FuelStation.objects.create(**fields)
    assert FuelStation.objects.get(pk="123").opis_truckstop_id == "123"

    with pytest.raises(IntegrityError), transaction.atomic():
        FuelStation.objects.create(**fields)


def test_location_has_a_spatial_index():
    with connection.cursor() as cursor:
        constraints = connection.introspection.get_constraints(
            cursor,
            FuelStation._meta.db_table,
        )

    assert any(
        details["index"] and "location" in details["columns"]
        for details in constraints.values()
    )


def test_geocoding_processes_pending_stations_only_once():
    pending_success = FuelStation.objects.create(
        opis_truckstop_id="success",
        name="Successful Stop",
        address="1 Main Street",
        city="Tulsa",
        state="OK",
        retail_price=Decimal("3.100"),
    )
    pending_failure = FuelStation.objects.create(
        opis_truckstop_id="failure",
        name="Failed Stop",
        address="2 Main Street",
        city="Tulsa",
        state="OK",
        retail_price=Decimal("3.200"),
    )
    already_geocoded = FuelStation.objects.create(
        opis_truckstop_id="existing",
        name="Existing Stop",
        address="3 Main Street",
        city="Tulsa",
        state="OK",
        retail_price=Decimal("3.300"),
        latitude=36.15,
        longitude=-95.99,
        location=Point(-95.99, 36.15, srid=4326),
        geocode_status=FuelStation.GeocodeStatus.GEOCODED,
    )
    FuelStation.objects.create(
        opis_truckstop_id="already-failed",
        name="Already Failed Stop",
        address="4 Main Street",
        city="Tulsa",
        state="OK",
        retail_price=Decimal("3.400"),
        geocode_status=FuelStation.GeocodeStatus.FAILED,
    )
    FuelStation.objects.create(
        opis_truckstop_id="already-processing",
        name="Already Processing Stop",
        address="5 Main Street",
        city="Tulsa",
        state="OK",
        retail_price=Decimal("3.500"),
        geocode_status=FuelStation.GeocodeStatus.PROCESSING,
    )

    class FakeGeocoder:
        def __init__(self):
            self.calls = []

        def geocode(self, station):
            self.calls.append(station.pk)
            if station.pk == pending_success.pk:
                return GeocodeResult(latitude=36.53, longitude=-95.22)
            return GeocodeResult(error="No result")

    geocoder = FakeGeocoder()
    service = GeocodingService(geocoder, batch_size=1)

    first_result = service.geocode_pending()
    second_result = service.geocode_pending()

    pending_success.refresh_from_db()
    pending_failure.refresh_from_db()
    already_geocoded.refresh_from_db()
    assert geocoder.calls == ["failure", "success"]
    assert first_result.jobs == 2
    assert first_result.geocoded == 1
    assert first_result.failed == 1
    assert second_result.jobs == 0
    assert second_result.geocoded == 0
    assert second_result.failed == 0
    assert pending_success.geocode_status == FuelStation.GeocodeStatus.GEOCODED
    assert pending_success.latitude == 36.53
    assert pending_success.longitude == -95.22
    assert pending_success.location.equals(Point(-95.22, 36.53, srid=4326))
    assert pending_failure.geocode_status == FuelStation.GeocodeStatus.FAILED
    assert pending_failure.location is None
    assert already_geocoded.latitude == 36.15


def test_geocoder_receives_longest_address_selected_by_import(tmp_path):
    csv_path = write_csv(
        tmp_path,
        [
            "longest-1,Example Stop,I-44 EXIT 283,Big Cabin,OK,307,3.499\n",
            'longest-1,Example Stop,"I-44, EXIT 283 & US-69",Big Cabin,OK,307,3.399\n',
        ],
    )
    call_command("import_fuel_stations", csv_path, stdout=StringIO())

    class AddressCapturingGeocoder:
        def __init__(self):
            self.addresses = []

        def geocode(self, station):
            self.addresses.append(station.address)
            return GeocodeResult(latitude=36.53, longitude=-95.22)

    geocoder = AddressCapturingGeocoder()

    GeocodingService(geocoder).geocode_pending()

    assert geocoder.addresses == ["I-44, EXIT 283 & US-69"]


def test_geocoding_stops_and_restores_pending_status_when_quota_is_exceeded():
    first = FuelStation.objects.create(
        opis_truckstop_id="first",
        name="First Stop",
        address="1 Main Street",
        city="Tulsa",
        state="OK",
        retail_price=Decimal("3.100"),
    )
    second = FuelStation.objects.create(
        opis_truckstop_id="second",
        name="Second Stop",
        address="2 Main Street",
        city="Tulsa",
        state="OK",
        retail_price=Decimal("3.200"),
    )

    class QuotaExceededGeocoder:
        def __init__(self):
            self.calls = []

        def geocode(self, station):
            self.calls.append(station.pk)
            return GeocodeResult(error="Quota exceeded", quota_exceeded=True)

    geocoder = QuotaExceededGeocoder()

    result = GeocodingService(geocoder).geocode_pending()

    first.refresh_from_db()
    second.refresh_from_db()
    assert geocoder.calls == ["first"]
    assert result.geocoded == 0
    assert result.failed == 0
    assert first.geocode_status == FuelStation.GeocodeStatus.PENDING
    assert second.geocode_status == FuelStation.GeocodeStatus.PENDING


def test_geocoding_stops_and_restores_status_when_provider_denies_request():
    failed = FuelStation.objects.create(
        opis_truckstop_id="denied",
        name="Denied Stop",
        address="1 Main Street",
        city="Tulsa",
        state="OK",
        retail_price=Decimal("3.100"),
        geocode_status=FuelStation.GeocodeStatus.FAILED,
    )

    class DeniedGeocoder:
        def geocode(self, station):
            return GeocodeResult(
                error="The provided API key is invalid.",
                fatal_error=True,
            )

    result = GeocodingService(DeniedGeocoder()).geocode_failed()

    failed.refresh_from_db()
    assert result.geocoded == 0
    assert result.failed == 0
    assert result.stopped_error == "The provided API key is invalid."
    assert failed.geocode_status == FuelStation.GeocodeStatus.FAILED


def test_geocoding_can_retry_failed_stations_once():
    failed_success = FuelStation.objects.create(
        opis_truckstop_id="failed-success",
        name="Retry Successful Stop",
        address="1 Main Street",
        city="Tulsa",
        state="OK",
        retail_price=Decimal("3.100"),
        geocode_status=FuelStation.GeocodeStatus.FAILED,
    )
    failed_again = FuelStation.objects.create(
        opis_truckstop_id="failed-again",
        name="Retry Failed Stop",
        address="2 Main Street",
        city="Tulsa",
        state="OK",
        retail_price=Decimal("3.200"),
        geocode_status=FuelStation.GeocodeStatus.FAILED,
    )
    interrupted = FuelStation.objects.create(
        opis_truckstop_id="processing-resume",
        name="Interrupted Stop",
        address="3 Main Street",
        city="Tulsa",
        state="OK",
        retail_price=Decimal("3.300"),
        geocode_status=FuelStation.GeocodeStatus.PROCESSING,
    )

    class RetryGeocoder:
        def __init__(self):
            self.calls = []

        def geocode(self, station):
            self.calls.append(station.pk)
            if station.pk == failed_success.pk:
                return GeocodeResult(latitude=36.53, longitude=-95.22)
            return GeocodeResult(error="No result")

    geocoder = RetryGeocoder()
    service = GeocodingService(geocoder)

    result = service.geocode_pending(retry_failed=True)

    failed_success.refresh_from_db()
    failed_again.refresh_from_db()
    interrupted.refresh_from_db()
    assert geocoder.calls == [
        "failed-again",
        "failed-success",
        "processing-resume",
    ]
    assert result.retried == 3
    assert result.geocoded == 1
    assert result.failed == 2
    assert failed_success.geocode_status == FuelStation.GeocodeStatus.GEOCODED
    assert failed_again.geocode_status == FuelStation.GeocodeStatus.FAILED
    assert interrupted.geocode_status == FuelStation.GeocodeStatus.FAILED


def test_failed_only_geocoding_does_not_process_pending_stations():
    failed = FuelStation.objects.create(
        opis_truckstop_id="failed-only",
        name="Failed Stop",
        address="1 Main Street",
        city="Tulsa",
        state="OK",
        retail_price=Decimal("3.100"),
        geocode_status=FuelStation.GeocodeStatus.FAILED,
    )
    pending = FuelStation.objects.create(
        opis_truckstop_id="pending-untouched",
        name="Pending Stop",
        address="2 Main Street",
        city="Tulsa",
        state="OK",
        retail_price=Decimal("3.200"),
    )

    class SuccessfulGeocoder:
        def __init__(self):
            self.calls = []

        def geocode(self, station):
            self.calls.append(station.pk)
            return GeocodeResult(latitude=36.53, longitude=-95.22)

    geocoder = SuccessfulGeocoder()

    result = GeocodingService(geocoder).geocode_failed()

    failed.refresh_from_db()
    pending.refresh_from_db()
    assert geocoder.calls == ["failed-only"]
    assert result.retried == 1
    assert result.geocoded == 1
    assert failed.geocode_status == FuelStation.GeocodeStatus.GEOCODED
    assert pending.geocode_status == FuelStation.GeocodeStatus.PENDING


def test_route_candidates_are_nearby_geocoded_unique_and_ordered():
    def create_station(opis_id, longitude, latitude, status="GEOCODED"):
        return FuelStation.objects.create(
            opis_truckstop_id=opis_id,
            name=f"Station {opis_id}",
            address="Main Street",
            city="Tulsa",
            state="OK",
            retail_price=Decimal("3.100"),
            latitude=latitude,
            longitude=longitude,
            location=Point(longitude, latitude, srid=4326),
            geocode_status=status,
        )

    create_station("later", -94.50, 36.01)
    create_station("earlier", -95.75, 36.01)
    create_station("far-away", -95.50, 36.20)
    create_station("failed-nearby", -95.50, 36.01, status="FAILED")
    FuelStation.objects.create(
        opis_truckstop_id="missing-location",
        name="Missing Location",
        address="Main Street",
        city="Tulsa",
        state="OK",
        retail_price=Decimal("3.100"),
        geocode_status=FuelStation.GeocodeStatus.GEOCODED,
    )
    route = {
        "type": "LineString",
        "coordinates": [[-96.0, 36.0], [-94.0, 36.0]],
    }

    with CaptureQueriesContext(connection) as queries:
        candidates = StationRouteService().find_nearby(route, 100)

    assert [candidate.opis_truckstop_id for candidate in candidates] == [
        "earlier",
        "later",
    ]
    assert [candidate.mile_marker for candidate in candidates] == [12.5, 75.0]
    assert len({candidate.opis_truckstop_id for candidate in candidates}) == 2
    candidate_sql = next(
        query["sql"] for query in queries if "ST_LineLocatePoint" in query["sql"]
    )
    assert "ST_DWithin" in candidate_sql


def test_route_candidate_service_rejects_invalid_geometry():
    with pytest.raises(ValueError, match="LineString"):
        StationRouteService().find_nearby(
            {"type": "Point", "coordinates": [-95.0, 36.0]},
            100,
        )
