"""09-Dec: train the Cost Estimator's machining-cost model (portal/cost_model.py), hold out whole designs, report the
error in INR per part, and save the model (our own joblib file in the app's data folder) with a CostModelRun row.
Run seed_cost_demo first. 16-Dec: the STEP-based model - inputs are the STEP geometry, material, route category and
batch size only; labels are SIMULATED job records (cost_jobs.py) of the catalog parts + their size variants.

python manage.py train_cost_model                  RM0011 is kept back for the demo's fresh STEP upload
python manage.py train_cost_model --keep-back ""   use every design
"""
from django.core.management.base import BaseCommand, CommandError

from portal import cost_demo, cost_model


class Command(BaseCommand):
    help = "Train the STEP-based machining-cost model (labels: simulated job records)."

    def add_arguments(self, parser):
        parser.add_argument("--keep-back", default=cost_demo.KEPT_BACK,
                            help="a product code kept out of training (default %(default)s)")
        parser.add_argument("--folds", type=int, default=5, help="GroupKFold splits (whole designs)")

    def handle(self, *args, **options):
        run = cost_model.train(keep_back=options["keep_back"] or None, folds=options["folds"])
        if run is None:
            raise CommandError("Too few designs with geometry, a material rate and a route - run seed_cost_demo first.")
        self.stdout.write(run.note)
        self.stdout.write(f"Cases {run.cases}, designs {run.designs}, metrics: {run.metrics}")
        self.stdout.write(f"Model file: {run.model_file}")
