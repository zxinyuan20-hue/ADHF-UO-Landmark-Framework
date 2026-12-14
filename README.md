# Prediction beyond early urine output in critically ill adults with recorded heart failure

This repository accompanies the retrospective two-database cohort study by Xiaohuan Zhuang, Xinyuan Zhang and Tongnian Fang. Xiaohuan Zhuang and Tongnian Fang contributed equally. Tongnian Fang is the corresponding author.

**[Current analysis scripts and input requirements](revision_v2/README.md)**

The study predicts recorded urine output averaging below **0.5 mL/kg/h during hours 6–24** using information available by hour 6. Time zero is a qualifying intravenous loop diuretic administration in MIMIC-IV and an order start in eICU. The additional analyses examine urine output before and after the index record, treatment during follow-up and the incremental performance of urine level plus change. Treatment during follow-up is used for descriptive and subgroup analyses only.

## Earlier demonstration

The top-level `config/`, `scripts/`, `sql/`, `tests/` and `docs/` directories preserve an earlier exploratory framework. Its lower-quartile endpoint (approximately 0.718 mL/kg/h) and model-selection procedure differ from the current study. Do not use that configuration or synthetic demonstration to generate the current study inputs.

## Access

[MIMIC-IV 3.1](https://physionet.org/content/mimiciv/3.1/) and [eICU-CRD 2.0](https://physionet.org/content/eicu-crd/2.0/) require independent authorization. The repository contains no patient records, fitted models or individual predictions. The additional scripts require restricted intermediate inputs and do not rebuild the original cohorts from scratch. This research code does not provide clinical recommendations.

