from common import *

rows = []
for co in ["mimic", "eicu"]:
    ids = pred(co).index
    w = pd.read_csv(
        P / f"analysis_r3/{co}_outcome_registry.csv", index_col="stay_id"
    ).loc[ids, "weight_kg"]
    u = pd.read_csv(
        P / f"analysis_r3/{co}_urine_provenance.csv", index_col="stay_id"
    ).loc[ids]
    if co == "mimic":
        b = pd.read_csv(P / "mimic_urine_events.csv")
        b = b[b.stay_id.isin(ids)].copy()
        for k, v in [("dt", "charttime"), ("entry", "storetime")]:
            b[k] = (pd.to_datetime(b[v]) - pd.to_datetime(b.t0)).dt.total_seconds() / 60
        irr = b.itemid.isin([227488, 227489])
        ok = ~irr & b.value.between(0, 5000)
        age = pd.read_csv(V / "time.csv", index_col="stay_id").age.loc[ids]
    else:
        b = pd.read_csv(P / "eicu_uo_row_classification.csv")
        b = b[b.stay_id.isin(ids)].copy()
        b["dt"] = b.intakeoutputoffset - b.t0
        b["entry"] = b.intakeoutputentryoffset - b.t0
        b["value"] = b.cellvaluenumeric
        irr = b.cellpath.str.contains("irrig", case=False, na=False)
        ok = b.mapped_urine.eq(1)
        ok = ok & b[ok].groupby(["stay_id", "dt"]).value.transform("sum").between(
            0, 5000
        ).reindex(b.index, fill_value=False)
        age = pd.read_csv(P / "eicu_patient_timing.csv", index_col="stay_id").t0.loc[
            ids
        ]
    out = pd.DataFrame(index=ids)
    out["at_zero"] = ids.isin(b.loc[ok & (b.dt == 0), "stay_id"])
    for a, h in [
        (-360, 0),
        (-120, 0),
        (0, 120),
        (120, 240),
        (240, 360),
        (360, 720),
        (720, 1080),
        (1080, 1440),
    ]:
        mask = b.dt.between(a, h, inclusive="left")
        q = b[mask & ok].copy()
        q["hour"] = q.dt // 60

        def rate(z):
            return (
                z.groupby("stay_id").value.sum(min_count=1).reindex(ids)
                / w
                * 60
                / (h - a)
            )

        n = q.groupby("stay_id").hour.nunique().reindex(ids, fill_value=0)
        valid = (age >= -a) & ~ids.isin(b.loc[mask & irr, "stay_id"])
        out[str(a)] = rate(q)
        if a < 0:
            out["valid" + str(a)] = valid & (n == (h - a) // 60)
            out["timely" + str(a)] = out["valid" + str(a)] & ~ids.isin(
                q.loc[~(q.entry <= 0), "stay_id"]
            )
        else:
            j = [0, 120, 240, 360, 720, 1080].index(a)
            z = q[q.entry <= 360] if a < 360 else q
            np.testing.assert_allclose(
                z.groupby("stay_id").value.sum().reindex(ids), u[f"volume_bin_{j}"]
            )
            out["model" + str(a)] = rate(z)
        rows.append(
            [
                co,
                a,
                h,
                len(ids),
                int((age >= -a).sum()),
                b[mask & irr].stay_id.nunique(),
                (n > 0).sum(),
                (valid & (n == (h - a) // 60)).sum(),
                (rate(q) == 0).sum(),
                q[q.dt == a].stay_id.nunique(),
                q[
                    q.entry > (0 if a < 0 else 360 if a < 360 else 1440)
                ].stay_id.nunique(),
            ]
        )
    out.to_csv(V / f"{co}_uo.csv")
df = pd.DataFrame(
    rows,
    columns="cohort start end N in_icu_at_start irrigation any all_hours_valid explicit_zero chart_at_start entered_late".split(),
)
print(df.to_string(index=False))
df.to_csv(A / "urine_checks.csv", index=False)
