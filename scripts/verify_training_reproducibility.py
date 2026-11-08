"""Fit saved model configurations twice on real train data without replacing artifacts."""
from pathlib import Path
import sys
import json
import warnings
import numpy as np
from sklearn.base import clone
from sklearn.exceptions import ConvergenceWarning
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'src'))
from smartbpm.ml_training import load_development_data,checked_features,predict_probability,TARGET
from smartbpm.ml_features import feature_matrix
from smartbpm.ml_advanced import load_advanced_bundle
from smartbpm.ml_evaluation import evaluate
from smartbpm.simulation.common import protected_hashes,write_json


def main():
    protected=protected_hashes(ROOT)
    train,validation,_=load_development_data(ROOT)
    models,predictions,_,_,_,_,_=load_advanced_bundle(ROOT)
    x=checked_features(feature_matrix(train));xv=feature_matrix(validation)
    rows=[]
    for name,saved in models.items():
        a,b=clone(saved),clone(saved)
        with warnings.catch_warnings():
            warnings.simplefilter('error',ConvergenceWarning)
            a.fit(x,train[TARGET]);b.fit(x,train[TARGET])
        p,p2=predict_probability(a,xv),predict_probability(b,xv)
        np.testing.assert_array_equal(p,p2)
        np.testing.assert_allclose(p,predictions[name+'_probability'],atol=1e-12,rtol=0)
        rows.append({'family':name,'fits_reproducible':True,'saved_predictions_match':True,
            'validation_metrics_at_0_5':evaluate(validation[TARGET],p,.5)})
    assert protected==protected_hashes(ROOT)
    report={'passed':True,'training_cases':len(train),'validation_cases':len(validation),
        'test_evaluated':False,'saved_artifacts_modified':False,'models':rows}
    write_json(ROOT/'outputs/reports/baseline_phase/ml_retraining_verification.json',report)
    print(json.dumps({'passed':True,'models_fitted_twice':len(rows),'training_cases':len(train),'validation_cases':len(validation)}))

if __name__=='__main__':main()
