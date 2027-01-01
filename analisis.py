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

EX=('o','h','l','c','v','A','B','piv','lowpb','e10','e21','tt')
C={k:{} for k in('px','tend','adr','liq','imp','rs')+EX}
for s,x in V.items():
    x=x.copy();x.index=pd.DatetimeIndex(x.index).tz_localize(None).normalize();x=x[~x.index.duplicated()]
    g=em.puertas(x);o,h,l,c,v=(x[k] for k in('Open','High','Low','Close','Volume'))
    e10,e21=c.ewm(span=10,adjust=False).mean(),c.ewm(span=21,adjust=False).mean()
    h13=h.rolling(65).max();r1=h.rolling(10).max()/l.rolling(10).min()-1;r0=r1.shift(10);dry=v.rolling(10).mean()<v.shift(10).rolling(20).mean()
    g['o'],g['h'],g['l'],g['c'],g['v'],g['e10'],g['e21'],g['piv']=o,h,l,c,v,e10,e21,h13
    g['A']=g['tend']&(c>=.85*h13)&(r0>0)&(r1<r0)&dry
    h20=(h>=h.rolling(20).max()).astype(float).rolling(15).max()>0
    tc=((l<=e10*1.01).astype(float).rolling(3).max()>0)|((l<=e21*1.01).astype(float).rolling(3).max()>0)
    g['B']=g['tend']&h20&tc&((c>e21*.99).astype(float).rolling(10).min()>0)&dry
    g['lowpb']=l.rolling(5).min();g['tt']=g['tend'];g['v10']=v.rolling(10).mean().shift(1)
    g=g.reindex(I)
    for k in C: C[k][s]=g[k]
    C.setdefault('v10',{})[s]=g['v10']
M={k:pd.DataFrame(v,index=I)[miem.columns] for k,v in C.items()}
RS=M['rs'].where(miem).rank(axis=1,pct=True)*100
OK=(M['tend'].eq(True)&(RS>=80)&(M['adr']>=3.5)&(M['liq']>=20e6)&(M['imp']>=30)&miem).values
a={k:M[k].values.astype(float) for k in('o','h','l','c','v','v10','piv','lowpb','e10','e21','adr')};A=M['A'].eq(True).values;Bs=M['B'].eq(True).values
rsv=RS.values;n=len(I);i0=I.searchsorted(pd.Timestamp('2016-01-01'));sp=spy.values;cols=list(miem.columns);SL=.001
spo=sp
# resultados empresariales (mejor esfuerzo)
E={};act=[j for j in range(len(cols)) if (OK[i0:,j]&(A|Bs)[i0:,j]).any()];print('valores con setup',len(act))
for j in act:
    try:
        d=yf.Ticker(cols[j]).get_earnings_dates(limit=60)
        if d is not None and len(d): E[j]=np.sort(pd.DatetimeIndex(d.index).tz_localize(None).normalize().values)
    except Exception as ex:
        if len(E)<1 and j==act[0]: print('earnings',ex)
print('con fechas de resultados',len(E),'primera mediana',np.median([x[0].astype('datetime64[Y]').astype(int)+1970 for x in E.values()]) if E else None)
def dias_res(i,j):
    if j not in E: return np.nan
    e=E[j];k=np.searchsorted(e,np.datetime64(I[i]))
    if k>=len(e) or e[0]>np.datetime64(I[i]): return np.nan
    return (e[k]-np.datetime64(I[i]))/np.timedelta64(1,'D')
def opera(j,i,tipo,parc=True,ma='e21',cap=.07):
    """i = dia de la senal (cierre). Devuelve operacion o None."""
    k=i+1
    if k>=n or np.isnan(a['o'][k,j]): return None
    o,h,l,c=a['o'],a['h'],a['l'],a['c']
    if tipo=='A': niv=a['piv'][i,j]*1.0002
    elif tipo=='B': niv=h[i,j]*1.0002
    else: niv=None
    if niv is None: ent=o[k,j]*(1+SL);stop=ent*(1-cap)
    else:
        if h[k,j]<niv: return None
        ent=max(o[k,j],niv)*(1+SL);stop=max(l[k,j] if tipo=='A' else min(a['lowpb'][i,j],l[k,j]),ent*(1-cap))
    if stop>=ent: stop=ent*.995
    R=(ent-stop)/ent;obj=ent*(1+2*R);med=None;piv=a['piv'][i,j] if tipo=='A' else None;ini=stop
    t=k
    while True:
        px=None;mot=None
        if t>k:
            if l[t,j]<=stop: px=min(o[t,j],stop)*(1-SL);mot='stop'
        if px is None:
            if parc and med is None and t>k and h[t,j]>=obj: med=(t,max(o[t,j],obj))
            if tipo=='A' and t-k<2 and c[t,j]<piv: px=c[t,j]*(1-SL);mot='fallo'
            elif c[t,j]<a[ma][t,j]: px=c[t,j]*(1-SL);mot='media'
        if px is None and (t+1>=n or np.isnan(c[t+1,j])): px=c[t,j];mot='abierta' if t+1>=n else 'sin datos'
        if px is not None: break
        t+=1
    r=(px/ent-1) if med is None else .5*(px/ent-1)+.5*(med[1]/ent-1)
    return dict(sym=cols[j],j=j,tipo=tipo,sen=I[i].date(),k=k,t=t,ent=I[k].date(),sal=I[t].date(),pe=ent,stop=ini,R=R*100,r=r*100,rR=r/R,ps=px,pt=med[0] if med else -1,pp=med[1] if med else np.nan,mot=mot,ses=t-k,
      rs=rsv[i,j],adr=a['adr'][i,j],volok=int(a['v'][k,j]>a['v10'][k,j]),fuerte=int(c[k,j]>=(h[k,j]+l[k,j])/2),earn=dias_res(i,j),sec=sec.get(cols[j],'?'),spy=(sp[t]/sp[k-1]-1)*100)
def corre(tipo,**kw):
    Q=[];S=OK&(A if tipo=='A' else Bs if tipo=='B' else True)
    for j in range(len(cols)):
        idx=np.flatnonzero(S[:,j]);idx=idx[idx>=i0-1];lib=0;hist=[]
        for i in idx:
            if i<lib: continue
            if tipo=='C' and i>0 and OK[i-1,j]: continue   # control: solo el dia que entra en el embudo
            q=opera(j,i,tipo,**kw)
            if q is None: continue
            q['num']=1+sum(1 for z in hist if i-z<=120);hist.append(i);lib=q['t'];Q.append(q)
    return pd.DataFrame(Q)
base={x:corre(x) for x in 'ABC'}
T=pd.concat(base.values());T.round(4).to_csv('analisis.csv',index=False)
var=[]
for nom,kw in(('mitad 2R + EMA21',{}),('mitad 2R + EMA10',dict(ma='e10')),('sin parcial + EMA21',dict(parc=False)),('sin parcial + EMA10',dict(parc=False,ma='e10')),('stop max 5% + EMA21',dict(cap=.05))):
    for x in 'ABC':
        d=base[x] if not kw else corre(x,**kw);d=d.assign(y=[z.year for z in d.ent])
        var.append(dict(var=nom,tipo=x,n=len(d),ac=(d.r>0).mean(),r=d.r.mean(),mna=d.r.median(),R=d.rR.mean(),spy=d.spy.mean(),pf=d.r[d.r>0].sum()/-d.r[d.r<0].sum(),an=int((d.groupby('y').r.mean()>0).sum())))
print(pd.DataFrame(var).round(3).to_string())
def cartera(D,riesgo=.01,mx=5,tope=.25,coste=.002):
    D=D.sort_values(['k','rs'],ascending=[True,False]);by={k:g for k,g in D.groupby('k')};cash=1.;pos=[];eq=[];num=0
    for t in range(i0,n):
        val=cash+sum(p['u']*a['c'][t-1,p['j']] for p in pos)
        for _,q in (by[t].iterrows() if t in by else ()):
            if len(pos)>=mx or any(p['j']==q.j for p in pos): continue
            w=min(tope,riesgo/(q.R/100),max(cash,0)/val)
            if w<.03: continue
            cash-=w*val*(1+coste/2);pos.append(dict(j=q.j,u=w*val/q.pe,q=q,m=False));num+=1
        for p in pos[:]:
            q=p['q']
            if q.pt==t and not p['m']: cash+=p['u']/2*q.pp*(1-coste/2);p['u']/=2;p['m']=True
            if q.t==t: cash+=p['u']*q.ps*(1-coste/2);pos.remove(p)
        eq.append(cash+sum(p['u']*a['c'][t,p['j']] for p in pos))
    return pd.Series(eq,index=I[i0:]),num
EQ={'SPY':spy.iloc[i0:]/spy.iloc[i0]}
for nom,D in(('A',base['A']),('B',base['B'][base['B'].num<=2]),('A+B',pd.concat([base['A'],base['B'][base['B'].num<=2]])),('control',base['C'])):
    e,m=cartera(D);EQ[nom]=e;print(nom,'ops',m)
EQ=pd.DataFrame(EQ);EQ.round(5).to_csv('analisis_eq.csv');an=len(EQ)/252
print(pd.DataFrame({k:dict(total=(v.iloc[-1]-1)*100,anual=(v.iloc[-1]**(1/an)-1)*100,caida=((v/v.cummax()-1).min())*100) for k,v in EQ.items()}).round(1).to_string())
print((EQ.groupby(EQ.index.year).last().pct_change().fillna(EQ.groupby(EQ.index.year).last().iloc[:1]-1)*100).round(0).to_string())
for _,q in base['A'].sample(3,random_state=1).iterrows():
    print(q.to_dict());k,t,j=q.k,q.t,q.j
    print(pd.DataFrame({z:a[z][k-2:min(t+2,k+12),j] for z in('o','h','l','c','piv','e21','v','v10')},index=I[k-2:min(t+2,k+12)]).round(2).to_string())
