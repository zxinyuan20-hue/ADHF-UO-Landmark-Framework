from common import *
from model_r4_utils import build, candidates
from sklearn.metrics import log_loss, roc_auc_score, average_precision_score
from sklearn.exceptions import ConvergenceWarning
import warnings

warnings.simplefilter("error", ConvergenceWarning)
c = json.loads((D / "config/model_r4a.json").read_text())
s = json.loads((D / "config/analysis_r3.json").read_text())
s["clinical_features"] = []
s["dynamic_features"] = ["uo_last_minus_first_ml_kg_h"]
cols = [s["early_uo_feature"], *s["dynamic_features"]]


def X(co, f):
    x = pd.read_csv(P / f"analysis_r3/{co}_X_landmark.csv", index_col="stay_id").loc[
        f.index, cols
    ]
    assert x.notna().all().all()
    return x


m = pred("mimic")
x = X("mimic", m)
y = m.primary_outcome.astype(int)
o = m.outer_fold
assert m.groupby("patient_group").outer_fold.nunique().max() == 1
tuning = []
for k in [1, 2, 3, 4, 5, 0]:
    tr = o.index[o != k]
    fold = (
        pd.read_csv(
            P / f"analysis_r3/mimic_inner_folds_outer_{k}.csv", index_col="stay_id"
        ).inner_fold.loc[tr]
        if k
        else o
    )
    assert (
        fold.notna().all()
        and fold.groupby(m.loc[tr, "patient_group"]).nunique().max() == 1
    )
    scores = []
    for par in candidates("B0", c):
        ip = pd.Series(index=tr, dtype=float)
        for j in sorted(fold.unique()):
            a = tr[fold != j]
            b = tr[fold == j]
            ip.loc[b] = (
                build("E1", par, c, s)
                .fit(x.loc[a], y.loc[a])
                .predict_proba(x.loc[b])[:, 1]
            )
        scores.append(log_loss(y.loc[tr], ip))
    best = candidates("B0", c)[np.argmin(scores)]
    tuning.append([k, best, scores])
    pipe = build("E1", best, c, s).fit(x.loc[tr], y.loc[tr])
    if k:
        m.loc[o == k, "U1"] = pipe.predict_proba(x[o == k])[:, 1]
(A / "tuning.json").write_text(json.dumps(tuning))
e = pred("eicu")
e["U1"] = pipe.predict_proba(X("eicu", e))[:, 1]
rows = []
for co, f in [("mimic", m), ("eicu", e)]:
    f.to_csv(V / f"{co}_pred.csv")
    groups = list(f.groupby("patient_group").indices.values())
    rng = np.random.default_rng(c["seed"])
    yy = f.primary_outcome.values
    pp = f[["B0", "U1", "E1"]].values

    def score(idx):
        y = yy[idx]
        p = pp[idx]
        return np.array(
            [
                [
                    roc_auc_score(y, v),
                    average_precision_score(y, v),
                    np.mean((v - y) ** 2),
                    log_loss(y, v),
                ]
                for v in p.T
            ]
        )

    point = score(np.arange(len(f)))
    draw = []
    for i in range(2000):
        idx = np.concatenate(
            [groups[j] for j in rng.integers(len(groups), size=len(groups))]
        )
        if np.unique(yy[idx]).size > 1:
            draw.append(score(idx))
    z = np.array(draw)
    for name, j, h in [
        ("B0", 0, None),
        ("U1", 1, None),
        ("E1", 2, None),
        ("U1-B0", 1, 0),
        ("E1-U1", 2, 1),
    ]:
        v = point[j] if h is None else point[j] - point[h]
        l, u = np.quantile(
            z[:, j] if h is None else z[:, j] - z[:, h], [0.025, 0.975], axis=0
        )
        for i, metric in enumerate(["AUROC", "AP", "Brier", "log_loss"]):
            rows.append([co, name, metric, v[i], l[i], u[i], len(draw)])
pd.DataFrame(
    rows, columns=["cohort", "model", "metric", "estimate", "lower", "upper", "draws"]
).to_csv(A / "trajectory.csv", index=False)
