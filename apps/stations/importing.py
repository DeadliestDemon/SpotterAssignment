import csv
from collections import defaultdict
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from pathlib import Path

from django.db import transaction

from apps.stations.dtos import ImportResult, StationRecord

PRICE_QUANTUM = Decimal("0.001")
MAX_RETAIL_PRICE = Decimal("99999.999")
REQUIRED_COLUMNS = {
    "OPIS Truckstop ID",
    "Truckstop Name",
    "Address",
    "City",
    "State",
    "Rack ID",
    "Retail Price",
}


def clean_text(value):
    return " ".join((value or "").split())


def parse_price(value):
    cleaned = clean_text(value).replace("$", "").replace(",", "")
    if not cleaned:
        return None

    try:
        price = Decimal(cleaned)
    except InvalidOperation:
        return None

    if not price.is_finite() or price <= 0 or price > MAX_RETAIL_PRICE:
        return None

    return price.quantize(PRICE_QUANTUM, rounding=ROUND_HALF_UP)


def _longest(values):
    return max((value for value in values if value), key=len, default="")


def group_station_rows(rows):
    grouped_rows = defaultdict(list)

    for raw_row in rows:
        row = {key: clean_text(value) for key, value in raw_row.items()}
        opis_id = row.get("OPIS Truckstop ID", "")
        if opis_id:
            grouped_rows[opis_id].append(row)

    records = []
    for opis_id, group in grouped_rows.items():
        prices = [
            price
            for row in group
            if (price := parse_price(row.get("Retail Price"))) is not None
        ]
        records.append(
            StationRecord(
                opis_truckstop_id=opis_id,
                name=_longest(row.get("Truckstop Name", "") for row in group),
                address=_longest(row.get("Address", "") for row in group),
                city=next(
                    (row["City"] for row in group if row.get("City")),
                    "",
                ),
                state=next(
                    (row["State"] for row in group if row.get("State")),
                    "",
                ),
                rack_id=next(
                    (row["Rack ID"] for row in group if row.get("Rack ID")),
                    "",
                ),
                retail_price=min(prices) if prices else None,
            )
        )

    return records


class StationImportService:
    def import_csv(self, csv_path):
        path = Path(csv_path)
        with path.open(newline="", encoding="utf-8-sig") as csv_file:
            reader = csv.DictReader(csv_file)
            missing_columns = REQUIRED_COLUMNS - set(reader.fieldnames or [])
            if missing_columns:
                missing = ", ".join(sorted(missing_columns))
                raise ValueError(f"CSV is missing required columns: {missing}")
            records = group_station_rows(reader)

        return self.import_records(records)

    @transaction.atomic
    def import_records(self, records):
        from apps.stations.models import FuelStation

        result = ImportResult()

        for record in records:
            station = (
                FuelStation.objects.select_for_update()
                .filter(opis_truckstop_id=record.opis_truckstop_id)
                .first()
            )

            if station is None:
                if record.retail_price is None:
                    result.skipped += 1
                    continue
                FuelStation.objects.create(
                    opis_truckstop_id=record.opis_truckstop_id,
                    name=record.name,
                    address=record.address,
                    city=record.city,
                    state=record.state,
                    rack_id=record.rack_id or None,
                    retail_price=record.retail_price,
                )
                result.created += 1
                continue

            changed_fields = []
            if len(record.name) > len(station.name):
                station.name = record.name
                changed_fields.append("name")

            if len(record.address) > len(station.address):
                station.address = record.address
                changed_fields.append("address")
                has_coordinates = (
                    station.location is not None
                    or (
                        station.latitude is not None
                        and station.longitude is not None
                    )
                )
                if not has_coordinates and station.geocode_status != "PENDING":
                    station.geocode_status = "PENDING"
                    changed_fields.append("geocode_status")

            for field in ("city", "state"):
                value = getattr(record, field)
                if not getattr(station, field) and value:
                    setattr(station, field, value)
                    changed_fields.append(field)

            if not station.rack_id and record.rack_id:
                station.rack_id = record.rack_id
                changed_fields.append("rack_id")

            if (
                record.retail_price is not None
                and station.retail_price != record.retail_price
            ):
                station.retail_price = record.retail_price
                changed_fields.append("retail_price")

            if changed_fields:
                station.save(update_fields=[*changed_fields, "updated_at"])
                result.updated += 1
            else:
                result.unchanged += 1

        return result
