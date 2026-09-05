-- eICU-CRD feasibility/external-validation extraction for the v0.4 ADHF
-- early diuretic-response decision model. READ ONLY.
--
-- eICU medication timestamps are order/start offsets rather than MAR-confirmed
-- administrations. Therefore, dose fields are exported for sensitivity use;
-- the dose-free future urine-output endpoint is the transportable candidate.

WITH hf_flags AS (
    SELECT
        patientunitstayid,
        max(admission_hf) AS admission_hf,
        max(any_hf) AS any_hf,
        max(acute_or_decompensated_hf) AS acute_or_decompensated_hf
    FROM (
        SELECT patientunitstayid, 1 AS admission_hf, 1 AS any_hf,
            (lower(admitdxname) ~ '(acute|decompensat)')::int AS acute_or_decompensated_hf
        FROM eicu.admissiondx
        WHERE lower(admitdxname) LIKE '%heart failure%'
        UNION ALL
        SELECT patientunitstayid, 0, 1,
            (lower(diagnosisstring) ~ '(acute|decompensat)')::int
        FROM eicu.diagnosis
        WHERE lower(diagnosisstring) LIKE '%heart failure%'
    ) d
    GROUP BY patientunitstayid
),
first_unit AS (
    SELECT p.*,
        row_number() OVER (
            PARTITION BY p.patienthealthsystemstayid
            ORDER BY p.unitvisitnumber, p.patientunitstayid
        ) AS unit_rank
    FROM eicu.patient p
    INNER JOIN hf_flags h USING (patientunitstayid)
),
loop_orders AS MATERIALIZED (
    SELECT
        m.patientunitstayid, m.medicationid,
        coalesce(m.drugstartoffset,m.drugorderoffset) AS start_offset,
        m.drugstopoffset, m.drugname, m.routeadmin, m.dosage,
        CASE
            WHEN lower(m.drugname) ~ '(bumetanide|bumex)' THEN 'bumetanide'
            WHEN lower(m.drugname) ~ '(torsemide|demadex)' THEN 'torsemide'
            ELSE 'furosemide'
        END AS generic_name,
        substring(m.dosage FROM '([0-9]+(?:[.][0-9]+)?)')::numeric AS numeric_dose_mg
    FROM eicu.medication m
    WHERE lower(m.drugname) ~ '(furosemide|bumetanide|torsemide|lasix|bumex|demadex)'
      AND lower(coalesce(m.routeadmin,'')) ~ '(iv|intraven)'
      AND coalesce(m.drugstartoffset,m.drugorderoffset) IS NOT NULL
      AND coalesce(m.drugordercancelled,'No') NOT ILIKE 'Yes'
),
index_order AS (
    SELECT DISTINCT ON (f.patientunitstayid)
        f.patientunitstayid, o.start_offset AS index_offset,
        o.medicationid AS index_medicationid, o.drugname AS index_loop_label,
        o.generic_name AS index_loop_drug, o.dosage AS index_dosage,
        o.routeadmin AS index_route,
        CASE
          WHEN o.generic_name='bumetanide' THEN o.numeric_dose_mg*40.0
          WHEN o.generic_name='torsemide' THEN o.numeric_dose_mg*2.0
          ELSE o.numeric_dose_mg
        END AS initial_furosemide_equivalent_mg
    FROM first_unit f
    INNER JOIN loop_orders o USING (patientunitstayid)
    WHERE f.unit_rank=1 AND o.start_offset BETWEEN 0 AND 360
    ORDER BY f.patientunitstayid, o.start_offset, o.medicationid
),
indexed AS MATERIALIZED (
    SELECT f.*, h.admission_hf, h.any_hf, h.acute_or_decompensated_hf,
        i.index_offset, i.index_medicationid, i.index_loop_label,
        i.index_loop_drug, i.index_dosage, i.index_route,
        i.initial_furosemide_equivalent_mg,
        i.index_offset+360 AS prediction_offset,
        i.index_offset+1440 AS response_end_offset,
        i.index_offset+2880 AS rrt_end_offset
    FROM first_unit f
    INNER JOIN hf_flags h USING (patientunitstayid)
    INNER JOIN index_order i USING (patientunitstayid)
    WHERE f.unit_rank=1
),
uo_subset AS MATERIALIZED (
    SELECT x.patientunitstayid, x.index_offset, x.prediction_offset,
        x.response_end_offset, u.chartoffset, u.urineoutput
    FROM indexed x
    INNER JOIN eicu.pivoted_uo u ON u.patientunitstayid=x.patientunitstayid
      AND u.chartoffset>=x.index_offset-360 AND u.chartoffset<x.response_end_offset
      AND u.urineoutput BETWEEN 0 AND 5000
),
vital_subset AS MATERIALIZED (
    SELECT x.patientunitstayid, x.index_offset, x.prediction_offset,
        v.chartoffset, v.heartrate, v.spo2,
        v.nibp_systolic, v.nibp_mean, v.ibp_systolic, v.ibp_mean
    FROM indexed x
    INNER JOIN eicu.pivoted_vital v ON v.patientunitstayid=x.patientunitstayid
      AND v.chartoffset>=x.index_offset-360 AND v.chartoffset<x.prediction_offset
    WHERE false  -- staged off in the core feasibility export; see mapping QA
),
uo AS (
    SELECT
        patientunitstayid,
        sum(urineoutput) FILTER (WHERE chartoffset>=index_offset AND chartoffset<index_offset+120) AS uo_0_2_ml,
        sum(urineoutput) FILTER (WHERE chartoffset>=index_offset+120 AND chartoffset<index_offset+240) AS uo_2_4_ml,
        sum(urineoutput) FILTER (WHERE chartoffset>=index_offset+240 AND chartoffset<prediction_offset) AS uo_4_6_ml,
        sum(urineoutput) FILTER (WHERE chartoffset>=prediction_offset AND chartoffset<index_offset+720) AS uo_6_12_ml,
        sum(urineoutput) FILTER (WHERE chartoffset>=index_offset+720 AND chartoffset<index_offset+1080) AS uo_12_18_ml,
        sum(urineoutput) FILTER (WHERE chartoffset>=index_offset+1080 AND chartoffset<response_end_offset) AS uo_18_24_ml,
        count(*) FILTER (WHERE chartoffset>=index_offset AND chartoffset<prediction_offset) AS uo_records_0_6,
        count(DISTINCT floor((chartoffset-index_offset)/60.0)) FILTER (WHERE chartoffset>=index_offset AND chartoffset<prediction_offset) AS uo_charted_hour_bins_0_6,
        count(*) FILTER (WHERE chartoffset>=prediction_offset AND chartoffset<response_end_offset) AS uo_records_6_24,
        count(DISTINCT floor((chartoffset-index_offset)/60.0)) FILTER (WHERE chartoffset>=prediction_offset AND chartoffset<response_end_offset) AS uo_charted_hour_bins_6_24
    FROM uo_subset
    GROUP BY patientunitstayid
),
dose AS (
    SELECT
        x.patientunitstayid,
        sum(CASE WHEN o.generic_name='bumetanide' THEN o.numeric_dose_mg*40.0
                 WHEN o.generic_name='torsemide' THEN o.numeric_dose_mg*2.0
                 ELSE o.numeric_dose_mg END)
            FILTER (WHERE o.start_offset>=x.index_offset AND o.start_offset<x.prediction_offset) AS loop_0_6_furosemide_equivalent_mg,
        sum(CASE WHEN o.generic_name='bumetanide' THEN o.numeric_dose_mg*40.0
                 WHEN o.generic_name='torsemide' THEN o.numeric_dose_mg*2.0
                 ELSE o.numeric_dose_mg END)
            FILTER (WHERE o.start_offset>=x.prediction_offset AND o.start_offset<x.response_end_offset) AS loop_6_24_furosemide_equivalent_mg,
        count(*) FILTER (WHERE o.start_offset>=x.index_offset AND o.start_offset<x.response_end_offset) AS loop_orders_0_24,
        count(*) FILTER (WHERE o.numeric_dose_mg IS NULL AND o.start_offset>=x.index_offset AND o.start_offset<x.response_end_offset) AS unconverted_loop_orders_0_24
    FROM indexed x
    LEFT JOIN loop_orders o ON o.patientunitstayid=x.patientunitstayid
      AND o.start_offset>=x.index_offset AND o.start_offset<x.response_end_offset
    GROUP BY x.patientunitstayid
),
map_ordered AS (
    SELECT x.patientunitstayid, v.chartoffset,
        coalesce(v.ibp_mean,v.nibp_mean) AS map,
        least(lead(v.chartoffset,1,x.prediction_offset) OVER (PARTITION BY x.patientunitstayid ORDER BY v.chartoffset),v.chartoffset+30,x.prediction_offset) AS carry_end
    FROM vital_subset v
    INNER JOIN indexed x ON x.patientunitstayid=v.patientunitstayid
    WHERE v.chartoffset>=x.index_offset
      AND coalesce(v.ibp_mean,v.nibp_mean) BETWEEN 20 AND 200
),
map_summary AS (
    SELECT patientunitstayid, min(map) AS map_min_0_6, avg(map) AS map_mean_0_6,
        count(*) AS map_records_0_6,
        sum(carry_end-chartoffset) AS map_observed_minutes_0_6,
        sum(CASE WHEN map<65 THEN carry_end-chartoffset ELSE 0 END) AS map_minutes_below_65_0_6,
        sum(greatest(65-map,0)*(carry_end-chartoffset)/60.0) AS map_deficit_below_65_0_6
    FROM map_ordered WHERE carry_end>chartoffset GROUP BY patientunitstayid
),
vaso AS (
    SELECT x.patientunitstayid,
        max((v.chartoffset<=x.index_offset)::int) FILTER (WHERE v.chartoffset BETWEEN x.index_offset-60 AND x.index_offset) AS vasoactive_at_index,
        max((v.chartoffset>x.index_offset AND v.chartoffset<x.prediction_offset)::int) AS vasoactive_during_0_6,
        max(num_nonnulls(v.dopamine,v.dobutamine,v.norepinephrine,v.phenylephrine,v.epinephrine,v.vasopressin,v.milrinone)) AS vasoactive_max_agent_count_0_6
    FROM indexed x LEFT JOIN eicu.pivoted_infusion v
      ON v.patientunitstayid=x.patientunitstayid
      AND v.chartoffset BETWEEN x.index_offset-60 AND x.prediction_offset-1
    GROUP BY x.patientunitstayid
),
pre_lab_ranked AS (
    SELECT x.patientunitstayid, l.chartoffset,
        l.creatinine,l.bun,l.sodium,l.potassium,l.hemoglobin,l.wbc,
        l.platelets,l.albumin,l.lactate,
        row_number() OVER (PARTITION BY x.patientunitstayid ORDER BY l.chartoffset DESC) AS rn
    FROM indexed x INNER JOIN eicu.pivoted_lab l
      ON l.patientunitstayid=x.patientunitstayid
      AND l.chartoffset BETWEEN x.index_offset-1440 AND x.index_offset
      AND false  -- staged off in the core feasibility export; see mapping QA
    WHERE num_nonnulls(l.creatinine,l.bun,l.sodium,l.potassium,l.hemoglobin,l.wbc,l.platelets,l.albumin,l.lactate)>0
),
pre_vitals AS (
    SELECT x.patientunitstayid,
        avg(v.heartrate) AS heart_rate_mean_pre6h,
        avg(coalesce(v.ibp_systolic,v.nibp_systolic)) AS sbp_mean_pre6h,
        min(coalesce(v.ibp_systolic,v.nibp_systolic)) AS sbp_min_pre6h,
        avg(coalesce(v.ibp_mean,v.nibp_mean)) AS mbp_mean_pre6h,
        min(coalesce(v.ibp_mean,v.nibp_mean)) AS mbp_min_pre6h,
        min(v.spo2) AS spo2_min_pre6h
    FROM indexed x INNER JOIN vital_subset v
      ON v.patientunitstayid=x.patientunitstayid
      AND v.chartoffset BETWEEN x.index_offset-360 AND x.index_offset
    GROUP BY x.patientunitstayid
),
pre_uo AS (
    SELECT x.patientunitstayid, sum(u.urineoutput) AS urine_pre6h_ml
    FROM indexed x INNER JOIN uo_subset u
      ON u.patientunitstayid=x.patientunitstayid
      AND u.chartoffset>=x.index_offset-360 AND u.chartoffset<x.index_offset
    GROUP BY x.patientunitstayid
)
SELECT
    x.patientunitstayid AS stay_id, x.patienthealthsystemstayid AS admission_id,
    x.hospitalid, x.wardid, x.unittype, x.gender, x.age, x.ethnicity,
    x.admissionweight AS weight_kg, x.unitdischargeoffset, x.unitdischargestatus,
    x.admission_hf, x.any_hf, x.acute_or_decompensated_hf,
    x.index_offset, x.prediction_offset, x.response_end_offset,
    x.index_medicationid, x.index_loop_label, x.index_loop_drug,
    x.index_dosage, x.index_route, x.initial_furosemide_equivalent_mg,
    u.uo_0_2_ml,u.uo_2_4_ml,u.uo_4_6_ml,u.uo_6_12_ml,u.uo_12_18_ml,u.uo_18_24_ml,
    u.uo_records_0_6,u.uo_charted_hour_bins_0_6,u.uo_records_6_24,u.uo_charted_hour_bins_6_24,
    CASE WHEN x.admissionweight BETWEEN 20 AND 350 THEN (coalesce(u.uo_0_2_ml,0)+coalesce(u.uo_2_4_ml,0)+coalesce(u.uo_4_6_ml,0))/x.admissionweight END AS uo_0_6_ml_kg,
    CASE WHEN x.admissionweight BETWEEN 20 AND 350 THEN (coalesce(u.uo_6_12_ml,0)+coalesce(u.uo_12_18_ml,0)+coalesce(u.uo_18_24_ml,0))/x.admissionweight/18.0 END AS uo_6_24_ml_kg_h,
    d.loop_0_6_furosemide_equivalent_mg,d.loop_6_24_furosemide_equivalent_mg,
    d.loop_orders_0_24,d.unconverted_loop_orders_0_24,
    CASE WHEN x.admissionweight BETWEEN 20 AND 350 AND d.loop_6_24_furosemide_equivalent_mg>0
      THEN ((coalesce(u.uo_6_12_ml,0)+coalesce(u.uo_12_18_ml,0)+coalesce(u.uo_18_24_ml,0))/x.admissionweight)/(d.loop_6_24_furosemide_equivalent_mg/40.0) END AS uo_6_24_ml_kg_per_40mg,
    m.map_min_0_6,m.map_mean_0_6,m.map_records_0_6,m.map_observed_minutes_0_6,
    m.map_minutes_below_65_0_6,m.map_deficit_below_65_0_6,
    coalesce(v.vasoactive_at_index,0) AS vasoactive_at_index,
    coalesce(v.vasoactive_during_0_6,0) AS vasoactive_during_0_6,
    coalesce(v.vasoactive_max_agent_count_0_6,0) AS vasoactive_max_agent_count_0_6,
    (coalesce(v.vasoactive_at_index,0)=0 AND coalesce(v.vasoactive_during_0_6,0)=1)::int AS vasoactive_escalation_0_6,
    (x.unitdischargeoffset>=x.prediction_offset AND coalesce(x.unitdischargestatus,'Alive')<>'Expired')::int AS observable_at_6h,
    (x.unitdischargeoffset>=x.response_end_offset AND coalesce(x.unitdischargestatus,'Alive')<>'Expired')::int AS observable_response_6_24,
    pv.heart_rate_mean_pre6h,pv.sbp_mean_pre6h,pv.sbp_min_pre6h,pv.mbp_mean_pre6h,pv.mbp_min_pre6h,pv.spo2_min_pre6h,
    pu.urine_pre6h_ml,
    l.creatinine AS creatinine_pre,l.bun AS bun_pre,l.sodium AS sodium_pre,
    l.potassium AS potassium_pre,l.hemoglobin AS hemoglobin_pre,l.wbc AS wbc_pre,
    l.platelets AS platelet_pre,l.albumin AS albumin_pre,l.lactate AS lactate_pre,
    a.intubated AS ventilated_at_index,a.dialysis AS dialysis_apache_flag
FROM indexed x
LEFT JOIN uo u ON u.patientunitstayid=x.patientunitstayid
LEFT JOIN dose d ON d.patientunitstayid=x.patientunitstayid
LEFT JOIN map_summary m ON m.patientunitstayid=x.patientunitstayid
LEFT JOIN vaso v ON v.patientunitstayid=x.patientunitstayid
LEFT JOIN pre_vitals pv ON pv.patientunitstayid=x.patientunitstayid
LEFT JOIN pre_uo pu ON pu.patientunitstayid=x.patientunitstayid
LEFT JOIN pre_lab_ranked l ON l.patientunitstayid=x.patientunitstayid AND l.rn=1
LEFT JOIN eicu.apacheapsvar a ON a.patientunitstayid=x.patientunitstayid
ORDER BY x.patientunitstayid;
