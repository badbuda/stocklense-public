import csv, gzip, json, os
from pathlib import Path
from statistics import mean
from unittest.mock import patch
from research.historical_band_tax import build
from research import rebalance_tax_study as model

root=Path(os.environ['STOCKLENS_REPO'])
rows=json.loads(gzip.decompress(Path(__file__).with_name('daily.json.gz').read_bytes()))
fx={r['date']:float(r['ils_per_usd']) for r in csv.DictReader((root/'research/reports/sl51_bands_dec13/fx.csv').open())}
quotes=[]
state=None
price=rows[0]['tc']
for i,r in enumerate(rows):
    if i:
        prev=rows[i-1]['qc']
        op=price*(1+3*(r['qo']/prev-1))
        price*=1+3*(r['qc']/prev-1)
        assert min(op,price)>0
    else:
        op=r['to']
    if i>=200:
        ratio=rows[i-1]['qc']/mean(x['qc'] for x in rows[i-200:i])
        if state is None or ratio>1.01 or ratio<.99:
            state=3 if ratio>1 else 0
        quotes.append((r,op,price,{'frozen':r['l'],'classic':3 if ratio>1 else 0,'hysteresis':state,'graded':0 if ratio<.99 else 1.25 if ratio<1 else 2 if ratio<1.01 else 3}))
out=[]
for name in ('frozen','classic','hysteresis','graded'):
 for instrument in ('observed','synthetic'):
  events=build([dict(r,l=levels[name],to=op if instrument=='synthetic' else r['to'],tc=price if instrument=='synthetic' else r['tc']) for r,op,price,levels in quotes],fx)
  for period,lo,hi in [('full','','9999'),('post_prior_report','2026-11-11','9999'),('covid','2020','2021'),('2022','2022','2023')]:
   sample=[e for e in events if lo<=e['date']<hi]
   for slip in (.001,.002):
    for withheld in (True,False):
     with patch.object(model,'SLIP',slip):
      res=model.replay(sample,immediate_tax_withholding=withheld)
     terminal=res['terminal_liquidation_research']['estimated_after_tax_value_if_liquidated_usd']
     out.append(dict(strategy=name,instrument=instrument,period=period,start=sample[0]['date'],end=sample[-1]['date'],sessions=len(sample),slip=slip,withheld=withheld,terminal=terminal,maxdd=res['max_drawdown'],orders=sum(res['counts'].values()),turnover=res['total_turnover_usd']))
with open('results.csv','w') as f:
 w=csv.DictWriter(f,out[0]);w.writeheader();w.writerows(out)
for r in out:
 if r['instrument']=='observed' and r['slip']==.001 and r['withheld'] and r['period'] in ('full','post_prior_report'):print(r)
