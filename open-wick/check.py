import sys; sys.path.insert(0,'.')
import pandas as pd,numpy as np,news,fetch as F
from news import sim
S=pd.read_csv('data/open_stats.csv'); T=pd.read_csv('data/open_trades.csv')
bad=0;n=0
for s in ['CRCL','NBIS','NVDA','TSLA','AAPL','SPY']:
    z=np.load(f'data/{s}.npz'); d=pd.DataFrame(z['x'][:,:4],columns=list('ohlc'),index=pd.to_datetime(z['ts'],unit='ms',utc=True).tz_convert('America/New_York'))
    d=d[~d.index.duplicated()]; d=d[(d.index.dayofweek<5)&~pd.Index(d.index.date).isin(list(F.HOL))]
    full=d.between_time('09:30','11:14').groupby(lambda i:i.date()).size(); keep=set(full[full==105].index)
    for tf,end in((1,'09:30'),(5,'09:34'),(15,'09:44')):
        w=d.between_time('09:30',end); w=w[[x in keep for x in w.index.date]]; g=w.groupby(lambda i:i.date())
        o,h,l,c=g.o.first(),g.h.max(),g.l.min(),g.c.last(); r=(h-l).where(h>l); hi=pd.concat([o,c],axis=1).max(axis=1); lo=pd.concat([o,c],axis=1).min(axis=1)
        top,bot=((h-hi)/r),((lo-l)/r); m=r.notna(); A=pd.concat([h-o,o-l],axis=1).min(axis=1)/o*100
        got=[len(o),((top<=.05)|(bot<=.05))[m].mean(),(top<=.05)[m].mean(),np.percentile(A,80),np.percentile(A,95)]
        q=S[(S.sym==s)&(S.tf==tf)].iloc[0]; ref=[q.days,q['either'],q.bald_top,q.A80,q.A95]
        n+=5; bad+=sum(abs(a-b)>1e-6 for a,b in zip(got,ref))
print('recount',n,'numbers, different',bad)
T['cost']=.18/(2*T.x); T['gross']=T.net+T.cost*(T.how!='none')
def line(name,g):
    g=g.sort_values('day'); print(name,'symbols',g.sym.nunique(),'trades',len(g),*(f"{k} {news.row(g[k].to_numpy(),g.day.to_numpy())['mean']:+.3f} t={news.row(g[k].to_numpy(),g.day.to_numpy())['t']:.1f}" for k in('gross','net')))
cut=T.groupby('sym').day.transform(lambda x:sorted(x)[len(x)//2]); a,b=T[T.day<cut],T[T.day>=cut]
m=a.groupby('sym').net.mean(); mx=a.groupby('sym').x.mean()
line('all',T); line('h1 winners in h1',a[a.sym.isin(m[m>0].index)]); line('h1 winners in h2',b[b.sym.isin(m[m>0].index)])
top=m.nlargest(10).index; line('h1 top10 in h2',b[b.sym.isin(top)]); big=mx[mx>=1].index; line('x>=1% h1',a[a.sym.isin(big)]); line('x>=1% h2',b[b.sym.isin(big)])
line('NBIS',T[T.sym=='NBIS']);line('CRCL',T[T.sym=='CRCL'])
t=T[T.how!='none']; print('other side hit after one side:',t.how.isin(['stop','both']).mean().round(3)); 
q=S[S.tf==5].set_index('sym'); print(q.loc[['SPY','QQQ','TSM','AAPL','GOOGL','NVDA','TSLA','AMD','MSTR','COIN','CRCL','NBIS','CRWV'],['either','open_side','A50','A80','A90','A95']].round(2))
print(S[S.tf==5][['rel50','rel80','rel90','rel95']].median().round(2).to_dict(),S[S.tf==15][['rel50','rel80','rel90','rel95']].median().round(2).to_dict())
# excluding the very liquid indices: share of zero-volume style flat candles
g=S[S.tf==5]; print('either sd between symbols h1',g.either_h1.std().round(3),'expected from chance',np.sqrt((g.either*(1-g.either)/(g.days/2)).mean()).round(3))
