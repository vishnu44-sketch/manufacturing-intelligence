"""09-Dec: the machining-cost model of the Cost Estimator (manage.py train_cost_model).

16-Dec: the STEP-based model. Its inputs are only what is known when a STEP file is uploaded (cost.model_features):
- the STEP geometry: volume_mm3, surface_area_mm2, length, width, height (mm) and the derived bbox_volume_mm3
  (L x W x H), compactness (volume / bbox_volume), surface_to_volume (area / volume) and aspect_ratio
  (longest / shortest side);
- the user's choices: the material grade, the route category (the route's part family: Shaft, Rotor / cover plate,
  Casing) and the batch size.
NOT inputs: the route's setup / run minutes and hourly rates (no lookup of the route's times). Target: the machining
cost per part (INR), predicted directly.

Labels: the costing rule uses one fixed time per route operation, so its cost does not depend on the geometry; the
labels are therefore SIMULATED job records (cost_jobs.py) whose minutes depend on the part's shape and material,
costed at the recorded work-centre hourly rates. The error measures how well the model learns that simulated
shape -> cost relation - not real job costs (that needs completed job records).

Cases: every design (the catalog parts + cost_jobs' variants) x every material rate x the batch sizes BATCH_SIZES.
Evaluation: whole designs are held out (GroupKFold by design id): a design's cases (any material, any batch size)
are never in training and test at the same time. One catalog design can be kept back completely (--keep-back,
default RM0011) for a fresh STEP upload in the demo; its error is reported on its own. A baseline without the
geometry (material + route category + batch size only) shows what the geometry adds.
The model file is our own (joblib, schema cost.MODEL_SCHEMA) in the app's data folder; a CostModelRun row keeps the
metrics.
"""
import joblib
import numpy as np
import pandas as pd
import sklearn
from django.utils import timezone
from sklearn.ensemble import GradientBoostingRegressor
from sklearn.metrics import mean_absolute_error
from sklearn.model_selection import GroupKFold

from . import cost, cost_jobs
from .models import CostModelRun, CostRoute, MaterialRate

BATCH_SIZES = (1, 2, 5, 10, 20, 50, 100, 200, 500)
LABEL = "machining_per_part"
INPUTS_IN_WORDS = ("STEP geometry (volume, surface area, length x width x height, bounding-box volume, compactness, "
                   "surface-to-volume, aspect ratio), material, route category and batch size")
# 18-Dec owner rule: a text the page can show says no demo / simulated / synthetic (metrics keep simulated_labels)
LABEL_NOTE = ("Labels are machining job records worked out from each design's geometry and material, at the recorded "
              "work-centre rates - the error shows how well the model learns that relation; completed shop-floor "
              "job records would make it a job-cost model.")


def _routes():
    """{part family: [operation dicts]} of the recorded routes (the first route of a family when there are several)."""
    found = {}
    for route in CostRoute.objects.prefetch_related("operations").order_by("pk"):
        operations = [{"seq": op.seq, "operation": op.operation, "setup_min_per_batch": op.setup_min_per_batch,
                       "run_min_per_part": op.run_min_per_part, "hourly_rate_inr": op.hourly_rate_inr}
                      for op in route.operations.all()]
        if operations and route.part_family:
            found.setdefault(route.part_family, operations)
    return found


def _grades():
    return sorted({rate.grade.upper() for rate in MaterialRate.objects.all()})


def build_cases(batch_sizes=BATCH_SIZES, variants_per_kind=cost_jobs.VARIANTS_PER_KIND):
    """One row per design x material x batch size: the model's inputs (cost.model_features), the label and the design
    (the group). Empty when no route or material rate is recorded."""
    routes, grades = _routes(), _grades()
    designs = [row for row in cost_jobs.designs(variants_per_kind) if row["family"] in routes]
    if not designs or not grades:
        return pd.DataFrame()
    refs = cost_jobs.references(designs)
    rng = np.random.default_rng(cost_jobs.SEED)
    rows = []
    for design in designs:
        operations = routes[design["family"]]
        for grade in grades:
            minutes = cost_jobs.job_minutes(design, operations, grade, refs, rng)   # one job record per material
            for batch in batch_sizes:
                features = cost.model_features(design, grade, design["family"], batch)
                if features is None:
                    continue
                rows.append({**features, LABEL: cost_jobs.machining_cost(operations, minutes, batch),
                             "design": design["design"], "catalog": design["catalog"]})
    return pd.DataFrame(rows)


def new_model(seed=0):
    return GradientBoostingRegressor(n_estimators=400, max_depth=4, learning_rate=0.05, subsample=0.9,
                                     random_state=seed)


def _baseline_columns(columns):
    """The baseline's inputs: everything but the geometry (material, route category, batch size)."""
    return [c for c in columns if c not in cost.GEOMETRY_FEATURES]


def train(keep_back=None, folds=5, save=True, batch_sizes=BATCH_SIZES, variants_per_kind=cost_jobs.VARIANTS_PER_KIND):
    """Train, evaluate on held-out designs, save the model and a CostModelRun. Returns the run (None: too few designs).
    keep_back = a catalog product code kept out of training completely (for the demo's fresh STEP upload)."""
    cases = build_cases(batch_sizes, variants_per_kind)
    if cases.empty:
        return None
    materials = sorted(cases["material"].unique())
    families = sorted(cases["route_category"].unique())
    kept = pd.DataFrame()
    if keep_back:
        mask = cases["design"].str.upper() == keep_back.upper()
        kept, cases = cases[mask], cases[~mask]
    groups = cases["design"]
    designs = groups.nunique()
    if designs < 3:
        return None
    X = cost.model_matrix(cases.to_dict("records"), materials, families)
    features = list(X.columns)
    baseline = _baseline_columns(features)
    y = cases[LABEL].to_numpy()
    splitter = GroupKFold(n_splits=min(folds, designs))
    fold_mae, base_mae, held_designs, label_mean = [], [], [], []
    for train_idx, test_idx in splitter.split(X, y, groups):
        held_designs.append(int(groups.iloc[test_idx].nunique()))
        assert not set(groups.iloc[train_idx]) & set(groups.iloc[test_idx])     # no design on both sides
        model = new_model().fit(X.iloc[train_idx], y[train_idx])
        fold_mae.append(mean_absolute_error(y[test_idx], model.predict(X.iloc[test_idx])))
        plain = new_model().fit(X.iloc[train_idx][baseline], y[train_idx])
        base_mae.append(mean_absolute_error(y[test_idx], plain.predict(X.iloc[test_idx][baseline])))
        label_mean.append(float(y[test_idx].mean()))
    model = new_model().fit(X, y)
    mae = float(np.mean(fold_mae))
    mean_label = float(np.mean(label_mean))
    metrics = {
        "schema": cost.MODEL_SCHEMA, "simulated_labels": True, "target": "machining cost per part (INR)",
        "inputs_in_words": INPUTS_IN_WORDS, "features": features,
        "folds": len(fold_mae), "fold_mae_inr_per_part": [round(v, 2) for v in fold_mae],
        "mean_label_inr_per_part": round(mean_label, 2),
        "mae_pct_of_label": round(100 * mae / mean_label, 2) if mean_label else None,
        "baseline_mae_inr_per_part": round(float(np.mean(base_mae)), 2),
        "baseline_inputs": "material, route category and batch size (no geometry)",
        "designs_in_training": int(designs), "catalog_designs": int(cases.loc[cases["catalog"], "design"].nunique()),
        "designs_per_test_fold": held_designs, "materials": materials, "route_categories": families,
        "batch_sizes": list(batch_sizes), "sklearn": sklearn.__version__,
    }
    if not kept.empty:
        kept_X = cost.model_matrix(kept.to_dict("records"), materials, families)[features]
        metrics["kept_back_design"] = keep_back
        metrics["kept_back_cases"] = int(len(kept))
        metrics["kept_back_mae_inr_per_part"] = round(float(mean_absolute_error(kept[LABEL], model.predict(kept_X))), 2)
    path = cost.model_path()
    trained_at = timezone.now()
    if save:
        path.parent.mkdir(parents=True, exist_ok=True)
        joblib.dump({"model": model, "features": features, "schema": cost.MODEL_SCHEMA, "materials": materials,
                     "families": families, "trained_at": trained_at.isoformat(), "sklearn": sklearn.__version__}, path)
        cost._model_cache.clear()
    held = max(held_designs)
    note = (f"STEP-based gradient boosting on {len(cases):,} cases from {designs} designs; whole designs held out "
            f"({len(fold_mae)}-fold, about {held} designs per test fold): MAE {mae:.2f} INR per part "
            f"({metrics['mae_pct_of_label']:.1f} % of the average); without the geometry "
            f"{metrics['baseline_mae_inr_per_part']:.2f}. "
            + (f"{keep_back} kept back for a fresh STEP upload (MAE {metrics['kept_back_mae_inr_per_part']:.2f}). "
               if not kept.empty else "") + LABEL_NOTE)
    return CostModelRun.objects.create(trained_at=trained_at, cases=len(cases), designs=int(designs),
                                       test_designs=held, mae_inr_per_part=round(mae, 2),
                                       model_file=str(path) if save else "", metrics=metrics, note=note)
