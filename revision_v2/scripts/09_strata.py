from common import *
from sklearn.metrics import roc_auc_score, average_precision_score, log_loss

results = []
curves = []
counts = []
cross = []


def metrics(d):
    y = d.primary_outcome.to_numpy(int)
    g, codes = np.unique(d.patient_group, return_inverse=True)
    r = np.random.default_rng(20261121)
    w = np.vstack(
        [
            np.ones(len(g)),
            *[
                np.bincount(r.integers(len(g), size=len(g)), minlength=len(g))
                for _ in range(2000)
            ],
        ]
    )[:, codes]
    n = w.sum(1)
    pos = w @ y
    keep = (pos > 0) & (pos < n)
    w = w[keep]
    n = n[keep]
    pos = pos[keep]
    out = {}
    for name in ["B0", "B2", "U1", "E1"]:
        p = d[name].to_numpy()
        ix = np.argsort(-p)
        end = np.r_[np.diff(p[ix]) != 0, True]
        tp = (w[:, ix] * y[ix]).cumsum(1)[:, end]
        tot = w[:, ix].cumsum(1)[:, end]
        fp = tot - tp
        auc = 1 - (
            (fp + np.column_stack([np.zeros(len(tp)), fp[:, :-1]]))
            * 0.5
            * np.diff(tp, axis=1, prepend=0)
        ).sum(1) / pos / (n - pos)
        ap = (tp / np.maximum(tot, 1) * np.diff(tp, axis=1, prepend=0)).sum(1) / pos
        out[name] = np.column_stack(
            [
                auc,
                ap,
                w @ ((p - y) ** 2) / n,
                -w @ (y * np.log(p) + (1 - y) * np.log1p(-p)) / n,
                w @ p / n - pos / n,
            ]
        )
        np.testing.assert_allclose(
            out[name][0, :4],
            [
                roc_auc_score(y, p),
                average_precision_score(y, p),
                np.mean((y - p) ** 2),
                log_loss(y, p),
            ],
            atol=1e-10,
        )
    for a, b in [("E1", "B2"), ("U1", "B0"), ("E1", "U1")]:
        out[a + "-" + b] = out[a] - out[b]
    for name, z in out.items():
        l, h = np.quantile(z[1:], [0.025, 0.975], axis=0)
        for j, v in enumerate(
            ["AUROC", "AP", "Brier", "log_loss", "mean_prediction_minus_observed"]
        ):
            results.append(
                [co, key, len(y), sum(y), name, v, z[0, j], l[j], h[j], len(z) - 1]
            )


for co in ["mimic", "eicu"]:
    f = pd.read_csv(V / f"{co}_pred.csv", index_col="stay_id")
    flags = pd.read_csv(V / f"{co}_flags.csv", index_col="stay_id").loc[f.index]
    u = pd.read_csv(V / f"{co}_uo.csv", index_col="stay_id").loc[f.index]
    if co == "eicu":
        flags["no_late_order"] = ~flags.late_loop_order
    if co == "mimic":
        flags["no_emar_single"] = flags.single_input & ~flags.emar_available
    flags["all"] = True
    flags["paired"] = u["valid-120"]
    flags["on_time"] = u["timely-120"]
    flags["no_t0"] = flags.paired & ~u.at_zero
    flags["paired_no_prior"] = flags.paired & ~flags.prior
    flags["unpaired"] = ~flags.paired
    flags["paired_event"] = flags.paired & f.primary_outcome.eq(1)
    flags["paired_nonevent"] = flags.paired & f.primary_outcome.eq(0)
    use = "all no_emar_single late_none_screen paired paired_no_prior single_input single_screen single_confirmed single_confirmed15 repeat_only infusion inf_clean pure_inf mixed push_late late_active late_none new_inf_late late_stepup other_late infusion_record one_time_proxy late_loop_order no_late_order".split()
    for key, mask in flags.items():
        d = f[mask]
        n = len(d)
        ev = int(d.primary_outcome.sum())
        counts.append(
            [co, key, n, d.patient_group.nunique(), ev, ev / n if n else None]
        )
        if key in use and min(ev, n - ev) >= 10:
            metrics(d)
        for strata, msk in [("all", mask), ("paired", mask & flags.paired)]:
            if not msk.any():
                continue
            a = u[msk].copy()
            a["6_24"] = a[["360", "720", "1080"]].mean(axis=1)
            keys = [
                "0",
                "120",
                "240",
                "360",
                "720",
                "1080",
                "6_24",
                "model0",
                "model120",
                "model240",
            ]
            if strata == "paired":
                keys = ["-120"] + keys
                for t in ["0", "240", "6_24", "1080"]:
                    a[t + "_delta"] = a[t] - a["-120"]
                    keys.append(t + "_delta")
                a["below_pre"] = (a["6_24"] < a["-120"] - 1e-10).astype(int)
                keys.append("below_pre")
            for k in keys:
                v = a[k]
                assert v.notna().all()
                curves.append(
                    [
                        co,
                        key,
                        strata,
                        k,
                        len(v),
                        *v.quantile([0.25, 0.5, 0.75]),
                        v.mean(),
                    ]
                )
    rate = u[["model0", "model120", "model240"]].mean(axis=1)
    for k in (
        ["push_late", "new_inf_late", "late_stepup", "late_active", "other_late"]
        if co == "mimic"
        else ["late_loop_order", "late_infusion"]
    ):
        for j in range(4):
            b = pd.qcut(rate, 4, labels=False) == j
            cross.append(
                [
                    co,
                    k,
                    j + 1,
                    b.sum(),
                    rate[b].min(),
                    rate[b].max(),
                    flags[k][b].sum(),
                    flags[k][b].mean(),
                ]
            )
df = pd.DataFrame(
    results,
    columns="cohort group n events model metric estimate lower upper draws".split(),
)
ref = pd.read_csv(A / "trajectory.csv")
test = ref.merge(
    df[df.group == "all"], on=["cohort", "model", "metric"], validate="1:1"
)
assert len(test) == len(ref) == 40
for k in ["estimate", "lower", "upper", "draws"]:
    np.testing.assert_allclose(test[k + "_x"], test[k + "_y"], atol=1e-10)
df.to_csv(A / "strata_metrics.csv", index=False)
for rows, name, cols in [
    (counts, "strata", "cohort group n patients events risk"),
    (curves, "paired", "cohort group sample minutes n q25 median q75 mean"),
    (
        cross,
        "treatment_by_response",
        "cohort group quartile n min max treated proportion",
    ),
]:
    pd.DataFrame(rows, columns=cols.split()).to_csv(A / (name + ".csv"), index=False)
print("all 40 full model rows and intervals verified")
