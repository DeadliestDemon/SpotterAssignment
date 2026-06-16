from dataclasses import dataclass
from decimal import Decimal


@dataclass(frozen=True)
class GeocodeResult:
    latitude: float | None = None
    longitude: float | None = None
    error: str | None = None
    quota_exceeded: bool = False
    fatal_error: bool = False

    @property
    def succeeded(self):
        return self.latitude is not None and self.longitude is not None


@dataclass(frozen=True)
class StationRecord:
    opis_truckstop_id: str
    name: str
    address: str
    city: str
    state: str
    rack_id: str
    retail_price: Decimal | None


@dataclass
class ImportResult:
    created: int = 0
    updated: int = 0
    unchanged: int = 0
    skipped: int = 0


@dataclass
class GeocodingResult:
    geocoded: int = 0
    failed: int = 0
    jobs: int = 0
    retried: int = 0
    stopped_error: str | None = None


@dataclass(frozen=True)
class StationCandidate:
    opis_truckstop_id: str
    name: str
    address: str
    city: str
    state: str
    latitude: float
    longitude: float
    retail_price: Decimal
    mile_marker: float
