"""Bounded multi-objective search over the local prototype population."""

from collections import Counter

import numpy as np
from scipy.spatial.distance import cdist
from sklearn.gaussian_process import GaussianProcessRegressor
from sklearn.gaussian_process.kernels import Matern

from . import crystals as xt
from . import storage as st


def pareto(points):
    """Return the nondominated mask for finite minimization objectives."""
    p = np.asarray(points, dtype=float)
    if not len(p):
        return []
    if p.ndim != 2 or not np.all(np.isfinite(p)):
        raise ValueError("Invalid Pareto objectives")
    return [not bool(np.any(np.all(p <= v, axis=1) & np.any(p < v, axis=1))) for v in p]


def rank(results, cfg):
    valid = []
    for r in results:
        r.update(pareto=False, meets=False)
        if r["status"] != "converged" or r.get("bulk_modulus") is None or r.get("uncertainty") is None:
            continue
        b = r["bulk_modulus"] - cfg.uncertainty_penalty * r["uncertainty"]
        d = r["density"]
        r.update(
            score=(1 - cfg.density_weight) * b / 150 - cfg.density_weight * d / 4,
            conservative_bulk=b,
            meets=b >= cfg.bulk_min and d <= cfg.density_max,
        )
        valid.append(r)
    mask = pareto([[r["density"], -r["conservative_bulk"]] for r in valid])
    for r, on_front in zip(valid, mask):
        r["pareto"] = on_front
    feasible = [r for r in valid if r["meets"]]
    for r in feasible:
        r["feasible_front"] = r["pareto"]
    return valid


def features(a, extended=False):
    counts = Counter(a.get_chemical_symbols())
    d = xt.describe(a)
    return [
        *(counts[k] / len(a) for k in xt.LEGACY),
        d["density"] / 4,
        d["volume"] / len(a) / 20,
        d["min_distance"] / 3,
        len(set(d["equivalent_atoms"])) / 4,
        *([counts[k] / len(a) for k in ("B", "C", "N")] if extended else []),
    ]


def make_pool(cfg):
    from .physics import identity

    allowed = set(identity(cfg.settings.model_dump())["elements"]) & set(cfg.elements)
    out = []
    if cfg.material_ids:
        bank = [(m["name"], xt.atoms_from(m), m["id"]) for m in map(st.material, cfg.material_ids)]
    else:
        seeds = xt.prototypes()
        if set(cfg.prototypes) - set(seeds):
            raise ValueError("Unknown prototype")
        bank = [(key, seeds[key], None) for key in (cfg.prototypes or seeds)]
    for name, a, mid in bank:
        if len(a) > cfg.max_atoms or not set(a.get_chemical_symbols()) <= allowed:
            continue
        d = xt.describe(a)
        if d["formula"] in cfg.exclude or name in cfg.exclude or mid in cfg.exclude:
            continue
        if any(i >= len(a) for i in cfg.settings.fixed):
            raise ValueError("Absent constrained site")
        out.append(
            {
                "key": len(out),
                "name": name,
                "base": st.geometry(a),
                "material_id": mid,
                "features": features(a, bool(allowed - set(xt.LEGACY))),
                "formula": d["formula"],
                "origin": d["info"],
            }
        )
    return out


def choose(pool, cfg, results, memory):
    """One decision at a time. UCB explores property variation, not scientific fit error."""
    used = {r["pool_key"] for r in results}
    available = [p for p in pool if p["key"] not in used]
    if not available:
        return None
    rng = np.random.default_rng([cfg.seed, len(results)])
    training = [
        r for r in memory + results if r.get("score") is not None and r["status"] == "converged"
    ]
    x = np.array([p["features"] for p in available])
    z = np.array([r["features"] for r in training])
    diversity = cdist(x, z).min(axis=1) if len(z) else np.ones(len(x))
    acquisition = None
    parent = None
    strength = 0.48
    if cfg.policy == "random":
        i = int(rng.integers(len(x)))
    elif cfg.policy == "enumerate" or cfg.material_ids:
        i = 0
    elif cfg.policy == "evolution" and training:
        elite = [r for r in training if r.get("pareto")] or training
        parent = elite[int(rng.integers(len(elite)))]
        distances = cdist(x, [parent["features"]]).ravel()
        i = int(np.argmin(distances))
    else:
        # Reward short bonds and oxygen networks weakly during cold start.
        prior = 0.18 * x[:, 3] - 0.15 * x[:, 4] - 0.15 * x[:, 6]
        acquisition = prior + 0.15 * np.minimum(diversity, 1) + rng.uniform(-0.06, 0.06, len(x))
        if len(z) >= 2:
            gp = GaussianProcessRegressor(
                kernel=Matern(length_scale=0.7, nu=1.5), alpha=0.03, optimizer=None, normalize_y=True
            ).fit(z, [r["score"] for r in training])
            mean, sigma = gp.predict(x, return_std=True)
            acquisition = mean + 1.1 * sigma + 0.08 * np.minimum(diversity, 1) + 0.4 * prior
            strength = 0.3 if any(r["meets"] for r in training[-3:]) else 0.8
        i = int(np.argmax(diversity) if rng.random() < 0.15 else np.argmax(acquisition))
    pick = available[i]
    seed = int(rng.integers(2**32))
    a = xt.atoms_from(pick["base"])
    if not pick["material_id"]:
        a.info = pick["origin"]
        a = xt.mutate(a, seed, strength)
    return (
        pick,
        a,
        {
            "seed": seed,
            "strength": strength if not pick["material_id"] else 0,
            "acquisition": float(acquisition[i]) if acquisition is not None else None,
            "elite": parent["id"] if parent else None,
            "training_ids": [r["id"] for r in training],
        },
    )


def novelty(a, references):
    same = [m for m in references if xt.composition(a) == m["composition"]]
    hits = [m["id"] for m in same if xt.matches(a, xt.atoms_from(m))]
    return {
        "novelty": (
            "Known local structure"
            if hits
            else "Known composition, unmatched structure"
            if same
            else "Unmatched in local library"
        ),
        "matches": hits,
        "matching": xt.MATCH,
    }


def summary(results):
    valid = [r for r in results if r["status"] == "converged"]
    return dict(
        count=len(results),
        status_counts=dict(Counter(r["status"] for r in results)),
        attempted=sum(bool(r.get("attempted")) for r in results),
        converged=len(valid),
        fits=sum(r.get("bulk_modulus") is not None for r in valid),
        hits=sum(r["meets"] for r in valid),
        front=sum(r["pareto"] for r in valid),
        verified=sum(r.get("verification_status") == "converged" for r in valid),
        corroborated=sum(bool(r.get("corroborated")) for r in valid),
        unique_compositions=len(set(r["formula"] for r in valid)),
        levels=dict(Counter(r["validation"] for r in results)),
    )
