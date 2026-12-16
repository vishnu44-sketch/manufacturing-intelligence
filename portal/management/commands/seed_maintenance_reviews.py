"""15-Dec: demo reviews of the Machine Health alarms (SIMULATED machine data), so the 'Random Forest + reviews' model
has something to learn at the next run_ml.

The alarms are read from ss_gold (read-only user, warehouse.run_select_params): ml_maintenance_alarms and
sim_production_runs, written by ml/maintenance.py. The review pool = the runs appended after the original runs
(run_id after ORIGINAL_LAST_RUN) that are not held out (in_test 'N'):
- every 'Unknown problem' alarm of a review-pool 'bearing' run is confirmed as 'Bearing wear';
- up to 2 alarms of review-pool 'normal' runs are marked false_alarm.
The reviews are written to the APP database (MachineAlarmReview) with demo=True and no reviewer.

python manage.py seed_maintenance_reviews           add / refresh the demo reviews
python manage.py seed_maintenance_reviews --clear   remove the demo reviews only (a person's own review stays)

Safe to run again: one review per alarm; an unchanged demo review is left as it is (its time too), and a review a
person saved (demo=False) is never replaced. Then run  python manage.py run_ml --only maintenance  (admin).
"""
from django.core.management.base import BaseCommand, CommandError

from portal import maintenance
from portal.models import MachineAlarmReview

CAUSE = "Bearing wear"
ORIGINAL_LAST_RUN = "R0087"     # the 87 original runs R0001-R0087; the review pool comes after them
MAX_FALSE_ALARMS = 2
CONFIRM_SQL = (
    "SELECT a.alarm_id, a.run_id, a.first_reading_id, a.last_reading_id FROM ml_maintenance_alarms a "
    "JOIN sim_production_runs r ON r.run_id = a.run_id "
    "WHERE a.in_test = 'N' AND a.status = 'Unknown problem' AND r.scenario = 'bearing' AND a.run_id > %s "
    "ORDER BY a.run_id, a.first_reading_id")
FALSE_ALARM_SQL = (
    "SELECT a.alarm_id, a.run_id, a.first_reading_id, a.last_reading_id FROM ml_maintenance_alarms a "
    "JOIN sim_production_runs r ON r.run_id = a.run_id "
    "WHERE a.in_test = 'N' AND r.scenario = 'normal' AND a.run_id > %s "
    "ORDER BY a.run_id, a.first_reading_id")


def seed(out=print):
    """Write the demo reviews; returns (confirmed, false alarms, unchanged, skipped as a person's own)."""
    found = maintenance.tables()
    if not (maintenance._ready(found) and maintenance.ALARMS in found):
        out("No Machine Health alarms yet - run  python manage.py run_ml  first (admin). Nothing seeded.")
        return 0, 0, 0, 0
    confirm = maintenance._rows(CONFIRM_SQL, (ORIGINAL_LAST_RUN,), maintenance.MAX_ALARM_ROWS)
    false_alarms = maintenance._rows(FALSE_ALARM_SQL, (ORIGINAL_LAST_RUN,), maintenance.MAX_ALARM_ROWS)
    plan = [(row, MachineAlarmReview.CONFIRMED, CAUSE) for row in confirm]
    plan += [(row, MachineAlarmReview.FALSE_ALARM, "") for row in false_alarms[:MAX_FALSE_ALARMS]]
    done = {MachineAlarmReview.CONFIRMED: 0, MachineAlarmReview.FALSE_ALARM: 0}
    unchanged = skipped = 0
    for row, verdict, cause in plan:
        values = {"run_id": str(row["run_id"]), "first_reading_id": int(row["first_reading_id"]),
                  "last_reading_id": int(row["last_reading_id"]), "verdict": verdict, "cause": cause}
        existing = MachineAlarmReview.objects.filter(alarm_id=row["alarm_id"]).first()
        if existing is not None and not existing.demo:
            skipped += 1                       # a person's own review is never replaced
            continue
        if existing is not None and all(getattr(existing, key) == value for key, value in values.items()):
            unchanged += 1
            continue
        MachineAlarmReview.objects.update_or_create(
            alarm_id=row["alarm_id"], defaults={**values, "note": "Demo review (SIMULATED data).",
                                                "reviewed_by": None, "demo": True})
        done[verdict] += 1
    out(f"Demo reviews: {done['confirmed']} confirmed as '{CAUSE}', {done['false_alarm']} false alarms written; "
        f"{unchanged} unchanged; {skipped} left as a person reviewed them. Next: python manage.py run_ml "
        f"--only maintenance")
    return done["confirmed"], done["false_alarm"], unchanged, skipped


def clear(out=print):
    deleted, _ = MachineAlarmReview.objects.filter(demo=True).delete()
    out(f"Removed {deleted} demo reviews (a person's own reviews stay).")
    return deleted


class Command(BaseCommand):
    help = "Demo reviews of the Machine Health alarms (SIMULATED data); --clear removes the demo reviews only."

    def add_arguments(self, parser):
        parser.add_argument("--clear", action="store_true", help="remove the demo reviews only")

    def handle(self, *args, **options):
        if options["clear"]:
            clear(self.stdout.write)
            return
        try:
            seed(self.stdout.write)
        except maintenance.Unavailable as exc:
            raise CommandError(str(exc)) from exc
