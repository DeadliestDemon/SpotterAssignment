from django.core.management.base import BaseCommand, CommandError

from apps.stations.importing import StationImportService


class Command(BaseCommand):
    help = "Import or update fuel stations grouped by OPIS Truckstop ID."

    def add_arguments(self, parser):
        parser.add_argument("csv_path")

    def handle(self, *args, **options):
        try:
            result = StationImportService().import_csv(options["csv_path"])
        except (OSError, ValueError) as exc:
            raise CommandError(str(exc)) from exc

        self.stdout.write(
            self.style.SUCCESS(
                "Fuel station import complete: "
                f"{result.created} created, "
                f"{result.updated} updated, "
                f"{result.unchanged} unchanged, "
                f"{result.skipped} skipped."
            )
        )
