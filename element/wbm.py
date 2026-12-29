"""Offline re-score of the published CHGNet Matbench Discovery submission.

No model inference, policy training, or candidate promotion takes place here.
Data release and upstream score definition are pinned to avoid mixing vintages.
"""

import argparse
import hashlib
import json
import platform
import time
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

FILES = {
    "summary": ("71653870", "68441da399d68f0da3183c692f51b115957e8da1e2ed809fd03e8859302992a2"),
    "chgnet": ("71653801", "b46584771b4612fd6a2d7020490a0d108b62d53d38f447cc79e5bfc530183496"),
}
VERSION = "2026-11-19"
REVISION = "90a993954fb5ddc1417ac6b8f9aebeae200d5d8b"
METRICS = f"https://github.com/janosh/matbench-discovery/blob/{REVISION}/matbench_discovery/metrics/discovery.py"
HULL = "e_above_hull_mp2020_corrected_ppd_mp"
FORM = "e_form_per_atom_mp2020_corrected"


def _metrics(truth, pred, absent, outliers):
    valid = np.isfinite(pred)
    stable = truth <= 0
    selected = (pred <= 0) & valid
    n = len(truth)
    tp = int(np.sum(stable & selected))
    fp = int(np.sum(~stable & selected))
    fn = int(np.sum(stable & ~selected))
    tn = n - tp - fp - fn
    errors = pred[valid] - truth[valid]
    precision = tp / (tp + fp) if tp + fp else None
    recall = tp / (tp + fn) if tp + fn else None
    f1 = 2 * tp / (2 * tp + fp + fn) if precision is not None and recall is not None else None
    tot = np.sum((truth[valid] - truth[valid].mean()) ** 2) if len(errors) else 0
    return dict(
        n=n,
        TP=tp,
        FP=fp,
        FN=fn,
        TN=tn,
        missing_preds=int((~valid).sum()),
        raw_missing=int(absent.sum()),
        masked_outliers=int(outliers.sum()),
        Precision=precision,
        Recall=recall,
        F1=f1,
        Accuracy=(tp + tn) / n,
        DAF=precision * n / (tp + fn) if precision is not None and tp + fn else None,
        MAE=float(np.abs(errors).mean()) if len(errors) else None,
        RMSE=float(np.sqrt(np.mean(errors**2))) if len(errors) else None,
        R2=float(1 - np.sum(errors**2) / tot) if tot else None,
    )


def score(reference, predictions):
    """Align by WBM identifier, quantize hull arithmetic to integer µeV/atom."""
    if not reference.index.is_unique or not predictions.index.is_unique:
        raise ValueError("Duplicate WBM identifiers")
    if not predictions.index.isin(reference.index).all():
        raise ValueError("Unknown prediction identifier")
    pred = predictions.reindex(reference.index).to_numpy(dtype=float)
    formation = reference[FORM].to_numpy(dtype=float)
    truth = reference[HULL].to_numpy(dtype=float)
    unique = reference["unique_prototype"].to_numpy()
    if unique.dtype.kind != "b" or not np.isfinite(truth).all() or not np.isfinite(formation).all():
        raise ValueError("Incomplete WBM references")
    missing = ~np.isfinite(pred)
    outliers = ~missing & (np.abs(pred - formation) > 5)
    pred = np.where(outliers | missing, np.nan, pred)
    grid = 10**6
    estimated = (np.rint(pred * grid) + np.rint(truth * grid) - np.rint(formation * grid)) / grid
    return {
        "full_test_set": _metrics(truth, estimated, missing, outliers),
        "unique_prototypes": _metrics(
            truth[unique], estimated[unique], missing[unique], outliers[unique]
        ),
    }


def run(directory=".element/archives", fetch=False):
    start = time.perf_counter()
    directory = Path(directory)
    inputs = {}
    paths = {}
    for key, (file_id, expected) in FILES.items():
        path = directory / f"{key}.csv.gz"
        if not path.is_file() and fetch:
            from .sources import download

            path = Path(download("wbm", key, directory)["path"])
        with path.open("rb") as stream:
            if hashlib.file_digest(stream, "sha256").hexdigest() != expected:
                raise ValueError(f"WBM version mismatch for {key}")
        paths[key] = path
        inputs[key] = dict(file_id=file_id, sha256=expected, bytes=path.stat().st_size)
    truth = pd.read_csv(
        paths["summary"],
        usecols=["material_id", FORM, HULL, "unique_prototype"],
        index_col="material_id",
    )
    predictions = pd.read_csv(paths["chgnet"], index_col="material_id")["e_form_per_atom"]
    result = score(truth, predictions)
    return dict(
        benchmark="Matbench Discovery, published CHGNet 0.3.0 predictions, local re-scoring",
        calculated_at=datetime.now(timezone.utc).isoformat(),
        version=VERSION,
        inputs=inputs,
        metrics=result,
        definition=METRICS,
        source="Riebesell et al., https://doi.org/10.1038/s42256-025-01055-1, files via Matbench Discovery",
        protocol="Fixed MP2020 DFT hull, stable at ≤0 eV/atom, 1 µeV rounding, >5 eV/atom formation errors masked. Missing predictions count as unstable and are excluded from regression.",
        units="MAE and RMSE in eV/atom, DAF is precision divided by subset prevalence.",
        limits="No local inference on WBM. Full chemistry extends beyond this workstation's search domain. MPtrj training may overlap MP references. Prototype filtering does not prove independence.",
        original_inference_cost=None,
        rescoring_seconds=time.perf_counter() - start,
        environment=dict(
            python=platform.python_version(),
            machine=platform.machine(),
            numpy=np.__version__,
            pandas=pd.__version__,
        ),
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--directory", default=".element/archives")
    parser.add_argument("--fetch", action="store_true", help="Retrieve the two pinned files if absent")
    args = parser.parse_args()
    print(json.dumps(run(args.directory, args.fetch), allow_nan=False, ensure_ascii=False, indent=2))
