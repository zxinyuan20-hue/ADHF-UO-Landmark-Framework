# Reproducibility scope and limitations

## Included implementation

The helper functions implement volume-to-rate conversion, a development quantile cutoff, subject-separated folds and basic binary metrics. The demo illustrates within-fold median imputation on artificial data with a fixed logistic model. The accompanying SQL files are source examples from the project, not executed database exports.

## Not implemented in this release

The complete cohort-construction chain; source-specific treatment/observation harmonization; original fold assignments; candidate-specific hyperparameter grids; XGBoost, LightGBM and random forest training; family selection; paired patient/hospital bootstrap; calibration intervals; decision curves; missingness benchmarks; inclusion weighting; SHAP; composite-outcome score transport; publication table and figure generation.

Consequently, the demo cannot reproduce any manuscript estimate. Do not describe this repository as a fully reproducible analysis pipeline. Those components would require an expanded release and verification against authorized source data.

## Study interpretation safeguards

Family selection reused outer-fold summaries; the study's internal estimates are not fully selection-adjusted. Fixed-prediction bootstrap intervals do not repeat the whole development process. External inclusion weighting addresses measured determinants of inclusion only. SHAP is descriptive, not causal. Composite-outcome evaluation uses held-out predictions, not full-fit apparent performance. None of these safeguards is established merely by passing this scaffold's tests.

## AI assistance

ChatGPT/Codex assisted with code development/review, plotting code and manuscript text. Executable code generated numeric outputs; language-model prose was not empirical data. Human verification and author responsibility remain necessary. A disclosure restricted to language polishing would not describe the project's recorded workflow accurately.
