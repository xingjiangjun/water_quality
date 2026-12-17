"""Run from backend: PYTHONPATH=. .venv/bin/python storage/research/two-task-dec09/compare.py"""
from pathlib import Path
from datetime import datetime
import json
import numpy as np
import pandas as pd
from app.ml import registry, active_model, datasets, metrics
from app.ml.algorithms import get_algorithm

out = Path(__file__).resolve().parent
y = datasets.TARGET_COLUMN
for task, label, key in [('multimodal','多模态','saved_multimodal__多模态'),
                         ('dosage_forward','加药量','saved_dosage_forward__加药量数据集')]:
    old = registry.get_experiment(active_model.get_active_experiment_id(task))
    fs = old['features']
    cfg = datasets.get_config(key)
    t = cfg['time_column']
    cols = [t,'target_time',y,*fs] + (['matched_target_time','image_id'] if task=='multimodal' else [])
    df = pd.read_csv(datasets.dataset_path(key),usecols=cols).replace([np.inf,-np.inf],np.nan).dropna()
    df = df[df[y]>0].sort_values(t)
    df[t] = pd.to_datetime(df[t])
    df['end'] = pd.to_datetime(df.get('matched_target_time',df.target_time))
    dates = df[t].dt.normalize().unique()
    v,h = [pd.Timestamp(dates[int(len(dates)*p)]) for p in (.6,.8)]
    def split(bound, window):
        a=df[(df.end<bound)&(df[t]<bound-pd.Timedelta(minutes=48))]
        if window: a=a[a[t]>=bound-pd.Timedelta(days=window)]
        if task=='multimodal':
            videos=df.loc[df[t]>=bound,'image_id'].str.rsplit('-f',n=1).str[0]
            a=a[~a.image_id.str.rsplit('-f',n=1).str[0].isin(videos)]
        return a
    val=split(h,0)
    val=val[val[t]>=v]
    test=df[df[t]>=h]
    def fit(algo,params,a):
        return get_algorithm(algo).train(a[fs],a[y],params)
    def pred(model,a):
        return np.maximum(.01,model.predict(a[fs]))
    def score(model,a):
        return metrics.evaluate(a[y],pred(model,a))
    trials=[]
    for window in ([30,90,0] if task=='dosage_forward' else [0]):
        for leaves,child in [(7,80),(23,40)]:
            params=dict(n_estimators=220,learning_rate=.035,num_leaves=leaves,min_child_samples=child)
            a=split(v,window)
            m=fit('lightgbm',params,a)
            trials.append((score(m,val),window,params))
    vm,window,params=min(trials,key=lambda trial:trial[0]['mae'])
    a=split(h,window)
    m=fit('lightgbm',params,a)
    refparams=dict(old['params'])
    if old['algorithm']=='catboost': refparams['thread_count']=4
    ref=fit(old['algorithm'],refparams,split(h,0))
    preds=pred(m,test)
    checks={}
    if task=='multimodal':
        checks={'actual_high':int((test[y]>.3).sum()),'detected':int(((test[y]>.3)&(preds>.3)).sum()),
                'false_high':int(((test[y]<=.3)&(preds>.3)).sum())}
    else:
        dose='coagulant_dosage_kg_per_kt'
        lo,hi=a[dose].quantile([.05,.95])
        probe=test.iloc[::5]
        span=pred(m,probe.assign(**{dose:lo}))-pred(m,probe.assign(**{dose:hi}))
        checks={'probe_rows':len(probe),'sensitive_pct':round(float((span>=.03).mean()*100),1),'dose_range':[lo,hi]}
    eid=registry.new_experiment_id()
    rec=dict(experiment_id=eid,name=label+'-时序验证候选-'+eid[-4:],algorithm='lightgbm',algorithm_label='LightGBM',
             is_baseline=False,dataset_name=key,dataset_title=cfg['title'],features=fs,params=params,
             train_ratio=len(a)/(len(a)+len(test)),created_at=datetime.now().isoformat(timespec='seconds'),
             data=dict(total_rows=len(df),used_rows=len(a)+len(test),dropped_rows=len(df)-len(a)-len(test),
                       start=str(a[t].min()),end=str(test[t].max()),train_rows=len(a),test_rows=len(test),
                       split_time=str(h),split_purge_minutes=48),train_metrics=score(m,a),test_metrics=score(m,test),
             cv_metrics=None,cv_full_data=False,deployed_on_full_data=False,
             feature_importance=get_algorithm('lightgbm').feature_importance(m,fs),
             feature_ranges={f:dict(p5=float(a[f].quantile(.05)),p95=float(a[f].quantile(.95)),min=float(a[f].min()),max=float(a[f].max())) for f in fs},
             scatter=[dict(actual=float(x),predicted=float(z)) for x,z in zip(test[y].iloc[:500],preds[:500])],
             target_task=task,residual_base=None)
    report=dict(candidate=eid,trials=trials,window=window,validation_start=str(v),data=rec['data'],
                current_configuration_refit=score(ref,test),train=rec['train_metrics'],test=rec['test_metrics'],checks=checks)
    registry.save_experiment(rec,m)
    (out/(eid+'.json')).write_text(json.dumps(report,ensure_ascii=False,indent=2))
    print(json.dumps(report,ensure_ascii=False),flush=True)
