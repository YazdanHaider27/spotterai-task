"""Tests for the load_fuel_stations management command."""

import json
from pathlib import Path
import tempfile

from django.core.management import call_command
from django.test import TestCase

from fuel_optimizer.models import FuelStation


class LoadFuelStationsCommandTests(TestCase):
    def test_deduplicates_opis_id_filters_canada_and_loads_us_stations(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            csv_path = tmp_dir / "fuel.csv"
            coords_path = tmp_dir / "coords.json"

            csv_path.write_text(
                "OPIS Truckstop ID,Truckstop Name,Address,City,State,Rack ID,Retail Price\n"
                '105,TA SAGINAW,"I-75 EXIT 144",Bridgeport   ,MI,260,3.429\n'
                '105,TA SAGINAW TRAVEL CENTER,"I-75 EXIT 144",Bridgeport,MI,260,3.269\n'
                '999,CANADIAN STOP,"HWY 401",Toronto,ON,100,4.500\n',
                encoding="utf-8",
            )
            coords_path.write_text(
                json.dumps(
                    {
                        "Bridgeport|MI": {"lat": 43.358, "lon": -83.882, "source": "census"},
                    }
                ),
                encoding="utf-8",
            )

            call_command(
                "load_fuel_stations",
                dataset=str(csv_path),
                coordinates=str(coords_path),
            )

            self.assertEqual(FuelStation.objects.count(), 1)
            station = FuelStation.objects.get(opis_id=105)
            self.assertEqual(station.city, "Bridgeport")
            self.assertEqual(station.name, "TA SAGINAW TRAVEL CENTER")
            self.assertAlmostEqual(float(station.retail_price), 3.269, places=4)
