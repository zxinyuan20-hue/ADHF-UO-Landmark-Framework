from common import *

m = pred("mimic")
t = (
    pd.read_csv(P / "mimic_loop_events.csv", usecols=["stay_id", "t0"])
    .drop_duplicates()
    .set_index("stay_id")
)
assert t.index.is_unique
with connection("mimiciv") as db, db.cursor() as cur:
    cur.execute(
        """with t as (select * from unnest(%s::bigint[],%s::timestamp[]) t(stay_id,t0))
 select t.stay_id, i.itemid,i.orderid,i.linkorderid,extract(epoch from i.starttime-t.t0)/60 as lo,extract(epoch from i.endtime-t.t0)/60 as hi,i.amount,i.amountuom,i.rate,i.rateuom,i.statusdescription,i.ordercategorydescription
 from t join mimiciv_icu.inputevents i using(stay_id) where i.itemid in (221794,228340,229639) and i.starttime<t.t0+interval '24 hour' and i.endtime>=t.t0-interval '6 hour'""",
        (m.index.tolist(), t.loc[m.index, "t0"].tolist()),
    )
    f = pd.DataFrame(cur.fetchall(), columns=[x.name for x in cur.description])
    f.to_csv(V / "input.csv", index=False)
    print(
        f.groupby(
            [
                "itemid",
                "amountuom",
                "rateuom",
                "ordercategorydescription",
                "statusdescription",
            ],
            dropna=False,
        )
        .size()
        .to_string()
    )
