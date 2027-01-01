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


# --- SEMANAL, como el Dashboard de fondos ---
wk=I.to_period('W-FRI');ult=pd.Series(range(n),index=I).groupby(wk).last().values;pri=pd.Series(range(n),index=I).groupby(wk).first().values;nw=len(ult)
Po=O.ffill(limit=5).values;ws=pf[ult];wo=Po[pri];W=pd.DataFrame(ws,columns=cols);ma30=W.rolling(30).mean();sube=(ma30/ma30.shift(4)-1).values*100;ma30=ma30.values
verde=ws>wo;verde2=verde&np.vstack([np.zeros((1,len(cols)),bool),verde[:-1]]);mx13=W.shift(1).rolling(13).max().values
vw=m('Volume').fillna(0).groupby(wk).sum();vok=(vw.values>=vw.rolling(10).mean().shift(1).values)
DH=dh.values[ult];LST=F['rezagada'].values[ult];MI=miem.values[ult];SEC=np.array([sec.get(s,'otro') for s in cols]);w0=int(np.searchsorted(ult,i0))
ENT={'rezagada + 2 verdes':LST&verde2,'base + rotura 13 sem':(DH<=-25)&MI&verde2&(ws>mx13)&(sube>=-1)&vok,'base + rotura (sin vol)':(DH<=-20)&MI&verde2&(ws>mx13)&(sube>=-1)}
def sw(j,a,imp=10,s2=True,s3=True,st=None,dos=False):
    """a = semana de entrada (apertura). Sale en la apertura de la semana siguiente a la senal."""
    e=wo[a,j]*(1+SL);top=0;arriba=False
    for t in range(a,nw-1):
        x=ws[t,j]
        if np.isnan(x) or np.isnan(wo[t+1,j]): return t,(x if not np.isnan(x) else ws[t-1,j])
        top=max(top,x/e*100-100);roja=x<wo[t,j];fuera=False
        if s2 and top>=imp and roja: fuera=True
        if dos and top>=imp and roja and ws[t-1,j]<wo[t-1,j]: fuera=True
        if s3 and arriba and x<ma30[t,j]: fuera=True
        if s3 and not arriba and t-a>=8 and x<ma30[t,j]: fuera=True
        if st and x<=e*(1-st/100): fuera=True
        arriba=arriba or x>ma30[t,j]
        if fuera: return t+1,wo[t+1,j]*(1-SL)
    return nw-1,ws[nw-1,j]
REG={'S2 (1a roja tras +10%) y S3':{},'S2 tras +20% y S3':dict(imp=20),'S2, S3 y stop 10%':dict(st=10),'solo S3 (MA30)':dict(s2=False),'solo S2':dict(s3=False)}
TAX=.21
def cart(ent,kw,seed=None,tax=False,seco=True,memo=None):
    rng=np.random.default_rng(seed or 0);cash=1.;pos=[];eq=[];m=0;iv=0;gan=0.;G=[]
    for t in range(w0,nw):
        for z in pos[:]:
            if z[3]==t:
                r=z[1]*z[4]*.999;cash+=r;gan+=r-z[2];G.append(z[4]/z[5]*100-100);pos.remove(z)
        val=cash+sum(z[1]*(ws[t-1,z[0]]) for z in pos)
        cs=[j for j in np.flatnonzero(ent[t-1]) if not np.isnan(wo[t,j]) and all(z[0]!=j for z in pos)]
        cs=list(rng.permutation(cs)) if seed is not None else sorted(cs,key=lambda j:DH[t-1,j])
        for j in cs:
            j=int(j)
            if len(pos)>=5: break
            if seco and any(SEC[z[0]]==SEC[j] for z in pos): continue
            if (t,j) not in memo: memo[t,j]=sw(j,t,**kw)
            te,pe=memo[t,j]
            if te<=t: continue
            w=min(val/5,cash);e=wo[t,j]*(1+SL)
            if w<=val*.02: continue
            cash-=w;pos.append([j,w*.999/e,w,te,pe,e]);m+=1
        v=sum(z[1]*ws[t,z[0]] for z in pos)
        if tax and (t==nw-1 or I[ult[t+1]].year!=I[ult[t]].year):
            if gan>0: cash-=gan*TAX;gan=0.       # perdidas: se arrastran
        eq.append(cash+v);iv+=v/(cash+v)
    return pd.Series(eq,index=I[ult[w0:]]),m,iv/len(eq)*100,G
TAB=[];yrs=(nw-w0)/52;an=lambda E:E.iloc[-1]**(1/yrs)*100-100;YY={}
for en,Ee in ENT.items():
    nue=Ee&~np.vstack([np.zeros((1,len(cols)),bool),Ee[:-1]])
    for rn,kw in REG.items():
        L=[]
        for a,j in zip(*np.nonzero(nue)):
            if a<w0-1 or a+1>=nw or np.isnan(wo[a+1,j]): continue
            te,pe=sw(j,a+1,**kw);e=wo[a+1,j]*(1+SL);fin=pri[te] if te<nw-1 else ult[te];L.append((pe/e*100-100,te-a-1,sp[fin]/spy.values[pri[a+1]]*100-100,I[ult[a]].year))
        x=np.array(L);memo={};C=[cart(Ee,kw,s,memo=memo) for s in range(25)];c0=cart(Ee,kw,None,memo=memo);ct=[cart(Ee,kw,s,True,memo=memo)[0] for s in range(25)]
        A=[an(q[0]) for q in C];YY[en,rn]=pd.DataFrame([q[0].groupby(q[0].index.year).last().pct_change()*100 for q in C]).median().round(0).to_dict()
        TAB.append(dict(ent=en,salida=rn,n=len(x),ac=(x[:,0]>0).mean()*100,media=x[:,0].mean(),mna=np.median(x[:,0]),vsSPY=(x[:,0]-x[:,2]).mean(),sem=x[:,1].mean(),anios=sum(x[x[:,3]==y,0].mean()>x[x[:,3]==y,2].mean() for y in set(x[:,3])),cart=np.median(A),p10=np.percentile(A,10),p90=np.percentile(A,90),mas_caida=an(c0[0]),neto=np.median([an(q) for q in ct]),caida=np.median([(q[0]/q[0].cummax()-1).min()*100 for q in C]),ops=np.median([q[1] for q in C])/yrs,inv=np.median([q[2] for q in C])))
T=pd.DataFrame(TAB);T.round(3).to_csv('analisis.csv',index=False);print('TABLA');print(T.round(1).to_string());print('SPY anual',(sp[-1]/sp[i0])**(1/yrs)*100-100)
for k,v in YY.items(): print(k,v)
