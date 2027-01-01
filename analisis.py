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
            df=yf.download(lote,start='2014-06-01',interval='1d',auto_adjust=True,group_by='ticker',threads=True,progress=False)
            if len(df): break
        except Exception as e: print(e)
        time.sleep(3)
    for s in lote:
        try:
            x=df[s][['High','Low','Close','Volume']].dropna(subset=['Close'])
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
C={k:{} for k in('px','tend','adr','liq','imp','rs')}
for s,x in V.items():
    x=x.copy();x.index=pd.DatetimeIndex(x.index).tz_localize(None).normalize();x=x[~x.index.duplicated()]
    g=em.puertas(x).reindex(I)
    for k in C: C[k][s]=g[k]
M={k:pd.DataFrame(v,index=I)[miem.columns] for k,v in C.items()};P=M['px'].ffill(limit=5)
RS=M['rs'].where(miem).rank(axis=1,pct=True)*100
OK=(M['tend'].eq(True)&(RS>=80)&(M['adr']>=3.5)&(M['liq']>=20e6)&(M['imp']>=30)).values
sma=lambda n:P.rolling(n).mean()
s21,s50,s200=sma(21).values,sma(50).values,sma(200).values;hi=P.rolling(252,min_periods=220).max().values;lo=P.rolling(252,min_periods=220).min().values
RS1=((P/P.shift(21)-1).where(miem).rank(axis=1,pct=True)*100).values
ret=P.pct_change(fill_method=None).where(miem.shift(1,fill_value=False)).clip(-.9,2).mean(axis=1).fillna(0);ew=(1+ret).cumprod().values
br=((P>sma(50))&miem).sum(axis=1)/miem.sum(axis=1)*100;sp=spy.values;sp200=spy.rolling(200).mean().values;sp50=spy.rolling(50).mean().values
p=P.values;rsv=RS.values;adr=M['adr'].values;mi=miem.values;i0=I.searchsorted(pd.Timestamp('2016-01-01'));n=len(I);R=[]
for j,s in enumerate(P.columns):
    i=i0;prev=OK[i0-1,j] if i0 else False
    while i<n:
        if not(OK[i,j] and mi[i,j]): i+=1;continue
        a=i;m=0
        while i+1<n and m<5:
            i+=1;m=0 if OK[i,j] else m+1
            if np.isnan(p[i,j]): i-=1;m=9
        q=p[a:i+1,j]
        def sal(stop=None,ma=None,lib=False):
            f=min(a+250,n-1) if lib else i
            for k in range(a+1,f+1):
                if np.isnan(p[k,j]): return p[k-1,j]/p[a,j]*100-100
                if stop and p[k,j]<=p[a,j]*(1-stop/100): return p[k,j]/p[a,j]*100-100
                if ma is not None and k>a+2 and p[k,j]<ma[k,j]: return p[k,j]/p[a,j]*100-100
            return p[f,j]/p[a,j]*100-100
        R.append(dict(sym=s,sec=sec.get(s,'?'),ent=I[a].date(),ses=i-a,cer=int(m>=5),prev=int(a==i0),rs=rsv[a,j],adr=adr[a,j],r=q[-1]/q[0]*100-100,max=np.nanmax(q)/q[0]*100-100,min=np.nanmin(q)/q[0]*100-100,
          d5=q[min(5,len(q)-1)]/q[0]*100-100,f20=p[a+20,j]/p[a,j]*100-100 if a+20<n else np.nan,ew20=ew[a+20]/ew[a]*100-100 if a+20<n else np.nan,spy=sp[i]/sp[a]*100-100,ew=ew[i]/ew[a]*100-100,
          dmax=p[a,j]/hi[a,j]*100-100,ext21=p[a,j]/s21[a,j]*100-100,ext200=p[a,j]/s200[a,j]*100-100,dmin=p[a,j]/lo[a,j]*100-100,rs1=RS1[a,j],br50=br.iloc[a],spy200=sp[a]/sp200[a]*100-100,spy50=sp[a]/sp50[a]*100-100,
          st7=sal(7),st10=sal(10),sm21=sal(None,s21),sm50=sal(None,s50,True)))
        i+=1
D=pd.DataFrame(R).round(3);D.to_csv('analisis.csv',index=False)
json.dump(dict(spy={str(y):float(g.iloc[-1]/g.iloc[0]-1) for y,g in spy.groupby(spy.index.year)},datos=len(V),todos=len(todos),miembros={str(k):float(v) for k,v in miem.groupby(I.year).mean().sum(axis=1).items()}),open('analisis.json','w'))
print(len(D),D.r.describe())
