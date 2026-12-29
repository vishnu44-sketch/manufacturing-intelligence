"""09-Dec: fill the Cost Estimator's records with SIMULATED, clearly labelled demo values (portal/cost_demo.py):
material rates, three part-family routes with their operations, and the pump components of the item master as parts
with their geometry, raw stock and (when portal/cost_samples/ has it) the STEP file. Every row says simulated=True.

python manage.py seed_cost_demo                    check the item codes in ss_gold (read-only), then fill
python manage.py seed_cost_demo --no-item-check    fill without reading ss_gold (descriptions from cost_demo.py)

Safe to run again (idempotent): the same rows are updated, never doubled; a row someone entered for real
(simulated=False) is never overwritten. 23-Dec: a stored STEP file that differs from the one in portal/cost_samples/ is
replaced by it (the old copy goes), so the file and the stored geometry always belong together.
23-Dec: the material rates are the researched market prices of the price list (cost_prices.py), one per grade and stock
form, dated the day they were read; an older rate stays as history. 28-Dec: the list is in the database (migrate fills it;
an empty one stops the command before anything is written), and a machine rate changed on the Price list page stays.
"""
import datetime
from pathlib import Path

from django.core.files import File
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from portal import cost_demo, cost_kept, cost_prices
from portal.models import CadPart, CostOperation, CostRoute, MaterialRate, PriceChange

SAMPLES = Path(__file__).resolve().parents[2] / "cost_samples"


def item_descriptions(codes):
    """{product_code: description} of the codes found in ss_gold.dim_products (read-only user)."""
    from portal.rag import warehouse
    marks = ", ".join(["%s"] * len(codes))
    found = warehouse.run_select_params(
        f"SELECT product_code, product_description FROM dim_products WHERE product_code IN ({marks})", list(codes))
    return {row[0]: row[1] for row in found["rows"]}


class Command(BaseCommand):
    help = "Fill the Cost Estimator with simulated demo materials, routes and parts (idempotent)."

    def add_arguments(self, parser):
        parser.add_argument("--no-item-check", action="store_true",
                            help="do not check the item codes in ss_gold (use the demo descriptions)")

    def handle(self, *args, **options):
        records = cost_demo.part_records()
        cost_prices.clear_cache()
        if not cost_prices.materials():
            raise CommandError("The price list is empty - run manage.py migrate first.")
        if options["no_item_check"]:
            items = {r["product_code"]: r["description"] for r in records}
        else:
            try:
                items = item_descriptions([r["product_code"] for r in records])
            except Exception as exc:  # noqa: BLE001 - MySQL down / no login: say so, change nothing
                raise CommandError(f"Could not read the item master in ss_gold ({exc.__class__.__name__}). "
                                   "Start MySQL, or run with --no-item-check.") from None
        with transaction.atomic():
            rates = self.seed_materials()
            routes = self.seed_routes()
            parts, files = self.seed_parts(records, items, routes)
        self.stdout.write(f"Material rates: {rates}; routes: {len(routes)}; parts: {parts} "
                          f"({files} STEP files stored). Material rates are market prices read on "
                          f"{cost_prices.read_on()}; every other value is SIMULATED demo data.")

    def seed_materials(self):
        count = 0
        for grade, form, entry in cost_prices.materials():
            if grade not in cost_demo.MATERIALS:        # no density known: it can't be used
                self.stderr.write(f"{grade}: no density in cost_demo.MATERIALS - skipped.")
                continue
            description, density = cost_demo.MATERIALS[grade]
            key = {"grade": grade, "form": form, "rate_date": datetime.date.fromisoformat(entry["read_on"])}
            row = MaterialRate.objects.filter(**key).first()
            if row and not row.simulated:
                continue
            MaterialRate.objects.update_or_create(**key, defaults={
                "description": description, "density_g_cm3": density, "inr_per_kg": entry["typical"],
                "source": cost_prices.source_text(entry), "simulated": True})
            count += 1
        return count

    def seed_routes(self):
        routes = {}
        changed = set(PriceChange.objects.filter(kind=PriceChange.MACHINE_RATE).values_list("row_id", flat=True))
        for key, (name, family, operations) in cost_demo.ROUTES.items():
            route = CostRoute.objects.filter(name=name).first()
            if route and not route.simulated:
                routes[key] = route
                continue
            route, _ = CostRoute.objects.update_or_create(name=name, defaults={
                "part_family": family, "simulated": True, "source": cost_demo.SIMULATED_ROUTE})
            seqs = []
            for seq, operation, centre, setup, run, rate in operations:
                kept = CostOperation.objects.filter(route=route, seq=seq, pk__in=changed).first()
                CostOperation.objects.update_or_create(route=route, seq=seq, defaults={
                    "operation": operation, "work_centre": centre, "setup_min_per_batch": setup,
                    "run_min_per_part": run, "hourly_rate_inr": kept.hourly_rate_inr if kept else rate,
                    "source": cost_demo.SIMULATED_ROUTE})
                seqs.append(seq)
            route.operations.exclude(seq__in=seqs).delete()
            routes[key] = route
        return routes

    def seed_parts(self, records, items, routes):
        count = files = 0
        for record in records:
            code = record["product_code"]
            if code not in items:
                self.stderr.write(f"{code} is not in the item master - skipped.")
                continue
            part = CadPart.objects.filter(product_code=code, drawing_no=record["drawing_no"],
                                          revision=record["revision"]).first()
            if part and not part.simulated:
                continue
            fields = {key: record[key] for key in ("material_grade", "volume_mm3", "surface_area_mm2", "length_mm",
                                                   "width_mm", "height_mm", "finished_weight_kg", "stock_form",
                                                   "stock_weight_kg")}
            fields.update(description=items[code], route=routes[record["route"]], engineering_confirmed=False,
                          simulated=True, source=cost_demo.SIMULATED_PART, updated_at=timezone.now())
            part, _ = CadPart.objects.update_or_create(product_code=code, drawing_no=record["drawing_no"],
                                                       revision=record["revision"], defaults=fields)
            count += 1
            sample = SAMPLES / cost_demo.step_file_name(code, record["revision"])
            if sample.exists() and not self.same_file(part, sample):
                if part.step_file:
                    part.step_file.delete(save=False)
                with sample.open("rb") as handle:
                    part.step_file.save(sample.name, File(handle), save=True)
                files += 1
        return count, files

    def same_file(self, part, sample):
        """True when the part's stored STEP file is the sample's (line ends aside)."""
        if not part.step_file or not part.step_file.storage.exists(part.step_file.name):
            return False
        with part.step_file.open("rb") as handle:
            return cost_kept.fingerprint(handle.read()) == cost_kept.fingerprint(sample.read_bytes())
