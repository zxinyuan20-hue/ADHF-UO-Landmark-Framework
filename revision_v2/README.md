# Additional extraction and analysis scripts

The analysis starts from the original eligible stays, locked patient splits, study-specific urine mappings and predictions. It does not include the full upstream cohort pipeline. The earlier demonstration in the repository root cannot supply these files.

## Environment

Use Python 3.11 in an isolated environment. Run the commands below from this directory. Keep all input files, generated results and logs in a restricted environment outside the repository. Use a new output directory for each run. Do not disable assertions.

- ADHF_INPUT points to a protected directory with the files below.
- ADHF_OUTPUT points to a separate protected working directory. The scripts write row-level files under private/ and local summary and integrity checks under audit/. Even summary files can contain small cells. Review before sharing.
- ADHF_MIMICIV_SERVICE and ADHF_EICU_SERVICE name local read-only PostgreSQL services configured via libpq. Do not put credentials in the code. The source schemas are mimiciv_icu, mimiciv_hosp and eicu. Authorized access to both databases is required for the extraction steps.

## Input contract

All files are CSV. Use consistent stay_id keys, patient_group identifiers for clustered sampling and the original row order. The predictors and outcome use mL/kg/h. All windows include the left endpoint and exclude the right endpoint.

| Relative file | Required fields or layout |
|---|---|
| model_r8/mimic_oof_predictions.csv and model_r8/eicu_primary_predictions.csv | stay_id, patient_group, primary_outcome (0/1), B0, B2, E1 probabilities. Development also needs outer_fold (1–5). |
| analysis_r3/mimic_inner_folds_outer_{k}.csv | stay_id and inner_fold for each outer training set, k = 1 through 5 |
| analysis_r3/{cohort}_X_landmark.csv | stay_id, early_uo_ml_kg_h and uo_last_minus_first_ml_kg_h |
| analysis_r3/{cohort}_outcome_registry.csv | stay_id and weight_kg |
| analysis_r3/{cohort}_urine_provenance.csv | stay_id followed by volume_bin_0 through volume_bin_5 in mL, ordered as 0–2, 2–4, 4–6, 6–12, 12–18 and 18–24 hours |
| mimic_loop_events.csv | stay_id and unique index timestamp t0 per stay |
| mimic_urine_events.csv | stay_id, charttime, storetime, t0, itemid, value |
| eicu_patient_timing.csv | stay_id and t0 in minutes relative to ICU admission |
| eicu_uo_row_classification.csv | stay_id, intakeoutputoffset, intakeoutputentryoffset, t0, cellvaluenumeric, cellpath, mapped_urine (0/1) |
| eicu_index_order_audit.csv | stay_id, t0, drugname, dosage, frequency, prn |
| eicu_loop_infusions.csv | stay_id, infusionoffset, drugname, drugrate |

Replace {cohort} with mimic or eicu. Supply events covering the preceding six hours through hour 24. Do not treat missing volumes as zeros. For the paired two-hour baseline, each preceding hour must have a valid observation. The early prediction bins exclude entries after the landmark. Descriptive profiles also consider later chart entries.

## Order of execution

```sh
python -m pip install -r requirements.txt
python scripts/01_trajectory.py
python scripts/02_exposure.py
python scripts/05_sources.py
python scripts/05b_keys.py
python scripts/06_refit.py
python scripts/07_urine.py
python scripts/08_exposure.py
python scripts/09_strata.py
python scripts/10_transitions.py
python scripts/11_verify.py
```

The numbering retains the study sequence. Steps 03 and 04 were exploratory and are not required. To reuse authorized local exports, replace steps 02, 05 and 05b with their matching private CSV files (input, time, extra, emar, availability, orders and emar_keys). Column definitions are given by the SQL aliases in those scripts.

## Interpretation and checks

- 01 fits U1 using the mean urine rate and the difference between the last and first two-hour rates. The helper reuses the B0 penalty grid and the extended logistic design with no clinical variables. The development folds are patient-grouped. Fold 0 denotes the final development fit for external evaluation. Step 06 independently reconstructs features and checks tuning and predictions.
- 02, 05 and 05b query administration segments, eMAR records, timing and medication orders. Step 08 removes identical eMAR duplicates and stops on conflicting event keys. It computes drug-specific doses and allocates infusion amounts by overlap. In dose.csv, all_clean includes zeros for unexposed stays with interpretable timing, while exposed includes positive doses only. An eICU order does not establish administration. The span of recorded rates is not a continuous infusion duration.
- 07 checks the source volumes. Steps 09–10 summarize paired profiles, transitions and treatment-defined subgroups. B0 uses urine level alone, B2 includes clinical predictors and urine level, and E1 adds urine change and minimum mean arterial pressure to B2. Subgroup performance requires at least ten events and ten non-events. Patient bootstrap intervals use fixed predictions and 2,000 draws with seed 20261121. Step 11 checks outcomes and resampling and calculates infusion rate increases.
- These checks target the study inputs. Data from a different loading or cohort may fail assertions. Inspect unit conventions, duplicate events, inclusion rules and fold assignments before interpreting discrepancies. Post-landmark treatment groups do not estimate causal effects.

