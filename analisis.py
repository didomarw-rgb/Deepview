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
R=[];cnt={f:F[f].sum(axis=1).values for f in F};nm=miem.sum(axis=1).values
M50,M20=s50.values,s20.values
for f,S in F.items():
    S=S.values
    nuevo=S&~(pd.DataFrame(S).shift(1,fill_value=False).rolling(5,min_periods=1).max()>0).values
    for j in range(len(cols)):
        lib=0
        for i in np.flatnonzero(nuevo[:,j]):
            if i<i0-1 or i+1>=n or np.isnan(o[i+1,j]): continue
            k=i+1;e=o[k,j]*(1+SL);q=dict(f=f,sym=cols[j],sec=sec.get(cols[j],'?'),ent=I[k].date(),k=k,j=j,dh=dh.values[i,j],dl=dl.values[i,j],r1=r1.values[i,j],r6=r6.values[i,j],r12=rs12.values[i,j],vol=vol[i,j],cnt=cnt[f][i]/nm[i]*593,spy200=sp[i]/sp200[i]*100-100,ma200=pf[i,j]/s200.values[i,j]*100-100,ma20sube=int(M20[i,j]>M20[i-3,j]),sobre20=int(pf[i,j]>M20[i,j]))
            for z in(20,60,120,250):
                if k+z<n: q[f'f{z}']=pf[k+z,j]/e*100-100;q[f's{z}']=sp[k+z]/sp[i]*100-100;q[f'w{z}']=ew[k+z]/ew[i]*100-100
            if k+60<n: q['min60']=np.nanmin(l[k:k+61,j])/e*100-100;q['max60']=np.nanmax(h[k:k+61,j])/e*100-100
            for nom,(t,px) in dict(diego=sal_diego(j,k,e),ma50=sal_ma(j,k,M50),ma20=sal_ma(j,k,M20)).items():
                q['r_'+nom]=px/e*100-100;q['d_'+nom]=t-k;q['s_'+nom]=sp[t]/sp[i]*100-100;q['ab_'+nom]=int(t==n-1)
            R.append(q)
D=pd.DataFrame(R);D.round(3).to_csv('analisis.csv',index=False);print(D.groupby('f').size())
# cestas: todas las senales, peso igual, mantenidas 60 sesiones
dr=P.pct_change(fill_method=None).clip(-.9,2).values;B={'SPY':pd.Series(sp,index=I).pct_change(),'universo':pd.Series(ew,index=I).pct_change()}
for f,g in D.groupby('f'):
    W=np.zeros_like(dr,dtype=bool)
    for k,j in zip(g.k,g.j): W[k+1:k+61,j]=True
    B[f]=pd.Series(np.nan_to_num(np.nanmean(np.where(W,dr,np.nan),axis=1)),index=I)
B=pd.DataFrame(B).iloc[i0:];B.round(6).to_csv('analisis_eq.csv');E=(1+B).cumprod();a=len(E)/252
print(pd.DataFrame({k:dict(total=(v.iloc[-1]-1)*100,anual=(v.iloc[-1]**(1/a)-1)*100,caida=(v/v.cummax()-1).min()*100) for k,v in E.items()}).round(1).to_string())
print((((1+B).groupby(B.index.year).prod()-1)*100).round(0).to_string())
pd.DataFrame({'rez':cnt['rezagada']/nm*593,'tem':cnt['temprano']/nm*593,'spy':sp,'ew':ew},index=I).iloc[i0:].round(4).to_csv('analisis_cnt.csv')
for f in('rezagada',):
    q=D[(D.f==f)].sample(2,random_state=2)
    for _,x in q.iterrows(): print(x[['sym','ent','dh','dl','r1','r6','r_diego','d_diego']].to_dict());k,j=int(x.k),int(x.j);print(pd.DataFrame({'o':o[k-1:k+9,j],'h':h[k-1:k+9,j],'l':l[k-1:k+9,j],'c':c[k-1:k+9,j]},index=I[k-1:k+9]).round(2).to_string())
