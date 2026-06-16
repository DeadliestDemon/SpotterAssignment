from decimal import Decimal

from apps.stations.dtos import StationRecord
from apps.stations.importing import group_station_rows, parse_price


def test_grouping_selects_best_values_for_duplicate_opis_id():
    rows = [
        {
            "OPIS Truckstop ID": " 123 ",
            "Truckstop Name": " Example Stop ",
            "Address": " I-44 EXIT 283 ",
            "City": " Big Cabin ",
            "State": " OK ",
            "Rack ID": " 307 ",
            "Retail Price": " 3.489 ",
        },
        {
            "OPIS Truckstop ID": "123",
            "Truckstop Name": "Example Truck Stop",
            "Address": "I-44, EXIT 283 & US-69",
            "City": "",
            "State": "",
            "Rack ID": "",
            "Retail Price": "3.399",
        },
        {
            "OPIS Truckstop ID": "123",
            "Truckstop Name": "Example",
            "Address": "",
            "City": "Big Cabin",
            "State": "OK",
            "Rack ID": "307",
            "Retail Price": "invalid",
        },
    ]

    records = group_station_rows(rows)

    assert records == [
        StationRecord(
            opis_truckstop_id="123",
            name="Example Truck Stop",
            address="I-44, EXIT 283 & US-69",
            city="Big Cabin",
            state="OK",
            rack_id="307",
            retail_price=Decimal("3.399"),
        )
    ]


def test_invalid_prices_are_skipped_and_valid_prices_are_normalized():
    assert parse_price("") is None
    assert parse_price("not-a-price") is None
    assert parse_price("-1.000") is None
    assert parse_price("NaN") is None
    assert parse_price("3.00733333") == Decimal("3.007")


def test_rows_without_opis_id_are_ignored():
    rows = [
        {
            "OPIS Truckstop ID": " ",
            "Truckstop Name": "Ignored",
            "Address": "Somewhere",
            "City": "Tulsa",
            "State": "OK",
            "Rack ID": "",
            "Retail Price": "3.100",
        }
    ]

    assert group_station_rows(rows) == []


def test_missing_address_is_ignored_when_duplicate_has_an_address():
    rows = [
        {
            "OPIS Truckstop ID": "123",
            "Truckstop Name": "Example Stop",
            "Address": "",
            "City": "Big Cabin",
            "State": "OK",
            "Rack ID": "307",
            "Retail Price": "3.499",
        },
        {
            "OPIS Truckstop ID": "123",
            "Truckstop Name": "Example Stop",
            "Address": "I-44, EXIT 283 & US-69",
            "City": "Big Cabin",
            "State": "OK",
            "Rack ID": "307",
            "Retail Price": "3.399",
        },
    ]

    records = group_station_rows(rows)

    assert len(records) == 1
    assert records[0].address == "I-44, EXIT 283 & US-69"
    assert records[0].retail_price == Decimal("3.399")
