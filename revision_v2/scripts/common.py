"""Shared settings for authorized analyses. Keep local data outside this repository."""

from pathlib import Path
import os, json
import pandas as pd
import numpy as np

R = Path(__file__).resolve().parents[1]
D = R
P = Path(os.environ["ADHF_INPUT"]).resolve()
work = Path(os.environ["ADHF_OUTPUT"]).resolve()
if any(p.is_relative_to(R.parent) for p in (P, work)) or work == P or work in P.parents:
    raise ValueError("Choose separate protected directories outside the repository.")
A, V = work / "audit", work / "private"
for directory in (A, V):
    directory.mkdir(parents=True, exist_ok=True)


def connection(name):
    import psycopg2

    db = psycopg2.connect(service=os.environ["ADHF_" + name.upper() + "_SERVICE"])
    db.set_session(readonly=True)
    return db


def pred(co):
    name = (
        "mimic_oof_predictions.csv" if co == "mimic" else "eicu_primary_predictions.csv"
    )
    return pd.read_csv(P / "model_r8" / name, index_col="stay_id")

rx = "furosem|frusem|lasix|bumetan|bumex|torsem|torasem|demadex|ethacryn|edecrin|thiazide|diuril|hctz|metolaz|zarox|acetazol|diamox|spironol|aldact|epleren|inspra|amiloride|triamter|chlorthalid|indapamide|mannitol|tolvaptan|samsca|conivaptan"
