# ADHF urine output landmark research framework

This repository accompanies a retrospective six-hour landmark prediction study in MIMIC-IV 3.1 and eICU-CRD 2.0. It is a **limited code framework**, not a complete reproduction package and not a clinical device. No manuscript DOI, public repository URL or public release is claimed yet.

## Scope

The prediction landmark is six hours after an initial qualifying IV loop-diuretic record. The subsequent response window is hours 6–24. The poor-response cutoff is the development-defined lower quartile, approximately 0.718 mL/kg/h, not a diagnostic definition of acute kidney injury. The primary target is prediction under observed care, not the causal effect of a dose change.

Included: study configuration, original read-only extraction-query examples, group-split safeguards, numeric outcome construction, evaluation helpers, a synthetic smoke demonstration, tests and documentation. Excluded: patient data, individual predictions, trained models, local credentials, private logs, manuscript drafts and full model-search/publication pipelines. SQL examples require authorized databases and local schema adaptation; they have not been executed against a fresh database in this release.

## Quick start

Use Python 3.11 and an isolated environment. Install `requirements.txt`, then run from the repository root:

```sh
python -m pip install -r requirements.txt
python -m unittest discover -s tests -v
python scripts/01_demo_pipeline.py --config config/study.json
```

The demonstration generates artificial records in memory. Its `outputs/demo_metrics.json` is explicitly synthetic and cannot be compared with or substituted for the paper's results. The run log is `outputs/logs/01_demo_pipeline.log`. No patient-level file is saved.

## Real-data adaptation

Obtain your own PhysioNet credentialed access, training and signed data-use agreements. Adapt the SQL examples and map their exports into the dictionary in `docs/DATA_DICTIONARY.md`. Implement the study-specific eligibility and observation-density rules before creating outcomes. Never treat absent urine measurements as complete collections without a declared missingness policy.

The actual study used candidate-specific nested tuning, development-based family selection, unchanged external application and additional sensitivity analyses. This scaffold does not implement those full analyses. See `docs/REPRODUCIBILITY_SCOPE.md` before interpreting its scope or describing code availability in a manuscript.

## Data and governance

MIMIC-IV: https://physionet.org/content/mimiciv/3.1/

eICU-CRD: https://physionet.org/content/eicu-crd/2.0/

Do not upload source data, row-level derived records, individual predictions, model binaries or private credentials. Aggregate supporting data require a separate disclosure review before release. Local ethics applicability and author approval remain author responsibilities.

## Authors and release

Xiaohuan Zhuang and Xinyuan Zhang are equal-contributing first authors; Tongnian Fang is the corresponding author. Author roles and final manuscript approval require confirmation. A public URL and stable release identifier should be inserted into the manuscript only after the authors publish this repository.

No software license has been selected by the authors. Public visibility alone does not grant an open-source license. Choose an appropriate license after confirming ownership and third-party requirements.
