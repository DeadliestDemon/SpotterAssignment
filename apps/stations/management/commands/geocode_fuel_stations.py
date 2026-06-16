from django.core.management.base import BaseCommand, CommandError

from apps.stations.clients import GoogleGeocoderClient
from apps.stations.geocoding import GeocodingService


class Command(BaseCommand):
    help = "Geocode fuel stations with the Google Maps Geocoding API."

    def add_arguments(self, parser):
        parser.add_argument(
            "--batch-size",
            type=int,
            default=100,
            help="Number of stations in each geocoding job (default: 100).",
        )
        parser.add_argument(
            "--retry-failed",
            action="store_true",
            help=(
                "Retry stations marked FAILED or PROCESSING once during this run."
            ),
        )
        parser.add_argument(
            "--failed-only",
            action="store_true",
            help="Retry every FAILED station without processing existing PENDING rows.",
        )

    def handle(self, *args, **options):
        batch_size = options["batch_size"]
        if batch_size < 1:
            raise CommandError("--batch-size must be at least 1")
        if options["failed_only"] and options["retry_failed"]:
            raise CommandError(
                "--failed-only and --retry-failed cannot be used together"
            )

        try:
            geocoder = GoogleGeocoderClient()
        except ValueError as exc:
            raise CommandError(str(exc)) from exc

        service = GeocodingService(
            geocoder,
            batch_size=batch_size,
        )
        if options["failed_only"]:
            result = service.geocode_failed()
        else:
            result = service.geocode_pending(
                retry_failed=options["retry_failed"]
            )
        if result.stopped_error:
            raise CommandError(
                f"Geocoding stopped: {result.stopped_error.strip()}"
            )
        self.stdout.write(
            self.style.SUCCESS(
                "Fuel station geocoding complete: "
                f"{result.jobs} jobs, "
                f"{result.retried} retried, "
                f"{result.geocoded} geocoded, "
                f"{result.failed} failed."
            )
        )
