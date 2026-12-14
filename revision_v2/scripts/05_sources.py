from common import *


def save(name, q, params):
    cur.execute(q, params)
    f = pd.DataFrame(cur.fetchall(), columns=[x.name for x in cur.description])
    f.to_csv(V / (name + ".csv"), index=False)
    print(name, len(f), flush=True)


e = pred("eicu")
with connection("eicu") as db, db.cursor() as cur:
    save(
        "orders",
        "select patientunitstayid stay_id,drugname,drugstartoffset,drugstopoffset,drugorderoffset,drugordercancelled,dosage,frequency,routeadmin,prn from eicu.medication where patientunitstayid=any(%s) and lower(drugname) ~ %s",
        (e.index.tolist(), rx),
    )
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
        "time", cte + "select stay_id,extract(epoch from t0-intime)/60 age from t", args
    )
    save(
        "extra",
        cte
        + """select stay_id,label,extract(epoch from starttime-t0)/60 dt,amount,amountuom,statusdescription from t join mimiciv_icu.inputevents using(stay_id) join mimiciv_icu.d_items using(itemid) where lower(label) ~ %s and starttime<t0+interval '24 hour' and endtime>=t0-interval '6 hour'""",
        args + (rx,),
    )
    save(
        "emar",
        cte
        + """select stay_id,extract(epoch from charttime-t0)/60 dt,medication,event_txt from t join mimiciv_hosp.emar using(hadm_id) where charttime>=t0-interval '6 hours' and charttime<t0+interval '24 hour' and lower(medication) ~ %s""",
        args + (rx,),
    )
    save(
        "availability",
        cte
        + """select stay_id,count(*) records from t join mimiciv_hosp.emar using(hadm_id) where charttime>=t0 and charttime<t0+interval '24 hour' group by 1""",
        args,
    )
