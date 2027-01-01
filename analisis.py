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

M50=s50.values;M20=s20.values;p5=P0.rolling(5).min().shift(1).values;pl=Lo.shift(1).values
def sim(j,k,e,tp=None,st=None,giro=None,ma=None,mx=250,diego=False):
    """devuelve (dia de salida, precio). Si el mismo dia toca stop y objetivo, cuenta el stop."""
    stop=e*(1-st/100) if st else 0;top=c[k,j];arm=False
    for t in range(k,min(k+mx,n-1)+1):
        if np.isnan(c[t,j]): return t,pf[t-1,j]
        if t>k and stop and l[t,j]<=stop: return t,min(o[t,j],stop)*(1-SL)
        if tp and t>k and h[t,j]>=e*(1+tp/100): return t,max(o[t,j],e*(1+tp/100))*(1-SL)
        if t==k and stop and c[t,j]<=stop: return t,c[t,j]*(1-SL)
        top=max(top,c[t,j]);arm=arm or top>=e*1.05
        if giro=='min' and arm and t>k and c[t,j]<pl[t,j]: return t,c[t,j]*(1-SL)   # en beneficio y cierra bajo el minimo de ayer
        if giro=='5d' and t>k+2 and c[t,j]<p5[t,j]: return t,c[t,j]*(1-SL)
        if ma is not None and t>k+2 and c[t,j]<ma[t,j]: return t,c[t,j]*(1-SL)
        if diego and t-k>=2 and c[t,j]>=top: stop=max(stop,min(o[t-1,j],c[t-1,j]))
    t=min(k+mx,n-1);return t,pf[t,j]
REG={'tu stop':dict(st=2,diego=True),'+10% / stop 2%':dict(tp=10,st=2),'+10% / stop 5%':dict(tp=10,st=5),'+10% / stop 7%':dict(tp=10,st=7),'+10% / stop 10%':dict(tp=10,st=10),'+10% / sin stop (60s)':dict(tp=10,mx=60),'+20% / stop 10%':dict(tp=20,st=10),
'giro tras +5% / stop 5%':dict(giro='min',st=5),'giro tras +5% / stop 10%':dict(giro='min',st=10),'minimo 5 dias / stop 7%':dict(giro='5d',st=7),'SMA20':dict(ma=M20),'60 sesiones':dict(mx=60),'120 sesiones':dict(mx=120)}
TAB=[];CUR={}
for f in('rezagada','temprano'):
    S=F[f].values;nuevo=S&~(pd.DataFrame(S).shift(1,fill_value=False).rolling(5,min_periods=1).max()>0).values
    sig=[(a+1,j) for a,j in zip(*np.nonzero(nuevo)) if a>=i0-1 and a+1<n and not np.isnan(o[a+1,j])];porl={}
    for a,j in zip(*np.nonzero(S)):
        if a>=i0-1 and a+1<n and not np.isnan(o[a+1,j]): porl.setdefault(a+1,[]).append(j)
    for nom,kw in REG.items():
        rr=[];
        for k,j in sig:
            e=o[k,j]*(1+SL);t,px=sim(j,k,e,**kw);rr.append((px/e*100-100,t-k,sp[t]/sp[k-1]*100-100,I[k].year))
        x=np.array(rr);memo={};tot=[];dd=[];num=[];inv=[]
        for seed in range(15):       # cartera que rota: 5 huecos; al quedar uno libre compra al dia siguiente una candidata al azar de la lista
            rng=np.random.default_rng(seed);cash=1.;pos=[];eq=[];m=0;iv=0
            for t in range(i0,n):
                lib=5-len(pos);val=cash+sum(u*pf[t-1,j] for j,u,te,pe in pos)
                if lib and t in porl:
                    cs=[j for j in porl[t] if all(j!=z[0] for z in pos)]
                    for j in rng.permutation(cs)[:lib]:
                        j=int(j);e=o[t,j]*(1+SL)
                        if (t,j) not in memo: memo[t,j]=sim(j,t,e,**kw)
                        te,pe=memo[t,j];w=min(val/5,cash);
                        if w<=0: continue
                        cash-=w*1.001;pos.append((j,w/e,te,pe));m+=1
                for z in pos[:]:
                    if z[2]==t: cash+=z[1]*z[3]*.999;pos.remove(z)
                v=sum(u*pf[t,j] for j,u,te,pe in pos);eq.append(cash+v);iv+=v/(cash+v)
            E=pd.Series(eq,index=I[i0:]);tot.append(E.iloc[-1]**(252/len(E))*100-100);dd.append((E/E.cummax()-1).min()*100);num.append(m);inv.append(iv/len(E)*100)
            CUR.setdefault((f,nom),[]).append(E.groupby(E.index.year).last().pct_change().values*100)
        TAB.append(dict(f=f,regla=nom,n=len(x),ac=(x[:,0]>0).mean()*100,media=x[:,0].mean(),mna=np.median(x[:,0]),vsSPY=(x[:,0]-x[:,2]).mean(),ses=x[:,1].mean(),anios=sum(x[x[:,3]==y,0].mean()>x[x[:,3]==y,2].mean() for y in range(2016,2027)),cart_anual=np.median(tot),peor=min(tot),mejor=max(tot),caida=np.median(dd),ops_anio=np.median(num)/(len(E)/252),invertido=np.median(inv)))
T=pd.DataFrame(TAB);T.round(3).to_csv('analisis.csv',index=False);print(T.round(1).to_string());print('SPY anual',sp[-1]/sp[i0],(sp[-1]/sp[i0])**(252/(n-i0))*100-100)
