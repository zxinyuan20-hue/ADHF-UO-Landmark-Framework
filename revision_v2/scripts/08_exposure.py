from common import *

stats = []


def add(co, n, v):
    v = v.dropna()
    stats.append([co, n, len(v), *v.quantile([0.25, 0.5, 0.75])])


loop = "furosem|frusem|lasix|bumetan|bumex|torsem|torasem|demadex|ethacryn|edecrin"


def flag(f):
    return idx.isin(f.stay_id)


idx = pred("eicu").index
e = pd.DataFrame(index=idx)
ix = pd.read_csv(P / "eicu_index_order_audit.csv", index_col="stay_id").loc[idx]
dose = pd.to_numeric(
    ix.dosage.str.extract(r"(?i)^\s*(\d*\.?\d+)\s*mg\s*$", expand=False)
)
for name, pat in [("furo", "furosem|lasix"), ("bum", "bumetan|bumex")]:
    add(
        "eicu",
        name + "_index_order_mg",
        dose[ix.drugname.str.contains(pat, case=False)],
    )
e["index_numeric"] = dose.notna()
a = pd.read_csv(V / "orders.csv").join(ix.t0, on="stay_id")
a["dt"] = a.drugstartoffset - a.t0
a = a[a.drugordercancelled == "No"]
a["loop"] = a.drugname.str.contains(loop, case=False)
i = pd.read_csv(P / "eicu_loop_infusions.csv")
i = i[i.stay_id.isin(idx)].copy()
i["dt"] = i.infusionoffset - i.t0
e["prior"] = flag(a[a.dt.between(-360, 0, inclusive="left")]) | flag(
    i[i.dt.between(-360, 0, inclusive="left")]
)
i = i[i.dt.between(0, 1440, inclusive="left")].copy()
i["rate"] = pd.to_numeric(i.drugrate, errors="coerce")
e["infusion_record"] = flag(i)
e["positive_mg_hr"] = flag(i[i.drugname.str.contains("mg/hr") & (i.rate > 0)])
for drug in ["Furosemide", "Bumetanide"]:
    z = i[(i.drugname == drug + " (mg/hr)") & (i.rate > 0)]
    add("eicu", drug + "_median_positive_mg_hr", z.groupby("stay_id").rate.median())
    add(
        "eicu",
        drug + "_record_span_h_not_duration",
        z.groupby("stay_id").dt.agg(lambda v: (v.max() - v.min()) / 60),
    )
for name, lo, hi in [("early", 1, 360), ("late", 360, 1440)]:
    z = a[a.dt.between(lo, hi, inclusive="left")]
    e[name + "_loop_order"] = flag(z[z.loop])
    e[name + "_other_order"] = flag(z[~z.loop])
    e[name + "_infusion"] = flag(
        i[i.dt.between(lo if lo > 1 else 0, hi, inclusive="left")]
    )
e["one_time_proxy"] = (
    ix.frequency.str.upper().str.fullmatch(
        "ONETIME|ONCE|ONCE X1|ONE|ONCE X 1|ONE TIME|1XONLY", na=False
    )
    & ~ix.prn.eq("Yes")
    & ~flag(a[a.dt.between(1, 1440, inclusive="left")])
    & ~e.infusion_record
    & ~e.prior
    & (a[a.dt == 0].groupby("stay_id").size().reindex(idx) == 1)
)
e.to_csv(V / "eicu_flags.csv")
print(e.sum())
idx = pred("mimic").index
m = pd.DataFrame(index=idx)
f = pd.read_csv(V / "input.csv")
assert len(f) == len(pd.read_csv(V / "extra.csv")) and f.amountuom.eq("mg").all()
m["pre_input"] = flag(f[f.lo < 0])
f = f[(f.amount > 0) & (f.hi > 0)].sort_values("lo").copy()
p = f[f.rate.isna()]
z = f[f.rate.notna()].copy()
assert (
    p.ordercategorydescription.eq("Drug Push").all()
    and z.rateuom.eq("mg/hour").all()
    and (z.hi > z.lo).all()
)
assert not p.duplicated(["stay_id", "lo", "itemid"]).any()
np.testing.assert_allclose(z.rate * (z.hi - z.lo) / 60, z.amount, atol=0.0001)
m["overlap"] = flag(z[z.lo < z.groupby("stay_id").hi.shift()])
m["push0"] = flag(p[p.lo == 0])
m["inf0"] = flag(z[z.lo <= 0])
m["both0"] = m.push0 & m.inf0
m["infusion"] = flag(z)
m["pure_inf"] = m.infusion & ~flag(p)
m["mixed"] = m.infusion & flag(p)
m["push_only"] = ~m.infusion
m["single_input"] = (
    m.push_only & ~m.pre_input & (p.groupby("stay_id").size().reindex(idx) == 1)
)
m["repeat_only"] = m.push_only & ~m.single_input & ~m.pre_input
m["push_early"] = flag(p[(p.lo > 0) & (p.lo < 360)])
m["push_late"] = flag(p[p.lo >= 360])
m["inf_early"] = flag(z[z.lo < 360])
m["inf_late"] = flag(z[z.hi > 360])
m["new_inf_late"] = m.inf_late & ~m.inf_early
m["late_active"] = m.inf_late | m.push_late
m["late_none"] = ~m.late_active
m["late_stepup"] = flag(
    z[
        (z.lo >= 360)
        & (z.lo == z.groupby(["stay_id", "itemid"]).hi.shift())
        & (z.rate > 1.1 * z.groupby(["stay_id", "itemid"]).rate.shift())
    ]
)
m["inf_clean"] = m.infusion & ~m.overlap & ~m.pre_input
for drug, items in [("furo", [221794, 228340]), ("bum", [229639])]:
    d = f[
        f.itemid.isin(items) & ~f.stay_id.isin(m.index[m.overlap | m.pre_input])
    ].copy()
    s = d[d.rate.notna()]
    b = d[d.rate.isna()]

    def put(n, v):
        add("mimic", drug + "_" + n, v)

    put("initial_push_mg", b[b.lo == 0].groupby("stay_id").amount.sum())
    put("initial_infusion_mg_h", s[s.lo == 0].groupby("stay_id").rate.first())
    hours = (s.hi.clip(upper=1440) - s.lo) / 60
    put("infusion_hours", hours.groupby(s.stay_id).sum())
    put(
        "weighted_mg_h",
        (hours * s.rate).groupby(s.stay_id).sum() / hours.groupby(s.stay_id).sum(),
    )
    sums = []
    for lo, hi in [(0, 360), (360, 1440), (0, 1440)]:
        dur = (s.hi.clip(upper=hi) - s.lo.clip(lower=lo)).clip(lower=0)
        mg = (
            pd.concat(
                [
                    s.amount * dur / (s.hi - s.lo),
                    b.amount * b.lo.between(lo, hi, inclusive="left"),
                ]
            )
            .groupby(d.stay_id)
            .sum()
        )
        sums.append(mg)
        put(str(lo // 60) + "_" + str(hi // 60) + "h_mg_exposed", mg[mg > 0])
        put(
            str(lo // 60) + "_" + str(hi // 60) + "h_mg_all_clean",
            mg.reindex(idx[~(m.overlap | m.pre_input)], fill_value=0),
        )
    np.testing.assert_allclose(sums[0] + sums[1], sums[2])
pd.DataFrame(stats, columns="cohort measure n q25 median q75".split()).to_csv(
    A / "dose.csv", index=False
)
print(m.sum())
raw = pd.read_csv(V / "emar_keys.csv")
# Some local loads repeated identical rows. Count each event key once.
raw = raw.drop_duplicates()
assert not raw.duplicated(
    ["stay_id", "emar_id"]
).any(), "Resolve conflicting eMAR event keys before analysis"
a = raw[raw.medication.str.contains(rx, case=False, na=False)].copy()
assert len(a.drop_duplicates(["stay_id", "dt", "medication", "event_txt"])) == len(
    pd.read_csv(V / "emar.csv").drop_duplicates()
)
a["loop"] = a.medication.str.contains(loop, case=False)
a["drug"] = np.select(
    [
        a.medication.str.contains("furosem|lasix", case=False),
        a.medication.str.contains("bumetan|bumex", case=False),
    ],
    ["f", "b"],
    "other",
)
a["same"] = a.drug == a.stay_id.map(
    p[p.lo == 0].groupby("stay_id").itemid.first().map({221794: "f", 229639: "b"})
)
m["emar_available"] = flag(raw[raw.dt >= 0])
a = a[
    ~a.event_txt.isin(
        ["Not Given", "Not Started", "Not Confirmed", "Not Stopped", "Hold Dose"]
    )
].copy()
a["positive"] = a.event_txt.str.contains("Administered|Started|Restarted|Confirmed")
m["prior"] = m.pre_input | flag(
    a[(a.dt < 0) & ~(a.same & (a.dt >= -60) & a.event_txt.eq("Administered"))]
)
for name, l, h in [("early", 0, 360), ("late", 360, 1440)]:
    q = a[a.positive & a.dt.between(l, h, inclusive="left")]
    m["other_" + name] = flag(q[~q.loop])
    m["emar_loop_" + name] = flag(q[q.loop])
    m["extra_loop_signal_" + name] = flag(q[q.loop]) & ~(
        m.inf_late | m.push_late if l else m.push0 | m.inf_early
    )
for tol in [60, 15]:
    match = a.same & a.dt.abs().le(tol) & a.event_txt.eq("Administered")
    ok = (
        flag(a[match])
        & ~flag(a[~match])
        & (a.groupby("stay_id").size().reindex(idx) == 1)
    )
    if tol == 60:
        m["single_screen"] = (
            m.single_input & ~flag(a[~match]) & ~flag(a[a.duplicated("stay_id", False)])
        )
        m["single_confirmed"] = m.single_input & ok & m.emar_available
    else:
        m["single_confirmed15"] = m.single_input & ok & m.emar_available
m["single_exact"] = m.single_confirmed & flag(a[a.dt == 0])
m["late_none_screen"] = m.late_none & ~m.other_late & ~m.emar_loop_late
m.to_csv(V / "mimic_flags.csv")
print(m.sum())
