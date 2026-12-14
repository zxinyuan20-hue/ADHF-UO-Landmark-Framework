from common import *
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import log_loss
from sklearn.preprocessing import StandardScaler
import itertools, warnings
from sklearn.exceptions import ConvergenceWarning

warnings.simplefilter("error", ConvergenceWarning)
c = json.loads((D / "config/model_r4a.json").read_text())


def data(co):
    f = pd.read_csv(V / f"{co}_pred.csv", index_col="stay_id")
    assert f.index.is_unique
    pd.testing.assert_frame_equal(f.drop(columns="U1"), pred(co), check_exact=False)

    def get(n):
        return pd.read_csv(P / f"analysis_r3/{co}_{n}.csv", index_col="stay_id").loc[
            f.index
        ]

    u = get("urine_provenance").iloc[:, :6].values
    w = get("outcome_registry").weight_kg.values
    x = np.c_[u[:, :3].sum(1) / (6 * w), (u[:, 2] - u[:, 0]) / (2 * w)]
    np.testing.assert_allclose(
        x, get("X_landmark")[["early_uo_ml_kg_h", "uo_last_minus_first_ml_kg_h"]]
    )
    np.testing.assert_array_equal(u[:, 3:].sum(1) / (18 * w) < 0.5, f.primary_outcome)
    return f, x


m, x = data("mimic")
e, z = data("eicu")
o = m.outer_fold.values
y = m.primary_outcome.to_numpy(int)


def fit(a, b, C, r):
    sc = StandardScaler().fit(x[a])
    v = sc.transform(x[a])
    kn = np.quantile(v[:, 0], [0.05, 0.35, 0.65, 0.95])

    def basis(t):
        h = np.maximum(t[:, 0, None] - kn, 0) ** 3
        d = (h[:, :3] - h[:, 3:]) / (kn[3] - kn[:3])
        return np.c_[t, (d[:, :2] - d[:, 2:]) * (kn[3] - kn[:2]) / (kn[3] - kn[0]) ** 2]

    s = StandardScaler().fit(basis(v))
    model = LogisticRegression(
        penalty="elasticnet",
        solver="saga",
        C=C,
        l1_ratio=r,
        random_state=c["seed"],
        tol=1e-6,
        max_iter=20000,
    ).fit(s.transform(basis(v)), y[a])
    return model.predict_proba(s.transform(basis(sc.transform(b))))[:, 1]


out = []
grid = list(itertools.product(c["logistic_C"], c["logistic_l1_ratio"]))
for k, par, saved in json.loads((A / "tuning.json").read_text()):
    train = o != k
    fold = o.copy()
    if k:
        fold[train] = pd.read_csv(
            P / f"analysis_r3/mimic_inner_folds_outer_{k}.csv", index_col="stay_id"
        ).loc[m.index[train], "inner_fold"]
    assert set(fold[train]) == set(range(1, 6))
    assert not set(m.patient_group[train]) & set(m.patient_group[~train])
    loss = []
    for v in grid:
        pp = np.full(len(y), np.nan)
        for j in range(1, 6):
            a = train & (fold != j)
            b = train & (fold == j)
            assert not set(m.patient_group[a]) & set(m.patient_group[b])
            pp[b] = fit(a, x[b], *v)
        loss.append(log_loss(y[train], pp[train]))
    best = grid[np.argmin(loss)]
    assert best == (par["C"], par["l1_ratio"])
    err = max(
        abs(fit(train, x[~train] if k else z, *best) - (m.U1[~train] if k else e.U1))
    )
    delta = max(abs(np.array(loss) - saved))
    assert err < 1e-7 and delta < 1e-7
    out.append([k, *best, err, delta])
print(out)
pd.DataFrame(
    out,
    columns=[
        "fold_0_external",
        "C",
        "ratio",
        "max_probability_error",
        "max_loss_error",
    ],
).to_csv(A / "refit.csv", index=False)
