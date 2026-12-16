"""Train the ML scenarios on ss_gold and write the ml_* tables - the same as  python ml/run_ml.py.

python manage.py run_ml                       read ss_gold, train, write ml_inputdata/*.csv and the ml_* tables
python manage.py run_ml --dry-run             the same without writing anything into MySQL
python manage.py run_ml --only maintenance    (15-Dec) train and write only this scenario (may be given more than
                                              once); the other scenarios' tables are left as they are

It uses the MySQL ADMIN login of .env (MYSQL_USER / MYSQL_PASSWORD, like loader/load_gold.py) and writes only
ml_* tables inside ss_gold. The website reads the results as the read-only user (/api/insights).
15-Dec: the technicians' reviews of the Machine Health alarms (MachineAlarmReview, in the app database) are passed to
the ML (maintenance_reviews): a confirmed cause becomes a class the 'Random Forest + reviews' model learns, a false
alarm's readings count as normal for the Isolation Forest. Standalone  python ml/run_ml.py  passes none.
"""
from django.core.management.base import BaseCommand

from ml import run_ml
from portal import maintenance


class Command(BaseCommand):
    help = "Train the ML scenarios on ss_gold and write the ml_* result tables (see ml/run_ml.py)."

    def add_arguments(self, parser):
        parser.add_argument("--dry-run", action="store_true", help="train and write the CSV files, but not MySQL")
        parser.add_argument("--only", action="append", metavar="SCENARIO",
                            help="train and write only this scenario (e.g. maintenance); may be given more than "
                                 "once. The other scenarios' tables are left as they are")

    def handle(self, *args, **options):
        reviews = maintenance.reviews_for_ml()
        if reviews:
            confirmed = sum(r["verdict"] == "confirmed" for r in reviews)
            self.stdout.write(f"Machine Health reviews passed to the ML: {len(reviews)} ({confirmed} confirmed, "
                              f"{len(reviews) - confirmed} false alarms)")
        run_ml.run(dry_run=options["dry_run"], out=self.stdout.write, only=options["only"],
                   maintenance_reviews=reviews)
