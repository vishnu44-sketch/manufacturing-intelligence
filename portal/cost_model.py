"""09-Dec: the machining-cost model of the Cost Estimator (manage.py train_cost_model).

Cases: every recorded part (design) x every material rate x every route x a set of batch sizes. The label of a case is
the costing rule's machining cost per part (cost.machining_per_part) - the simulated rates and times, as the plan says:
so the error below measures how closely the model reproduces the rule, NOT how close it is to real job costs (that
needs completed job records). Features: what is known at estimate time (cost.model_features): geometry, weight,
material density and rate, the route's total setup and run minutes, its number of operations, the batch size.

Evaluation: whole designs are held out (GroupKFold by part): a design's cases are never in training and test at the
same time. One design can be kept back completely (--keep-back, default the newest casing) for a fresh STEP upload in
the demo; it is not used for training at all, and its error is reported on its own.
The model file is our own (joblib) in the app's data folder (cost.model_path()); a CostModelRun row keeps the metrics.
"""
import joblib
import numpy as np
import pandas as pd
import sklearn
from django.utils import timezone
from sklearn.ensemble import GradientBoostingRegressor
from sklearn.metrics import mean_absolute_error
from sklearn.model_selection import GroupKFold

from . import cost
from .models import CadPart, CostModelRun, CostRoute, MaterialRate

BATCH_SIZES = (1, 2, 5, 10, 20, 50, 100, 200, 500)
FEATURES = ["volume_mm3", "surface_area_mm2", "length_mm", "width_mm", "height_mm", "weight_kg", "density_g_cm3",
            "inr_per_kg", "route_setup_min", "route_run_min", "operations", "batch_qty"]
LABEL_NOTE = ("Labels come from the costing rule with simulated rates and times, so the error shows how closely the "
              "model reproduces that rule - not real job costs (that needs completed job records).")


def build_cases(batch_sizes=BATCH_SIZES):
    """One row per part x material x route x batch size: FEATURES + label (machining_per_part) + part (the group)."""
    rates = {}
    for rate in MaterialRate.objects.order_by("grade", "-rate_date"):
        rates.setdefault(rate.grade.upper(), rate)
    routes = [(route, [{"seq": op.seq, "setup_min_per_batch": op.setup_min_per_batch,
                        "run_min_per_part": op.run_min_per_part, "hourly_rate_inr": op.hourly_rate_inr}
                       for op in route.operations.all()])
              for route in CostRoute.objects.prefetch_related("operations")]
    rows = []
    for part in CadPart.objects.all():
        geometry = {key: getattr(part, key) for key in cost.GEOMETRY_KEYS}
        for rate in rates.values():
            material = {"grade": rate.grade, "density_g_cm3": rate.density_g_cm3, "inr_per_kg": rate.inr_per_kg}
            # the raw stock weight is in kg of the part's own material: another material -> the same stock volume
            # weighed with its density (as the estimate does); no stock weight -> volume x density
            own = rates.get(part.material_grade.upper())
            stock = part.stock_weight_kg
            if stock and own is not None and own.grade.upper() != rate.grade.upper():
                stock = stock * rate.density_g_cm3 / own.density_g_cm3
            elif own is None and part.material_grade.upper() != rate.grade.upper():
                stock = None
            weight, _ = cost.material_weight(stock, part.volume_mm3, rate.density_g_cm3)
            for route, operations in routes:
                if not operations:
                    continue
                for batch in batch_sizes:
                    features = cost.model_features(geometry, weight, material, operations, batch)
                    if features is None:
                        continue
                    rows.append({**features, "machining_per_part": cost.machining_per_part(operations, batch),
                                 "part": part.product_code + "/" + part.revision})
    return pd.DataFrame(rows)


def new_model(seed=0):
    return GradientBoostingRegressor(n_estimators=300, max_depth=3, learning_rate=0.05, random_state=seed)


def train(keep_back=None, folds=5, save=True, batch_sizes=BATCH_SIZES):
    """Train, evaluate on held-out designs, save the model and a CostModelRun. Returns the run (None: too few designs).
    keep_back = a product code kept out of training completely (for the demo's fresh STEP upload)."""
    cases = build_cases(batch_sizes)
    if cases.empty:
        return None
    kept = pd.DataFrame()
    if keep_back:
        mask = cases["part"].str.split("/").str[0].str.upper() == keep_back.upper()
        kept, cases = cases[mask], cases[~mask]
    groups = cases["part"]
    designs = groups.nunique()
    if designs < 3:
        return None
    X, y = cases[FEATURES], cases["machining_per_part"]
    splitter = GroupKFold(n_splits=min(folds, designs))
    fold_mae, rule_mean, held_designs = [], [], []
    for train_idx, test_idx in splitter.split(X, y, groups):
        held_designs.append(int(groups.iloc[test_idx].nunique()))
        model = new_model().fit(X.iloc[train_idx], y.iloc[train_idx])
        predicted = model.predict(X.iloc[test_idx])
        fold_mae.append(mean_absolute_error(y.iloc[test_idx], predicted))
        rule_mean.append(float(y.iloc[test_idx].mean()))
    model = new_model().fit(X, y)
    mae = float(np.mean(fold_mae))
    metrics = {
        "folds": len(fold_mae), "fold_mae_inr_per_part": [round(v, 2) for v in fold_mae],
        "mean_rule_machining_inr_per_part": round(float(np.mean(rule_mean)), 2),
        "mae_pct_of_rule": round(100 * mae / float(np.mean(rule_mean)), 2) if np.mean(rule_mean) else None,
        "designs_in_training": int(designs), "designs_per_test_fold": held_designs,
        "batch_sizes": list(batch_sizes), "features": FEATURES,
        "sklearn": sklearn.__version__,
    }
    if not kept.empty:
        metrics["kept_back_design"] = keep_back
        metrics["kept_back_cases"] = int(len(kept))
        metrics["kept_back_mae_inr_per_part"] = round(float(mean_absolute_error(
            kept["machining_per_part"], model.predict(kept[FEATURES]))), 2)
    path = cost.model_path()
    trained_at = timezone.now()
    if save:
        path.parent.mkdir(parents=True, exist_ok=True)
        joblib.dump({"model": model, "features": FEATURES, "trained_at": trained_at.isoformat(),
                     "sklearn": sklearn.__version__}, path)
        cost._model_cache.clear()
    held = max(held_designs)
    note = (f"Gradient boosting on {len(cases)} cases from {designs} designs; whole designs held out "
            f"({len(fold_mae)}-fold, about {held} designs per test fold): MAE {mae:.2f} INR per part. "
            + (f"{keep_back} kept back for a fresh STEP upload (MAE {metrics['kept_back_mae_inr_per_part']:.2f}). "
               if not kept.empty else "") + LABEL_NOTE)
    return CostModelRun.objects.create(trained_at=trained_at, cases=len(cases), designs=int(designs),
                                       test_designs=held, mae_inr_per_part=round(mae, 2),
                                       model_file=str(path) if save else "", metrics=metrics, note=note)
