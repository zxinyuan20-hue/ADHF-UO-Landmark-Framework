from common import *
import hashlib

sha = lambda p: hashlib.sha256(p.read_bytes()).hexdigest()
for p, h in json.loads((A / "analysis_checks.json").read_text())["sha256"].items():
    assert sha((R if p.startswith("code/") else A.parent) / p.split("/", 1)[1]) == h
m = pd.read_csv(V / "mimic_flags.csv", index_col="stay_id")
z = pd.read_csv(V / "input.csv").query("rate>0 and hi>0").sort_values("lo")
g = z.groupby(["stay_id", "itemid"])
x = z[(z.lo >= 360) & (z.lo == g.hi.shift())].copy()
x["rr"] = z.rate / g.rate.shift()
v = pd.read_csv(V / "mimic_uo.csv", index_col="stay_id")
q = pd.qcut(v[["model0", "model120", "model240"]].mean(axis=1), 4, labels=False)
rows = []
for t in [1.1, 1.25, 1.5]:
    b = m.index.isin(x.loc[x.rr > t, "stay_id"]) & m.inf_clean
    for j in range(4):
        rows.append([t, j + 1, (b & (q == j)).sum(), (m.inf_clean & (q == j)).sum()])
pd.DataFrame(
    rows, columns=["ratio_above", "quartile", "higher", "clean_infusion"]
).to_csv(A / "rate_thresholds.csv", index=False)
d = pd.read_csv(A / "strata_metrics.csv")
assert d.draws.eq(2000).all() and d.notna().all().all() and (d.lower <= d.upper).all()
for co in ["mimic", "eicu"]:
    u = pd.read_csv(V / f"{co}_uo.csv", index_col="stay_id")
    f = pred(co)
    assert f.index.equals(u.index)
    assert np.array_equal(
        u[["360", "720", "1080"]].mean(axis=1) < 0.5, f.primary_outcome
    )
files = [*A.glob("*.csv"), A / "analysis_checks.json", *R.glob("scripts/*.py")]
(A / "analysis_manifest.json").write_text(
    json.dumps({p.name: sha(p) for p in files}, indent=2)
)
print(len(d), len(files))
