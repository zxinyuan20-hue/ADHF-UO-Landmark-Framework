from common import *


def save(name, q, params):
    cur.execute(q, params)
    f = pd.DataFrame(cur.fetchall(), columns=[x.name for x in cur.description])
    f.to_csv(V / (name + ".csv"), index=False)
    print(name, len(f), flush=True)


m = pred("mimic")
t = (
    pd.read_csv(P / "mimic_loop_events.csv", usecols=["stay_id", "t0"])
    .drop_duplicates()
    .set_index("stay_id")
)
args = (m.index.tolist(), t.loc[m.index, "t0"].tolist())
cte = """with t as (select stay_id,t0,hadm_id,intime from unnest(%s::bigint[],%s::timestamp[]) a(stay_id,t0) join mimiciv_icu.icustays using(stay_id)) """
with connection("mimiciv") as db, db.cursor() as cur:
    save(
        "emar_keys",
        cte
        + """select stay_id,emar_id,extract(epoch from charttime-t0)/60 dt,medication,event_txt from t join mimiciv_hosp.emar using(hadm_id) where charttime>=t0-interval '6 hours' and charttime<t0+interval '24 hour'""",
        args,
    )
