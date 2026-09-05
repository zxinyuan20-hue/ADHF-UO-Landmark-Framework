"""Synthetic-only smoke pipeline, not a paper-result reproduction.
Packages: requirements.txt. Input: config/study.json; no clinical data.
Output: aggregate synthetic metrics and a module log under outputs/.
Reproducibility: fixed configured seed; group-contained fitting and imputation.
"""
from pathlib import Path
import argparse, json, logging
import numpy as np
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from pipeline_utils import grouped_folds, binary_metrics


def main():
    root = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser()
    parser.add_argument('--config', default='config/study.json')
    args = parser.parse_args()
    cfg = json.loads((root / args.config).read_text(encoding='utf-8'))
    if not cfg['demo_only'] or cfg['input_path'] is not None:
        raise ValueError('This demonstration cannot consume patient data')
    out = (root / cfg['output_dir']).resolve()
    if not out.is_relative_to(root / 'outputs'):
        raise ValueError('Outputs must stay in the repository outputs directory')
    (out/'logs').mkdir(parents=True, exist_ok=True)
    logging.basicConfig(level=logging.INFO, handlers=[logging.StreamHandler(),
        logging.FileHandler(out/'logs/01_demo_pipeline.log', encoding='utf-8')])
    rng = np.random.default_rng(cfg['seed'])
    x = rng.normal(size=(500, 4))
    y = rng.binomial(1, 1/(1+np.exp(-(.8*x[:, 0]-.4*x[:, 1]-1))))
    x[rng.random(x.shape)<.05] = np.nan
    subjects = np.repeat(np.arange(250), 2)
    p = np.full(len(y), np.nan)
    for train, test in grouped_folds(y, subjects, cfg['outer_folds'], cfg['seed']):
        model = make_pipeline(SimpleImputer(strategy='median', add_indicator=True),
                              StandardScaler(), LogisticRegression(random_state=cfg['seed']))
        model.fit(x[train], y[train])
        p[test] = model.predict_proba(x[test])[:, 1]
    report = {'status':'SYNTHETIC_DEMONSTRATION_NOT_STUDY_RESULTS',
              'seed':cfg['seed'], 'n':len(y), **binary_metrics(y, p)}
    (out/'demo_metrics.json').write_text(json.dumps(report, indent=2), encoding='utf-8')
    logging.info('Saved aggregate synthetic smoke metrics; no individual records saved')


if __name__ == '__main__':
    main()
