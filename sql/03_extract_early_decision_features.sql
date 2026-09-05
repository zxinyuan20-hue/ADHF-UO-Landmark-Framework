-- MIMIC-IV extraction for the v0.4 ADHF early diuretic-response decision model.
-- READ ONLY. One row per first ICU stay with a qualifying IV loop-diuretic
-- administration within six hours after ICU admission.
--
-- Prediction time: 6 h after the index administration.
-- Response window: 6-24 h after the index administration.
-- The query exports broad phenotype and observation flags. Final eligibility
-- is applied and audited in Python so every exclusion remains countable.

WITH diagnosis_dictionary AS (
    SELECT DISTINCT icd_code, icd_version, lower(long_title) AS long_title
    FROM mimiciv_hosp.d_icd_diagnoses
),
hf_diagnoses AS (
    SELECT
        dx.hadm_id,
        max((dict.long_title LIKE '%heart failure%')::int) AS any_hf,
        max((dict.long_title LIKE '%heart failure%' AND dict.long_title LIKE '%acute%')::int) AS any_acute_hf,
        max((dx.seq_num = 1 AND dict.long_title LIKE '%heart failure%' AND dict.long_title LIKE '%acute%')::int) AS principal_acute_hf,
        max((dict.long_title LIKE '%pulmonary edema%')::int) AS pulmonary_edema_dx,
        max((dict.long_title LIKE '%end stage renal disease%' OR dict.long_title LIKE '%dependence on renal dialysis%')::int) AS esrd_or_dialysis_dx,
        max((dict.long_title LIKE '%kidney transplant%')::int) AS kidney_transplant_dx,
        max((dict.long_title LIKE '%urinary%obstruction%' OR dict.long_title LIKE '%obstructive uropathy%')::int) AS urinary_obstruction_dx
    FROM mimiciv_hosp.diagnoses_icd dx
    INNER JOIN diagnosis_dictionary dict
        ON dx.icd_code = dict.icd_code AND dx.icd_version = dict.icd_version
    GROUP BY dx.hadm_id
    HAVING max((dict.long_title LIKE '%heart failure%')::int) = 1
),
first_icu AS (
    SELECT DISTINCT ON (i.hadm_id)
        i.subject_id, i.hadm_id, i.stay_id, i.first_careunit,
        i.intime AS icu_intime, i.outtime AS icu_outtime, i.los AS icu_los_days,
        h.any_hf, h.any_acute_hf, h.principal_acute_hf,
        h.pulmonary_edema_dx, h.esrd_or_dialysis_dx,
        h.kidney_transplant_dx, h.urinary_obstruction_dx
    FROM mimiciv_icu.icustays i
    INNER JOIN hf_diagnoses h ON h.hadm_id = i.hadm_id
    ORDER BY i.hadm_id, i.intime, i.stay_id
),
stay_detail AS (
    SELECT DISTINCT ON (stay_id) stay_id, admission_age
    FROM mimiciv_derived.icustay_detail
    ORDER BY stay_id, admission_age NULLS LAST
),
admission AS (
    SELECT DISTINCT ON (hadm_id)
        subject_id, hadm_id, admittime, dischtime, deathtime, race, insurance
    FROM mimiciv_hosp.admissions
    ORDER BY hadm_id, admittime
),
base AS (
    SELECT
        i.*, a.admittime, a.dischtime, a.deathtime, a.race, a.insurance,
        p.gender, p.dod,
        coalesce(d.admission_age, p.anchor_age::numeric) AS age
    FROM first_icu i
    INNER JOIN admission a ON a.hadm_id = i.hadm_id
    INNER JOIN mimiciv_hosp.patients p ON p.subject_id = i.subject_id
    LEFT JOIN stay_detail d ON d.stay_id = i.stay_id
    WHERE coalesce(d.admission_age, p.anchor_age::numeric) >= 18
),
loop_items AS MATERIALIZED (
    SELECT
        itemid, label,
        CASE
            WHEN lower(label) LIKE '%furosemide%' THEN 'furosemide'
            WHEN lower(label) LIKE '%bumetanide%' THEN 'bumetanide'
            WHEN lower(label) LIKE '%torsemide%' THEN 'torsemide'
        END AS generic_name
    FROM mimiciv_icu.d_items
    WHERE linksto = 'inputevents'
      AND lower(label) ~ '(furosemide|bumetanide|torsemide)'
),
loop_events_all AS MATERIALIZED (
    SELECT
        i.stay_id, i.orderid, i.starttime, i.endtime, i.itemid,
        d.label, d.generic_name, i.amount, i.amountuom, i.rate, i.rateuom,
        i.statusdescription,
        CASE
            WHEN lower(coalesce(i.amountuom, '')) IN ('mg','milligram','milligrams') AND d.generic_name = 'furosemide' THEN i.amount
            WHEN lower(coalesce(i.amountuom, '')) IN ('mg','milligram','milligrams') AND d.generic_name = 'bumetanide' THEN i.amount * 40.0
            WHEN lower(coalesce(i.amountuom, '')) IN ('mg','milligram','milligrams') AND d.generic_name = 'torsemide' THEN i.amount * 2.0
        END AS furosemide_equivalent_mg
    FROM mimiciv_icu.inputevents i
    INNER JOIN loop_items d ON d.itemid = i.itemid
    WHERE i.amount > 0
      AND coalesce(i.statusdescription, '') <> 'Rewritten'
),
index_event AS (
    SELECT DISTINCT ON (b.stay_id)
        b.stay_id, e.starttime AS index_time, e.endtime AS index_endtime,
        e.itemid AS index_itemid, e.label AS index_loop_label,
        e.generic_name AS index_loop_drug, e.amount AS initial_loop_amount,
        e.amountuom AS initial_loop_amount_unit,
        e.furosemide_equivalent_mg AS initial_furosemide_equivalent_mg
    FROM base b
    INNER JOIN loop_events_all e ON e.stay_id = b.stay_id
    WHERE e.starttime >= b.icu_intime
      AND e.starttime <= b.icu_intime + interval '6 hour'
      AND e.furosemide_equivalent_mg IS NOT NULL
    ORDER BY b.stay_id, e.starttime, e.orderid, e.itemid
),
indexed AS MATERIALIZED (
    SELECT
        b.*,
        e.index_time, e.index_endtime, e.index_itemid, e.index_loop_label,
        e.index_loop_drug, e.initial_loop_amount, e.initial_loop_amount_unit,
        e.initial_furosemide_equivalent_mg,
        e.index_time + interval '6 hour' AS prediction_time,
        e.index_time + interval '24 hour' AS response_end_time,
        e.index_time + interval '48 hour' AS rrt_end_time
    FROM base b
    INNER JOIN index_event e ON e.stay_id = b.stay_id
),
weight AS (
    SELECT x.stay_id, coalesce(w.weight_admit, w.weight) AS weight_kg
    FROM indexed x
    LEFT JOIN mimiciv_derived.first_day_weight w ON w.stay_id = x.stay_id
),
urine_source AS MATERIALIZED (
    SELECT stay_id, charttime, itemid, value
    FROM mimiciv_icu.outputevents
    WHERE itemid IN (226559,226560,226561,226584,226563,226564,226565,226567,226557,226558)
      AND value BETWEEN 0 AND 5000
),
urine_summary AS (
    SELECT
        x.stay_id,
        sum(o.value) FILTER (WHERE o.charttime >= x.index_time AND o.charttime < x.index_time + interval '2 hour') AS uo_0_2_ml,
        sum(o.value) FILTER (WHERE o.charttime >= x.index_time + interval '2 hour' AND o.charttime < x.index_time + interval '4 hour') AS uo_2_4_ml,
        sum(o.value) FILTER (WHERE o.charttime >= x.index_time + interval '4 hour' AND o.charttime < x.prediction_time) AS uo_4_6_ml,
        sum(o.value) FILTER (WHERE o.charttime >= x.prediction_time AND o.charttime < x.index_time + interval '12 hour') AS uo_6_12_ml,
        sum(o.value) FILTER (WHERE o.charttime >= x.index_time + interval '12 hour' AND o.charttime < x.index_time + interval '18 hour') AS uo_12_18_ml,
        sum(o.value) FILTER (WHERE o.charttime >= x.index_time + interval '18 hour' AND o.charttime < x.response_end_time) AS uo_18_24_ml,
        count(*) FILTER (WHERE o.charttime >= x.index_time AND o.charttime < x.prediction_time) AS uo_records_0_6,
        count(DISTINCT floor(extract(epoch FROM (o.charttime - x.index_time))/3600.0))
            FILTER (WHERE o.charttime >= x.index_time AND o.charttime < x.prediction_time) AS uo_charted_hour_bins_0_6,
        count(*) FILTER (WHERE o.charttime >= x.prediction_time AND o.charttime < x.response_end_time) AS uo_records_6_24,
        count(DISTINCT floor(extract(epoch FROM (o.charttime - x.index_time))/3600.0))
            FILTER (WHERE o.charttime >= x.prediction_time AND o.charttime < x.response_end_time) AS uo_charted_hour_bins_6_24,
        max(o.value) FILTER (WHERE o.charttime >= x.index_time AND o.charttime < x.response_end_time) AS maximum_single_urine_record_ml
    FROM indexed x
    LEFT JOIN urine_source o
        ON o.stay_id = x.stay_id
       AND o.charttime >= x.index_time
       AND o.charttime < x.response_end_time
    GROUP BY x.stay_id
),
loop_overlap AS (
    SELECT
        x.stay_id, e.starttime, e.endtime, e.furosemide_equivalent_mg,
        CASE
            WHEN e.endtime > e.starttime THEN e.furosemide_equivalent_mg
                * greatest(0.0, extract(epoch FROM (least(e.endtime, x.prediction_time) - greatest(e.starttime, x.index_time))))
                / nullif(extract(epoch FROM (e.endtime - e.starttime)), 0)
            WHEN e.starttime >= x.index_time AND e.starttime < x.prediction_time THEN e.furosemide_equivalent_mg
            ELSE 0
        END AS dose_0_6_mg,
        CASE
            WHEN e.endtime > e.starttime THEN e.furosemide_equivalent_mg
                * greatest(0.0, extract(epoch FROM (least(e.endtime, x.response_end_time) - greatest(e.starttime, x.prediction_time))))
                / nullif(extract(epoch FROM (e.endtime - e.starttime)), 0)
            WHEN e.starttime >= x.prediction_time AND e.starttime < x.response_end_time THEN e.furosemide_equivalent_mg
            ELSE 0
        END AS dose_6_24_mg
    FROM indexed x
    INNER JOIN loop_events_all e
        ON e.stay_id = x.stay_id
       AND e.starttime < x.response_end_time
       AND coalesce(e.endtime, e.starttime) >= x.index_time
),
loop_summary AS (
    SELECT
        stay_id,
        sum(dose_0_6_mg) AS loop_0_6_furosemide_equivalent_mg,
        sum(dose_6_24_mg) AS loop_6_24_furosemide_equivalent_mg,
        count(*) FILTER (WHERE dose_0_6_mg > 0) AS loop_events_0_6,
        count(*) FILTER (WHERE dose_6_24_mg > 0) AS loop_events_6_24,
        count(*) FILTER (WHERE furosemide_equivalent_mg IS NULL) AS unconverted_loop_events_0_24
    FROM loop_overlap
    GROUP BY stay_id
),
map_ordered AS (
    SELECT
        x.stay_id, v.charttime, v.mbp,
        least(
            lead(v.charttime, 1, x.prediction_time) OVER (PARTITION BY x.stay_id ORDER BY v.charttime),
            v.charttime + interval '2 hour',
            x.prediction_time
        ) AS carry_end
    FROM indexed x
    INNER JOIN mimiciv_derived.vitalsign v
        ON v.stay_id = x.stay_id
       AND v.charttime >= x.index_time
       AND v.charttime < x.prediction_time
    WHERE v.mbp BETWEEN 20 AND 200
),
map_summary AS (
    SELECT
        stay_id,
        min(mbp) AS map_min_0_6,
        avg(mbp) AS map_mean_0_6,
        count(*) AS map_records_0_6,
        sum(extract(epoch FROM (carry_end-charttime))/60.0) AS map_observed_minutes_0_6,
        sum(CASE WHEN mbp < 65 THEN extract(epoch FROM (carry_end-charttime))/60.0 ELSE 0 END) AS map_minutes_below_65_0_6,
        sum(greatest(65.0-mbp,0.0) * extract(epoch FROM (carry_end-charttime))/3600.0) AS map_deficit_below_65_0_6
    FROM map_ordered
    WHERE carry_end > charttime
    GROUP BY stay_id
),
vaso_intervals AS (
    SELECT
        x.stay_id, v.starttime, v.endtime,
        num_nonnulls(v.dopamine,v.epinephrine,v.norepinephrine,v.phenylephrine,v.vasopressin,v.dobutamine,v.milrinone) AS agent_count,
        (v.starttime <= x.index_time AND v.endtime > x.index_time)::int AS active_at_index,
        (v.starttime > x.index_time AND v.starttime < x.prediction_time)::int AS new_start_0_6
    FROM indexed x
    INNER JOIN mimiciv_derived.vasoactive_agent v
        ON v.stay_id = x.stay_id
       AND v.starttime < x.prediction_time
       AND v.endtime > x.index_time
),
vaso_summary AS (
    SELECT
        stay_id,
        max(active_at_index) AS vasoactive_at_index,
        max(new_start_0_6) AS vasoactive_new_start_0_6,
        max(agent_count) FILTER (WHERE active_at_index=1) AS vasoactive_agent_count_at_index,
        max(agent_count) AS vasoactive_max_agent_count_0_6
    FROM vaso_intervals
    GROUP BY stay_id
),
rrt_summary AS (
    SELECT
        x.stay_id,
        max((r.charttime < x.index_time)::int) AS rrt_before_index,
        max((r.charttime >= x.index_time AND r.charttime < x.prediction_time)::int) AS rrt_0_6,
        max((r.charttime >= x.prediction_time AND r.charttime < x.response_end_time)::int) AS new_rrt_6_24,
        max((r.charttime >= x.prediction_time AND r.charttime < x.rrt_end_time)::int) AS new_rrt_6_48
    FROM indexed x
    LEFT JOIN mimiciv_derived.rrt r
        ON r.stay_id=x.stay_id AND r.dialysis_active=1 AND r.charttime < x.rrt_end_time
    GROUP BY x.stay_id
),
gu_irrigant AS (
    SELECT
        x.stay_id,
        max((o.charttime >= x.index_time AND o.charttime < x.prediction_time)::int) AS gu_irrigant_0_6,
        max((o.charttime >= x.prediction_time AND o.charttime < x.response_end_time)::int) AS gu_irrigant_6_24
    FROM indexed x
    LEFT JOIN mimiciv_icu.outputevents o
        ON o.stay_id=x.stay_id AND o.itemid IN (227488,227489)
       AND o.charttime >= x.index_time AND o.charttime < x.response_end_time
    GROUP BY x.stay_id
),
pre_vitals AS (
    SELECT
        x.stay_id, avg(v.heart_rate) AS heart_rate_mean_pre6h,
        avg(v.sbp) AS sbp_mean_pre6h, min(v.sbp) AS sbp_min_pre6h,
        avg(v.mbp) AS mbp_mean_pre6h, min(v.mbp) AS mbp_min_pre6h,
        min(v.spo2) AS spo2_min_pre6h
    FROM indexed x
    INNER JOIN mimiciv_derived.vitalsign v
        ON v.stay_id=x.stay_id
       AND v.charttime >= x.index_time-interval '6 hour' AND v.charttime <= x.index_time
    GROUP BY x.stay_id
),
pre_urine AS (
    SELECT x.stay_id, sum(o.value) AS urine_pre6h_ml
    FROM indexed x
    INNER JOIN urine_source o ON o.stay_id=x.stay_id
       AND o.charttime >= x.index_time-interval '6 hour' AND o.charttime < x.index_time
    GROUP BY x.stay_id
),
chem_ranked AS (
    SELECT x.stay_id, q.creatinine AS creatinine_pre, q.bun AS bun_pre,
        q.sodium AS sodium_pre, q.potassium AS potassium_pre,
        q.bicarbonate AS bicarbonate_pre, q.albumin AS albumin_pre,
        row_number() OVER (PARTITION BY x.stay_id ORDER BY q.charttime DESC) AS rn
    FROM indexed x INNER JOIN mimiciv_derived.chemistry q
      ON q.hadm_id=x.hadm_id AND q.charttime BETWEEN x.index_time-interval '24 hour' AND x.index_time
    WHERE num_nonnulls(q.creatinine,q.bun,q.sodium,q.potassium,q.bicarbonate,q.albumin)>0
),
cbc_ranked AS (
    SELECT x.stay_id, q.hemoglobin AS hemoglobin_pre, q.wbc AS wbc_pre,
        q.platelet AS platelet_pre,
        row_number() OVER (PARTITION BY x.stay_id ORDER BY q.charttime DESC) AS rn
    FROM indexed x INNER JOIN mimiciv_derived.complete_blood_count q
      ON q.hadm_id=x.hadm_id AND q.charttime BETWEEN x.index_time-interval '24 hour' AND x.index_time
),
bg_ranked AS (
    SELECT x.stay_id, q.lactate AS lactate_pre,
        row_number() OVER (PARTITION BY x.stay_id ORDER BY q.charttime DESC) AS rn
    FROM indexed x INNER JOIN mimiciv_derived.bg q
      ON q.hadm_id=x.hadm_id AND q.charttime BETWEEN x.index_time-interval '24 hour' AND x.index_time
    WHERE q.lactate IS NOT NULL
),
sofa_ranked AS (
    SELECT x.stay_id, s.sofa_24hours AS sofa_near_index,
        row_number() OVER (PARTITION BY x.stay_id ORDER BY
          CASE WHEN s.endtime <= x.index_time THEN 0 ELSE 1 END,
          abs(extract(epoch FROM (s.endtime-x.index_time)))) AS rn
    FROM indexed x INNER JOIN mimiciv_derived.sofa s
      ON s.stay_id=x.stay_id AND s.starttime <= x.index_time
),
vent AS (
    SELECT x.stay_id,
        max((v.starttime <= x.index_time AND v.endtime > x.index_time)::int) AS ventilated_at_index
    FROM indexed x LEFT JOIN mimiciv_derived.ventilation_durations_iv v
      ON v.stay_id=x.stay_id AND v.starttime <= x.index_time AND v.endtime > x.index_time
    GROUP BY x.stay_id
),
charlson AS (
    SELECT DISTINCT ON (hadm_id) * FROM mimiciv_derived.charlson ORDER BY hadm_id
)
SELECT
    x.subject_id, x.hadm_id, x.stay_id, x.first_careunit,
    x.icu_intime, x.icu_outtime, x.icu_los_days,
    x.admittime, x.dischtime, x.deathtime, x.dod,
    x.gender, x.age, x.race, x.insurance,
    x.any_hf, x.any_acute_hf, x.principal_acute_hf, x.pulmonary_edema_dx,
    x.esrd_or_dialysis_dx, x.kidney_transplant_dx, x.urinary_obstruction_dx,
    x.index_time, x.prediction_time, x.response_end_time,
    x.index_itemid, x.index_loop_label, x.index_loop_drug,
    x.initial_loop_amount, x.initial_loop_amount_unit, x.initial_furosemide_equivalent_mg,
    w.weight_kg,
    u.uo_0_2_ml, u.uo_2_4_ml, u.uo_4_6_ml,
    u.uo_6_12_ml, u.uo_12_18_ml, u.uo_18_24_ml,
    u.uo_records_0_6, u.uo_charted_hour_bins_0_6,
    u.uo_records_6_24, u.uo_charted_hour_bins_6_24,
    u.maximum_single_urine_record_ml,
    CASE WHEN w.weight_kg BETWEEN 20 AND 350 THEN (coalesce(u.uo_0_2_ml,0)+coalesce(u.uo_2_4_ml,0)+coalesce(u.uo_4_6_ml,0))/w.weight_kg END AS uo_0_6_ml_kg,
    CASE WHEN w.weight_kg BETWEEN 20 AND 350 THEN (coalesce(u.uo_6_12_ml,0)+coalesce(u.uo_12_18_ml,0)+coalesce(u.uo_18_24_ml,0))/w.weight_kg/18.0 END AS uo_6_24_ml_kg_h,
    l.loop_0_6_furosemide_equivalent_mg, l.loop_6_24_furosemide_equivalent_mg,
    l.loop_events_0_6, l.loop_events_6_24, l.unconverted_loop_events_0_24,
    CASE WHEN w.weight_kg BETWEEN 20 AND 350 AND l.loop_6_24_furosemide_equivalent_mg > 0
      THEN ((coalesce(u.uo_6_12_ml,0)+coalesce(u.uo_12_18_ml,0)+coalesce(u.uo_18_24_ml,0))/w.weight_kg)
           /(l.loop_6_24_furosemide_equivalent_mg/40.0) END AS uo_6_24_ml_kg_per_40mg,
    m.map_min_0_6, m.map_mean_0_6, m.map_records_0_6,
    m.map_observed_minutes_0_6, m.map_minutes_below_65_0_6, m.map_deficit_below_65_0_6,
    coalesce(vs.vasoactive_at_index,0) AS vasoactive_at_index,
    coalesce(vs.vasoactive_new_start_0_6,0) AS vasoactive_new_start_0_6,
    coalesce(vs.vasoactive_agent_count_at_index,0) AS vasoactive_agent_count_at_index,
    coalesce(vs.vasoactive_max_agent_count_0_6,0) AS vasoactive_max_agent_count_0_6,
    (coalesce(vs.vasoactive_max_agent_count_0_6,0) > coalesce(vs.vasoactive_agent_count_at_index,0))::int AS vasoactive_escalation_0_6,
    coalesce(r.rrt_before_index,0) AS rrt_before_index,
    coalesce(r.rrt_0_6,0) AS rrt_0_6,
    coalesce(r.new_rrt_6_24,0) AS new_rrt_6_24,
    coalesce(r.new_rrt_6_48,0) AS new_rrt_6_48,
    coalesce(g.gu_irrigant_0_6,0) AS gu_irrigant_0_6,
    coalesce(g.gu_irrigant_6_24,0) AS gu_irrigant_6_24,
    CASE WHEN x.icu_outtime >= x.prediction_time
      AND (x.deathtime IS NULL OR x.deathtime > x.prediction_time)
      AND (x.dod IS NULL OR x.dod >= x.prediction_time::date) THEN 1 ELSE 0 END AS observable_at_6h,
    CASE WHEN x.icu_outtime >= x.response_end_time
      AND (x.deathtime IS NULL OR x.deathtime > x.response_end_time)
      AND (x.dod IS NULL OR x.dod >= x.response_end_time::date) THEN 1 ELSE 0 END AS observable_response_6_24,
    pv.heart_rate_mean_pre6h, pv.sbp_mean_pre6h, pv.sbp_min_pre6h,
    pv.mbp_mean_pre6h, pv.mbp_min_pre6h, pv.spo2_min_pre6h,
    pu.urine_pre6h_ml,
    ch.creatinine_pre, ch.bun_pre, ch.sodium_pre, ch.potassium_pre,
    ch.bicarbonate_pre, ch.albumin_pre,
    cb.hemoglobin_pre, cb.wbc_pre, cb.platelet_pre, bg.lactate_pre,
    sf.sofa_near_index, coalesce(ve.ventilated_at_index,0) AS ventilated_at_index,
    c.charlson_comorbidity_index, c.myocardial_infarct,
    c.peripheral_vascular_disease, c.cerebrovascular_disease,
    c.chronic_pulmonary_disease, c.diabetes_without_cc, c.diabetes_with_cc,
    c.renal_disease, c.mild_liver_disease, c.severe_liver_disease,
    c.malignant_cancer, c.metastatic_solid_tumor
FROM indexed x
LEFT JOIN weight w ON w.stay_id=x.stay_id
LEFT JOIN urine_summary u ON u.stay_id=x.stay_id
LEFT JOIN loop_summary l ON l.stay_id=x.stay_id
LEFT JOIN map_summary m ON m.stay_id=x.stay_id
LEFT JOIN vaso_summary vs ON vs.stay_id=x.stay_id
LEFT JOIN rrt_summary r ON r.stay_id=x.stay_id
LEFT JOIN gu_irrigant g ON g.stay_id=x.stay_id
LEFT JOIN pre_vitals pv ON pv.stay_id=x.stay_id
LEFT JOIN pre_urine pu ON pu.stay_id=x.stay_id
LEFT JOIN chem_ranked ch ON ch.stay_id=x.stay_id AND ch.rn=1
LEFT JOIN cbc_ranked cb ON cb.stay_id=x.stay_id AND cb.rn=1
LEFT JOIN bg_ranked bg ON bg.stay_id=x.stay_id AND bg.rn=1
LEFT JOIN sofa_ranked sf ON sf.stay_id=x.stay_id AND sf.rn=1
LEFT JOIN vent ve ON ve.stay_id=x.stay_id
LEFT JOIN charlson c ON c.hadm_id=x.hadm_id
ORDER BY x.stay_id;
