import logging
import time

from apps.stations.dtos import GeocodingResult

logger = logging.getLogger("apps.stations.geocoding")


class GeocodingService:
    def __init__(self, geocoder, batch_size=100):
        self.geocoder = geocoder
        self.batch_size = batch_size

    def geocode_pending(self, retry_failed=False):
        from apps.stations.models import FuelStation

        result = GeocodingResult()
        if retry_failed:
            result.retried = FuelStation.objects.filter(
                geocode_status__in=[
                    FuelStation.GeocodeStatus.FAILED,
                    FuelStation.GeocodeStatus.PROCESSING,
                ]
            ).update(geocode_status=FuelStation.GeocodeStatus.PENDING)
            logger.info(
                "Failed or interrupted geocoding requests requeued count=%d",
                result.retried,
            )

        return self._geocode_status(
            FuelStation.GeocodeStatus.PENDING,
            result,
        )

    def geocode_failed(self):
        from apps.stations.models import FuelStation

        result = GeocodingResult(
            retried=FuelStation.objects.filter(
                geocode_status=FuelStation.GeocodeStatus.FAILED
            ).count()
        )
        return self._geocode_status(
            FuelStation.GeocodeStatus.FAILED,
            result,
        )

    def _geocode_status(self, source_status, result):
        from django.contrib.gis.geos import Point

        from apps.stations.models import FuelStation

        total_stations = FuelStation.objects.filter(
            geocode_status=source_status
        ).count()
        logger.info(
            "Geocoding run started source_status=%s stations=%d "
            "retried=%d batch_size=%d",
            source_status,
            total_stations,
            result.retried,
            self.batch_size,
        )

        while station_ids := self._next_batch_ids(source_status):
            result.jobs += 1
            logger.info(
                "Geocoding job started job=%d stations=%d remaining_before_job=%d",
                result.jobs,
                len(station_ids),
                max(total_stations - result.geocoded - result.failed, 0),
            )

            for position, station_id in enumerate(station_ids, start=1):
                if not self._claim_station(station_id, source_status):
                    logger.info(
                        "Geocoding request skipped opis_id=%s "
                        "reason=status_changed",
                        station_id,
                    )
                    continue

                station = FuelStation.objects.get(opis_truckstop_id=station_id)
                request_started = time.monotonic()
                logger.info(
                    "Geocoding request started job=%d item=%d/%d opis_id=%s",
                    result.jobs,
                    position,
                    len(station_ids),
                    station_id,
                )

                try:
                    geocode_result = self.geocoder.geocode(station)
                except Exception:
                    logger.exception(
                        "Geocoding client raised an exception opis_id=%s",
                        station_id,
                    )
                    geocode_result = None

                elapsed = time.monotonic() - request_started
                should_stop = geocode_result is not None and (
                    geocode_result.quota_exceeded
                    or geocode_result.fatal_error
                )
                if should_stop:
                    station.geocode_status = source_status
                    station.save(update_fields=["geocode_status", "updated_at"])
                    result.stopped_error = geocode_result.error
                    reason = (
                        "quota_exceeded"
                        if geocode_result.quota_exceeded
                        else "provider_rejected_request"
                    )
                    logger.error(
                        "Geocoding run stopped opis_id=%s reason=%s error=%r "
                        "elapsed_seconds=%.3f",
                        station_id,
                        reason,
                        geocode_result.error,
                        elapsed,
                    )
                    return result

                if geocode_result is not None and geocode_result.succeeded:
                    station.latitude = geocode_result.latitude
                    station.longitude = geocode_result.longitude
                    station.location = Point(
                        geocode_result.longitude,
                        geocode_result.latitude,
                        srid=4326,
                    )
                    station.geocode_status = FuelStation.GeocodeStatus.GEOCODED
                    station.save(
                        update_fields=[
                            "latitude",
                            "longitude",
                            "location",
                            "geocode_status",
                            "updated_at",
                        ]
                    )
                    result.geocoded += 1
                    logger.info(
                        "Geocoding request succeeded opis_id=%s latitude=%s "
                        "longitude=%s elapsed_seconds=%.3f",
                        station_id,
                        geocode_result.latitude,
                        geocode_result.longitude,
                        elapsed,
                    )
                else:
                    station.geocode_status = FuelStation.GeocodeStatus.FAILED
                    station.save(update_fields=["geocode_status", "updated_at"])
                    result.failed += 1
                    error = (
                        geocode_result.error
                        if geocode_result is not None
                        else "Unexpected geocoder error"
                    )
                    logger.warning(
                        "Geocoding request failed opis_id=%s error=%r "
                        "elapsed_seconds=%.3f",
                        station_id,
                        error,
                        elapsed,
                    )

            logger.info(
                "Geocoding job completed job=%d total_geocoded=%d total_failed=%d",
                result.jobs,
                result.geocoded,
                result.failed,
            )

        logger.info(
            "Geocoding run completed jobs=%d retried=%d geocoded=%d failed=%d",
            result.jobs,
            result.retried,
            result.geocoded,
            result.failed,
        )

        return result

    def _next_batch_ids(self, source_status):
        from apps.stations.models import FuelStation

        return list(
            FuelStation.objects.filter(
                geocode_status=source_status
            )
            .order_by("opis_truckstop_id")
            .values_list("opis_truckstop_id", flat=True)[: self.batch_size]
        )

    @staticmethod
    def _claim_station(station_id, source_status):
        from apps.stations.models import FuelStation

        return bool(
            FuelStation.objects.filter(
                opis_truckstop_id=station_id,
                geocode_status=source_status,
            ).update(geocode_status=FuelStation.GeocodeStatus.PROCESSING)
        )
