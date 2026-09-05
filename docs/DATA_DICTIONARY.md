# Input contract

These are conceptual fields to map after authorized extraction, not an assertion that the two databases have identical schemas.

| Field | Meaning | Restrictions |
|---|---|---|
| subject_id | Stable deidentified person grouping key | Local only; never upload records |
| stay_id | Eligible ICU episode key | Local only |
| hospital_id | External hospital cluster key | Used for cluster-aware analyses |
| index_time | Initial qualifying IV loop-diuretic record | Database medication semantics differ |
| weight_kg | Body weight | Positive; prespecified timing |
| future_uo_ml | Recorded urine volume in hours 6–24 | Check observation policy first |
| cumulative_loop_dose_0_6h | Furosemide-equivalent cumulative dose | Includes index dose |
| predictors | Prespecified baseline and early-response features | Available by six-hour landmark only |
| outcome | Future rate at or below development lower quartile | Lock cutoff before external application |

The simplified framework does not harmonize hospital-specific documentation automatically. Absent chart entries are not proof of zero physiologic urine output. Final cohort definitions and dictionary details remain in the publication tables and private full pipeline.
