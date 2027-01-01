import io,re,json,sys,time,datetime as dt
import numpy as np,pandas as pd,yfinance as yf
import build_feed as bf, embudo as em
import urllib.request
def csv(n): return pd.read_csv(io.BytesIO(urllib.request.urlopen('https://raw.githubusercontent.com/fja05680/sp500/HEAD/'+n,timeout=60).read()))
fix=lambda s:str(s).replace('.','-').strip()
REN={'FB':'META','ANTM':'ELV','ABC':'COR','FISV':'FI','BLL':'BALL','PKI':'RVTY','CTL':'LUMN','HCP':'DOC','PEAK':'DOC','WLTW':'WTW','VIAC':'PSKY','PARA':'PSKY','CBS':'PSKY','RE':'EG','FLT':'CPAY','HRS':'LHX','UTX':'RTX','BBT':'TFC','SYMC':'GEN','NLOK':'GEN','JEC':'J','COG':'CTRA','WLP':'ELV','DISCA':'WBD','TMK':'GL','PCLN':'BKNG','COH':'TPR','KORS':'CPRI','LUK':'JEF','HCN':'WELL','FBHS':'FBIN','INFO':'INFO','MMC':'MRSH','SQ':'XYZ','WRK':'SW','DWDP':'DD','ADS':'BFH','MYL':'VTRS','GPS':'GAP','LB':'BBWI','CDAY':'DAY'}
H=csv('S%26P%20500%20Historical%20Components.csv');H['date']=pd.to_datetime(H['date'])
act=csv('S%26P%20500%20Current%20Components.csv');sec={fix(r['Symbol']):r['GICS Sector'] for _,r in act.iterrows()}
H=[(d,{REN.get(fix(s),fix(s)) for s in str(x).split(',')}) for d,x in zip(H['date'],H['tickers'])]
base=max(d for d,_ in H if d<=pd.Timestamp('2014-06-01'));H=[h for h in H if h[0]>=base]
todos=set().union(*[s for _,s in H]);print('cambios',len(H),'todos',len(todos))
V={};L=sorted(todos)+['SPY']
for i in range(0,len(L),80):
    lote=L[i:i+80]
    for k in range(3):
        try:
            df=yf.download(lote,start='2009-06-01',interval='1d',auto_adjust=True,group_by='ticker',threads=True,progress=False)
            if len(df): break
        except Exception as e: print(e)
        time.sleep(3)
    for s in lote:
        try:
            x=df[s][['Open','High','Low','Close','Volume']].dropna(subset=['Close'])
            if len(x)>=60: V[s]=x
        except Exception: pass
    time.sleep(1)
print('con datos',len(V),'sin datos',len(todos)-len([s for s in V if s!='SPY']))
spy=V.pop('SPY')['Close'];I=pd.DatetimeIndex(spy.index).tz_localize(None).normalize();spy.index=I
I=I[I<='2026-12-31'];spy=spy.reindex(I)
# pertenencia punto en el tiempo
miem=pd.DataFrame(False,index=I,columns=sorted(V))
for k,(d,S) in enumerate(H):
    f=H[k+1][0] if k+1<len(H) else I[-1]+pd.Timedelta(days=1);m=(I>=d)&(I<f)
    if m.any(): miem.loc[m,[s for s in S if s in V]]=True
falta=sorted(todos-set(V));print('sin datos:',len(falta),falta)
print('miembros con datos por año',miem.groupby(I.year).mean().sum(axis=1).round().to_dict())


raw={}
for s,x in V.items():
    x=x.copy();x.index=pd.DatetimeIndex(x.index).tz_localize(None).normalize();raw[s]=x[~x.index.duplicated()].reindex(I)
cols=list(miem.columns);m=lambda k:pd.DataFrame({s:raw[s][k] for s in cols},index=I)
O,Hh,Lo,P0=m('Open'),m('High'),m('Low'),m('Close');P=P0.ffill(limit=5);Pm=P.where(miem)
puesto=lambda k:((P/P.shift(k)-1).where(miem).rank(axis=1,pct=True)*98+1).round()
r1,r6=puesto(21),puesto(126);hi=P.rolling(252,min_periods=230).max();lo=P.rolling(252,min_periods=230).min();dh=(P/hi-1)*100;dl=(P/lo-1)*100
s20,s50,s200=(P.rolling(n).mean() for n in(20,50,200))
F={'rezagada':(dh<=-25)&(dl>=8)&(r1>r6)&(P>s50)&miem,'temprano':(dh<=-25)&(dl>=5)&(r1>r6)&(P>s20)&(s20>s20.shift(3))&miem,'caida sin giro':(dh<=-25)&~((r1>r6)&(P>s20))&miem}
F['caida sin giro']=F['caida sin giro']
ret=P.pct_change(fill_method=None).where(miem.shift(1,fill_value=False)).clip(-.9,2);ew=(1+ret.mean(axis=1).fillna(0)).cumprod().values
sp=spy.values;sp200=spy.rolling(200).mean().values;o,h,l,c=O.values,Hh.values,Lo.values,P0.values;pf=P.values;n=len(I);i0=I.searchsorted(pd.Timestamp('2016-01-01'));SL=.001
vol=(P.pct_change(fill_method=None).rolling(20).std()*100).values;wk=P.rolling(100).mean().values
rs12=puesto(252)
def sal_diego(j,k,e):
    stop=e*.98;mx=c[k,j]
    for t in range(k,n):
        if np.isnan(c[t,j]): return t,pf[t-1,j]
        if t>k and l[t,j]<=stop: return t,min(o[t,j],stop)*(1-SL)
        if t==k and c[t,j]<=stop: return t,c[t,j]*(1-SL)
        if t-k>=2 and c[t,j]>=mx: stop=max(stop,min(o[t-1,j],c[t-1,j]))
        mx=max(mx,c[t,j])
    return n-1,pf[n-1,j]
def sal_ma(j,k,ma):
    for t in range(k+3,n):
        if np.isnan(c[t,j]): return t,pf[t-1,j]
        if c[t,j]<ma[t,j]: return t,c[t,j]*(1-SL)
    return n-1,pf[n-1,j]



# --- rondas a ciegas: fecha al azar, 4 candidatas al azar de la lista, sectores distintos ---
import base64
V0=m('Volume').values;LS=F['rezagada'].values;SEC=[sec.get(s,'otro') for s in cols];nom={fix(r['Symbol']):r['Security'] for _,r in act.iterrows()}
rng=np.random.default_rng(20270103);ANT,DES=330,121;RO=[];ANTES=json.load(open('vistas1.json'))['r']+json.load(open('vistas2.json'))['r'];FZ=[puesto(k).values for k in(21,126,252)];M2=spy.rolling(200).mean().values;de=lambda x:base64.b64decode(x[::-1]).decode();usa={json.loads(de(s['x']))[0] for q in ANTES for s in q['s']};vis=[];viejas=[int(I.searchsorted(pd.Timestamp(de(q['f'])))) for q in ANTES]
cand=[t for t in range(i0,n-DES-1) if I[t].weekday()==4];rng.shuffle(cand)
def val(t,j): return not(np.isnan(o[t-ANT+1:t+DES+1,j]).any() or np.isnan(c[t-ANT+1:t+DES+1,j]).any())
des=0
for t in cand:
    if len(RO)>=14: break
    if any(abs(t-x)<90 for x in vis) or any(abs(t-x)<20 for x in viejas): continue
    js=[j for j in np.flatnonzero(LS[t]) if cols[j] not in usa]
    ok=[j for j in js if val(t,j)];des+=len(js)-len(ok);rng.shuffle(ok);e=[];ss=set()
    for j in ok:
        if SEC[j] not in ss: e.append(int(j));ss.add(SEC[j])
        if len(e)==4: break
    if len(e)<4: continue
    vis.append(t);r=slice(t-ANT+1,t+DES+1);S=[]
    for j in e:
        usa.add(cols[j]);b=100/c[t,j];v=V0[r,j];f=lambda z:[round(float(q*b),2) for q in z[r,j]]
        
        W=[];ini=t-ANT+1
        for k in range(1,195):
            a0,a1=ini-5*k,ini-5*(k-1)
            if a0<0 or np.isnan(c[a0:a1,j]).any() or np.isnan(o[a0,j]): break
            W.append([round(float(q*b),2) for q in(o[a0,j],np.nanmax(h[a0:a1,j]),np.nanmin(l[a0:a1,j]),c[a1-1,j])]+[int(round(np.nan_to_num(V0[a0:a1,j]).sum()/np.nanmean(v)*100))])
        S.append(dict(w=W[::-1],g=SEC[j],f=[[int(np.nan_to_num(z[q,j])) for q in range(t,t+DES+1)] for z in FZ],x=base64.b64encode(json.dumps([cols[j],nom.get(cols[j],cols[j]),SEC[j]]).encode()).decode()[::-1],o=f(o),h=f(h),l=f(l),c=f(c),v=[int(round(q)) for q in np.nan_to_num(v/np.nanmean(v)*100)]))
    RO.append(dict(m=[round(float(sp[q]/M2[q]*100-100),1) for q in range(t,t+DES+1)],f=base64.b64encode(str(I[t].date()).encode()).decode()[::-1],b=[round(float(q/sp[t]*100),2) for q in sp[t:t+DES+1]],s=S))
json.dump(dict(ant=ANT,des=DES,r=RO),open('analisis_ronda.json','w'),separators=(',',':'));print('RONDAS',len(RO),'años',sorted(I[t].year for t in vis),'descartadas por falta de datos',des)
