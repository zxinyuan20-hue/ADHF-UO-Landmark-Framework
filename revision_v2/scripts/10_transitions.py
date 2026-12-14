from common import *

rows = []
tests = {}
for co in ["mimic", "eicu"]:
    f = pred(co)
    u = pd.read_csv(V / f"{co}_uo.csv", index_col="stay_id").loc[f.index]
    g = pd.read_csv(V / f"{co}_flags.csv", index_col="stay_id").loc[f.index]
    g["all"] = True
    g["timely"] = u["timely-120"]
    g["no_zero"] = ~u.at_zero
    g["no_prior"] = ~g.prior
    y = f.primary_outcome.eq(1)
    g["early_low"] = u["-120"] < 0.5
    g["event"] = y
    g["non_event"] = ~y
    z = u[["360", "720", "1080"]].mean(axis=1)
    assert (z.lt(0.5) == y).all()
    tests[co + "_events_rebuilt"] = int(y.sum())
    for (
        key
    ) in "all event non_event timely no_zero no_prior single_input single_confirmed infusion pure_inf late_active late_none infusion_record one_time_proxy".split():
        if key not in g:
            continue
        s = g[key] & u["valid-120"]
        n = int(s.sum())
        if not n:
            continue
        low = s & g.early_low
        groups = list(f[s].groupby("patient_group").indices.values())
        rng = np.random.default_rng(20261121)
        draws = (
            [
                np.concatenate(
                    [groups[j] for j in rng.integers(len(groups), size=len(groups))]
                )
                for i in range(2000)
            ]
            if n >= 10
            else []
        )
        for name, v in [("0_2", u["0"]), ("6_24", z), ("18_24", u["1080"])]:
            diff = (v - u["-120"])[s].to_numpy()
            ci = (
                np.quantile([np.median(diff[j]) for j in draws], [0.025, 0.975])
                if draws
                else [None, None]
            )
            rows.append(
                [
                    co,
                    key,
                    name,
                    n,
                    len(groups),
                    int(low.sum()),
                    int((s & y).sum()),
                    int((low & y).sum()),
                    int((s & y & ~low).sum()),
                    int((diff < -1e-10).sum()),
                    np.median(diff),
                    *ci,
                ]
            )
    if co == "mimic":
        a = pd.read_csv(V / "emar_keys.csv").drop_duplicates()
        p = pd.read_csv(V / "input.csv")
        tests["coverage_18_24_among_matched"] = int(
            (g.single_confirmed & g.index.isin(a.loc[a.dt >= 1080, "stay_id"])).sum()
        )
        assert (
            g.pure_inf.astype(int) + g.mixed + g.single_input + g.repeat_only == 1
        ).all()
        assert (~g.single_confirmed15 | g.single_confirmed).all() and (
            ~g.single_confirmed | g.single_screen
        ).all()
        for name, items in [("furo", [221794, 228340]), ("bum", [229639])]:
            b = p[
                p.itemid.isin(items)
                & (p.amount > 0)
                & ~p.stay_id.isin(g.index[g.pre_input | g.overlap])
            ]
            for lo, hi in [(0, 360), (360, 1440), (0, 1440)]:
                val = {}
                for r in b.itertuples():
                    value = (
                        (r.amount if lo <= r.lo < hi else 0)
                        if np.isnan(r.rate)
                        else max(0, min(r.hi, hi) - max(r.lo, lo)) * r.rate / 60
                    )
                    val[r.stay_id] = val.get(r.stay_id, 0) + value
                x = np.array(list(val.values()))
                x = x[x > 0]
                d = (
                    pd.read_csv(A / "dose.csv")
                    .set_index("measure")
                    .loc[f"{name}_{lo//60}_{hi//60}h_mg_exposed"]
                )
                assert len(x) == d.n
                np.testing.assert_allclose(
                    np.quantile(x, [0.25, 0.5, 0.75]),
                    d[["q25", "median", "q75"]].astype(float),
                    atol=0.001,
                )
        tests["rate_based_dose_summaries"] = 6
t = pd.DataFrame(
    rows,
    columns="cohort group window n patients pre_below_05 events low_both event_pre_ge05 below_pre delta_median lower upper".split(),
)
t.to_csv(A / "transitions.csv", index=False)
print(
    t[
        (t.window == "6_24")
        & t.group.isin(
            ["all", "event", "single_input", "infusion", "no_prior", "timely"]
        )
    ]
    .round(3)
    .to_string(index=False)
)
import hashlib, sklearn

tests.update(
    numpy=np.__version__,
    sklearn=sklearn.__version__,
    pandas=pd.__version__,
    seed=20261121,
)
files = [
    *V.glob("*.csv"),
    *A.glob("*.csv"),
    *R.glob("scripts/*.py"),
    *D.glob("config/*.json"),
    A / "tuning.json",
]
tests["sha256"] = {
    (
        "code/" + x.relative_to(R).as_posix()
        if x.is_relative_to(R)
        else "result/" + x.relative_to(A.parent).as_posix()
    ): hashlib.sha256(x.read_bytes()).hexdigest()
    for x in files
}
(A / "analysis_checks.json").write_text(json.dumps(tests, indent=2))
