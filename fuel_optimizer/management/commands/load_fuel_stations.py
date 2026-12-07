"""Management command to clean and load US fuel stations from the supplied CSV."""

import json
from pathlib import Path

import pandas as pd
from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from fuel_optimizer.models import FuelStation

US_STATE_CODES = {
    "AL", "AK", "AZ", "AR", "CA", "CO", "CT", "DE", "FL", "GA",
    "HI", "ID", "IL", "IN", "IA", "KS", "KY", "LA", "ME", "MD",
    "MA", "MI", "MN", "MS", "MO", "MT", "NE", "NV", "NH", "NJ",
    "NM", "NY", "NC", "ND", "OH", "OK", "OR", "PA", "RI", "SC",
    "SD", "TN", "TX", "UT", "VT", "VA", "WA", "WV", "WI", "WY",
    "DC",
}


class Command(BaseCommand):
    help = "Load and deduplicate US fuel stations from the supplied CSV dataset."

    def add_arguments(self, parser):
        parser.add_argument(
            "--dataset",
            type=str,
            default=str(settings.FUEL_DATASET_PATH),
            help="Path to the fuel prices CSV file.",
        )
        parser.add_argument(
            "--coordinates",
            type=str,
            default=str(settings.CITY_COORDINATES_PATH),
            help="Path to the pre-resolved US city coordinates JSON file.",
        )

    def handle(self, *args, **options):
        dataset_path = Path(options["dataset"])
        coords_path = Path(options["coordinates"])

        if not dataset_path.exists():
            raise CommandError(f"Dataset file not found: {dataset_path}")
        if not coords_path.exists():
            raise CommandError(f"City coordinates file not found: {coords_path}")

        with coords_path.open("r", encoding="utf-8") as f:
            city_coords = json.load(f)

        df = pd.read_csv(dataset_path)
        expected_cols = {
            "OPIS Truckstop ID",
            "Truckstop Name",
            "Address",
            "City",
            "State",
            "Rack ID",
            "Retail Price",
        }
        missing_cols = expected_cols - set(df.columns)
        if missing_cols:
            raise CommandError(f"Dataset missing expected columns: {sorted(missing_cols)}")

        for col in ("Truckstop Name", "Address", "City", "State"):
            df[col] = df[col].astype(str).str.strip()

        df["State"] = df["State"].str.upper()
        df["OPIS Truckstop ID"] = pd.to_numeric(df["OPIS Truckstop ID"], errors="coerce")
        df["Rack ID"] = pd.to_numeric(df["Rack ID"], errors="coerce")
        df["Retail Price"] = pd.to_numeric(df["Retail Price"], errors="coerce")

        df = df.dropna(subset=["OPIS Truckstop ID", "Retail Price", "City", "State"])
        df = df[df["Retail Price"] > 0]
        df = df[df["State"].isin(US_STATE_CODES)]

        # Multiple rows for the same OPIS Truckstop ID represent different price quotes.
        # Keep the lowest listed retail price per truckstop (and longest name on ties).
        df["name_len"] = df["Truckstop Name"].str.len()
        df = (
            df.sort_values(
                by=["OPIS Truckstop ID", "Retail Price", "name_len"],
                ascending=[True, True, False],
            )
            .drop_duplicates(subset=["OPIS Truckstop ID"], keep="first")
            .drop(columns=["name_len"])
        )

        stations_to_create = []
        skipped_missing_coords = 0

        for row in df.itertuples(index=False):
            opis_id = int(row[0])
            name = row[1]
            address = row[2]
            city = row[3]
            state = row[4]
            rack_id = int(row[5]) if pd.notna(row[5]) else None
            retail_price = row[6]

            coord = city_coords.get(f"{city}|{state}")
            if not coord:
                skipped_missing_coords += 1
                continue

            stations_to_create.append(
                FuelStation(
                    opis_id=opis_id,
                    name=name,
                    address=address,
                    city=city,
                    state=state,
                    rack_id=rack_id,
                    retail_price=round(float(retail_price), 8),
                    latitude=float(coord["lat"]),
                    longitude=float(coord["lon"]),
                )
            )

        with transaction.atomic():
            FuelStation.objects.all().delete()
            FuelStation.objects.bulk_create(stations_to_create, batch_size=1000)

        self.stdout.write(
            self.style.SUCCESS(
                f"Loaded {len(stations_to_create)} US fuel stations "
                f"(skipped {skipped_missing_coords} without coordinates)."
            )
        )
