"""國3春節小客車：使用未來年份的歷史資料回推舊年份，並作遮蔽回測。

這是事後重建，不是事前預測：會用到目標日期實際的國3全線每日延車公里。
需要 pandas 與 numpy；依本檔位置讀取同資料包內的資料，重跑會覆寫補估 CSV 與回測結果。
"""
from pathlib import Path
import numpy as np
import pandas as pd

ROOT=Path(__file__).resolve().parent
ACTUAL=ROOT/'01_國3每小時實測_2022至2025'
INPUT=ROOT/'04_模型輸入'
HIST=ROOT/'02_國3小客車補估_2014至2021'
RESULT=ROOT/'03_回測結果'
for p in [HIST,RESULT]:p.mkdir(parents=True,exist_ok=True)

def read_actual(year):
    base=ACTUAL if year<=2025 else INPUT
    data=pd.read_csv(base/f'國道3號_{year}_春節每小時_原始實測.csv',
                     dtype={'date':str,'gantry_id':str,'direction':str})
    assert (data.data_status=='M03A實測').all()
    assert data.observed_intervals.eq(12).all() and data.expected_intervals.eq(12).all()
    assert not data.duplicated(['date','hour','gantry_id','vehicle_type']).any()
    data['year']=year
    return data

daily=pd.read_csv(INPUT/'每日國3實測_春節期間.csv',dtype={'date':str})
assert not daily.date.duplicated().any() and (daily.mvk3>0).all()
gates=pd.read_csv(INPUT/'候選門架_2013與2022至2026都有.csv',dtype=str)
assert gates.gantry_id.nunique()==len(gates)==138
obs=pd.concat([read_actual(y) for y in range(2022,2027)],ignore_index=True)
obs=obs[(obs.vehicle_type==31)&(obs.gantry_id.isin(set(gates.gantry_id)))].copy()
obs=obs.merge(daily[['date','mvk3','offset']],on='date',how='left',validate='many_to_one')
assert obs.mvk3.notna().all()
assert obs.lunar_new_year_eve_offset.eq(obs.offset).all()
obs['ratio']=obs.traffic_count/obs.mvk3
KEY=['offset','hour','gantry_id']

def model(train):
    grouped=train.groupby(KEY,as_index=False).agg(
        ratio=('ratio','median'),baseline=('traffic_count','median'),
        reference_count=('year','nunique'),ref_daily_min=('mvk3','min'),ref_daily_max=('mvk3','max'))
    # 門架都在五年資料中，仍逐鍵記錄實際參考年份。
    years=train.groupby(KEY,as_index=False).agg(reference_years=('year',lambda s: ','.join(str(y) for y in sorted(set(s)))))
    return grouped.merge(years,on=KEY,validate='one_to_one')

def measure(df,col):
    available=df[df[col].notna()]
    if available.empty:return 0,None,None
    err=(available[col]-available.traffic_count).abs()
    denominator=available.traffic_count.sum()
    return len(available),float(err.mean()),float(err.sum()/denominator*100) if denominator>0 else None

metrics=[];individual=[];example=[]
for year in range(2022,2026):
    train=obs[obs.year>year]  # 只用較晚年份，模擬資料缺口位於整批參考資料之前。
    test=obs[obs.year==year].copy()
    pred=test.merge(model(train),on=KEY,how='left',validate='many_to_one',suffixes=('','_fit'))
    pred['estimate']=np.rint(pred.ratio_fit*pred.mvk3).clip(lower=0)
    pred['baseline_estimate']=np.rint(pred.baseline).clip(lower=0)
    n,mae,wape=measure(pred,'estimate');_,bmae,bwape=measure(pred,'baseline_estimate')
    a=pred[pred.estimate.notna()]
    metrics.append({'測試年份':year,'參考年份':','.join(map(str,sorted(train.year.unique()))),'全部實測筆數':len(pred),'可回測筆數':n,'可回測比例_%':round(100*n/len(pred),2),
                    '倍率法_MAE_每小時車次':round(mae,2),'倍率法_WAPE_%':round(wape,2),
                    '直接參考法_MAE_每小時車次':round(bmae,2),'直接參考法_WAPE_%':round(bwape,2),
                    '僅1個參考年的比例_%':round(100*(a.reference_count==1).mean(),2)})
    for (gid,direction),g in pred.groupby(['gantry_id','direction']):
        count,m,w=measure(g,'estimate');_,bm,bw=measure(g,'baseline_estimate')
        individual.append({'測試年份':year,'門架代碼':gid,'方向':direction,'全部筆數':len(g),'可回測筆數':count,
                           '可回測比例_%':round(100*count/len(g),2),'倍率法_MAE':round(m,2) if m is not None else None,
                           '倍率法_WAPE_%':round(w,2) if w is not None else None,'直接參考法_WAPE_%':round(bw,2) if bw is not None else None})
    ex=pred[pred.gantry_id.isin(['03F0116S','03F0116N'])].copy()
    ex['回測狀態']=np.where(ex.estimate.notna(),'可比較','缺少符合條件的參考日')
    ex=ex.rename(columns={'date':'日期','hour':'小時標記','offset':'距除夕天數','gantry_id':'門架代碼','direction':'方向','traffic_count':'實際小客車車次','mvk3':'當日國3百萬車公里_實測','estimate':'倍率法補估','baseline_estimate':'直接參考法補估','reference_count':'參考年數','reference_years':'參考年份'})
    example.append(ex[['日期','小時標記','距除夕天數','門架代碼','方向','實際小客車車次','當日國3百萬車公里_實測','倍率法補估','直接參考法補估','參考年數','參考年份','回測狀態']])
pd.DataFrame(metrics).to_csv(RESULT/'小客車_逐年回測摘要.csv',index=False,encoding='utf-8-sig')
pd.DataFrame(individual).to_csv(RESULT/'小客車_逐門架回測摘要.csv',index=False,encoding='utf-8-sig')
pd.concat(example,ignore_index=True).to_csv(RESULT/'汐止系統示範_逐小時回測明細.csv',index=False,encoding='utf-8-sig')

# 僅估計 2013 門架名錄和 2022～2026 資料共同出現的代碼；中間年份是否異動仍須核對。
target=daily[daily.year.between(2014,2021)].copy()
target=target.merge(gates[['gantry_id','direction']],how='cross').merge(pd.DataFrame({'hour':range(24)}),how='cross')
est=target.merge(model(obs),on=KEY,how='left',validate='many_to_one')
assert len(est)==56*138*24
est['estimated_count']=np.rint(est.ratio*est.mvk3).clip(lower=0)
est['outside_reference']=np.where(est.ratio.notna(),np.where((est.mvk3<est.ref_daily_min)|(est.mvk3>est.ref_daily_max),'是','否'),'無法判定')
est['data_status']=np.where(est.estimated_count.notna(),'模型補估_非實測','缺少參考資料_未補估')
est=est.rename(columns={'date':'日期','hour':'小時標記','offset':'距除夕天數','gantry_id':'門架代碼','direction':'方向','estimated_count':'估計小客車車次','mvk3':'當日國3百萬車公里_實測','reference_count':'參考年數','reference_years':'參考年份','outside_reference':'國3日量超出參考範圍','data_status':'資料性質','ref_daily_min':'參考年國3日量最小','ref_daily_max':'參考年國3日量最大'})
cols=['日期','小時標記','距除夕天數','門架代碼','方向','資料性質','估計小客車車次','當日國3百萬車公里_實測','參考年數','參考年份','國3日量超出參考範圍','參考年國3日量最小','參考年國3日量最大']
est=est.sort_values(['日期','小時標記','門架代碼'])
est['估計小客車車次']=est['估計小客車車次'].astype('Int64')
est['參考年數']=est['參考年數'].astype('Int64')
for year,g in est.groupby('year'):
    g[cols].to_csv(HIST/f'國道3號_{year}_春節每小時_小客車模型補估.csv',index=False,encoding='utf-8-sig')
print('已完成：',len(metrics),'個年份回測，',len(est),'筆舊年份小客車補估。')
print('無參考值而未補估：',int(est['估計小客車車次'].isna().sum()),'筆。')
