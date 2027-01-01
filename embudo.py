#!/usr/bin/env python3
"""
DeepView · Registro diario del embudo especulativo
==================================================
Aplica cada día las puertas del Swing Scanner y guarda en embudo.js qué empresas
entran, con qué RS, cuánto tiempo pasan dentro, cuánto suben y cuándo salen.
index.html lo enseña en la pestaña "Embudo".

  - Entrada: cierre del primer día que pasa todas las puertas.
  - Salida:  cierre del 5.º día seguido sin pasarlas (FUERA_MAX).
  - Si un día no se ejecuta, el siguiente recupera las sesiones que falten.
  - La primera vez reconstruye lo que permitan 2 años de precios y lo marca rec=1
    (se hace con los componentes de hoy, así que faltan los excluidos de los índices).

Lo ya registrado no se recalcula: fecha, RS y motivo quedan como se apuntaron.
No compra ni recomienda nada.

  python embudo.py            # actualiza embudo.js
  python embudo.py --ver      # calcula y resume sin guardar
"""

import argparse, datetime as dt, json, os, sys, time
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

import build_feed as bf

# --- PUERTAS (las mismas que fetcher_swing.py) ---
RS_MIN, ADR_MIN, LIQ_MIN, IMPULSO_MIN = 80, 3.5, 20e6, 30.0
FUERA_MAX = 5              # sesiones seguidas fuera para dar la salida
SALIDA = "embudo.js"
PREFIJO = "window.DEEPVIEW_EMBUDO = "
MIN_VALORES = 400          # con menos valores descargados no se guarda nada
NY = ZoneInfo("America/New_York")


def universo():
    """S&P 500, Nasdaq-100, IBEX y Alemania, como el scanner. GOOG sobra: ya está GOOGL."""
    u = bf.build_universe(use_wiki=True)
    return [x for x in u if x["sym"] != "GOOG" and (x["idx"] != "EU" or x["sym"].endswith(".DE"))]


def descargar(syms):
    import yfinance as yf
    velas, todos = {}, syms + [bf.BENCHMARK["symbol"]]
    for i in range(0, len(todos), bf.CHUNK):
        lote, df = todos[i:i + bf.CHUNK], None
        for intento in range(3):
            try:
                df = yf.download(lote, period="2y", interval="1d", auto_adjust=True,
                                 group_by="ticker", threads=True, progress=False)
                if df is not None and not df.empty:
                    break
            except Exception as e:
                print(f"    reintento {intento + 1}: {e}")
            time.sleep(2)
        if df is None or df.empty:
            continue
        for s in lote:
            try:
                x = df[s][["High", "Low", "Close", "Volume"]].dropna(subset=["Close"])
                if len(x) >= 60:
                    velas[s] = x
            except Exception:
                continue
        time.sleep(1)
    return velas


def puertas(x):
    """Las puertas de un valor en todas sus sesiones, con las fórmulas de compute_metrics()."""
    c, h, l, v = x["Close"], x["High"], x["Low"], x["Volume"]
    m50, m150, m200 = (c.rolling(n).mean() for n in (50, 150, 200))
    r = lambda n: c / c.shift(n - 1) - 1
    return pd.DataFrame({
        "px": c,
        "tend": (c > m50) & (m50 > m150) & (m150 > m200) & (m200 > m200.shift(21))
                & (c >= 1.30 * l.rolling(252, min_periods=220).min())
                & (c >= 0.75 * h.rolling(252, min_periods=220).max()),
        "adr": (h / l - 1).rolling(20).mean() * 100,
        "liq": (c * v).rolling(20).mean(),
        "imp": (c / c.rolling(40).min() - 1).rolling(252, min_periods=220).max() * 100,
        "rs": 0.4 * r(63) + 0.2 * r(126) + 0.2 * r(189) + 0.2 * r(252),
    })


def matrices(velas, ahora=None):
    """Una tabla por puerta (sesiones x valores), solo con sesiones de Wall Street ya cerradas."""
    ref = velas[bf.BENCHMARK["symbol"]]["Close"]
    dias = pd.DatetimeIndex(ref.index).tz_localize(None).normalize()
    ahora = (ahora or dt.datetime.now(dt.timezone.utc)).astimezone(NY)
    tope = pd.Timestamp(ahora.date())
    dias = dias[dias <= tope] if ahora.time() >= dt.time(16, 20) else dias[dias < tope]
    campos = {k: {} for k in ("px", "tend", "adr", "liq", "imp", "rs")}
    for s, x in velas.items():
        if s == bf.BENCHMARK["symbol"]:
            continue
        x = x.copy()
        x.index = pd.DatetimeIndex(x.index).tz_localize(None).normalize()
        g = puertas(x).reindex(dias, method="ffill", tolerance=pd.Timedelta(days=6))
        for k in campos:
            campos[k][s] = g[k]
    M = {k: pd.DataFrame(v, index=dias) for k, v in campos.items()}
    M["tend"] = M["tend"].eq(True)
    M["rs"] = M["rs"].rank(axis=1, pct=True) * 100
    M["ref"] = pd.Series(ref.to_numpy()[:len(ref)], index=pd.DatetimeIndex(ref.index).tz_localize(None).normalize()).reindex(dias)
    M["ok"] = M["tend"] & (M["rs"] >= RS_MIN) & (M["adr"] >= ADR_MIN) & (M["liq"] >= LIQ_MIN) & (M["imp"] >= IMPULSO_MIN)
    return M


def motivo(M, d, s):
    """Qué puertas falla hoy."""
    f = [n for n, mal in (("Tendencia", not M["tend"].at[d, s]), (f"RS < {RS_MIN}", not M["rs"].at[d, s] >= RS_MIN),
                          ("ADR bajo", not M["adr"].at[d, s] >= ADR_MIN), ("Liquidez", not M["liq"].at[d, s] >= LIQ_MIN),
                          ("Impulso", not M["imp"].at[d, s] >= IMPULSO_MIN)) if mal]
    return ", ".join(f)


def medir(op, M, hasta):
    """Recalcula los resultados con la serie de hoy, para que splits y dividendos no los falseen."""
    s, e = op["sym"], pd.Timestamp(op["ent"])
    if s not in M["px"] or e not in M["px"].index:
        return
    p = M["px"][s].loc[e:hasta].dropna()
    b = M["ref"].loc[e:hasta].dropna()
    if p.empty:
        return
    op["ses"] = int(len(M["px"].loc[e:hasta]) - 1)
    op["r"] = round(float(p.iloc[-1] / p.iloc[0] - 1) * 100, 2)
    op["max"] = round(float(p.max() / p.iloc[0] - 1) * 100, 2)
    op["min"] = round(float(p.min() / p.iloc[0] - 1) * 100, 2)
    op["acwi"] = round(float(b.iloc[-1] / b.iloc[0] - 1) * 100, 2) if len(b) else None
    op["px"] = round(float(p.iloc[-1]), 2)


def actualizar(reg, M, info):
    """Procesa en orden las sesiones que aún no están en el registro."""
    dias = M["ok"].index
    nuevo = not reg.get("sesion")
    if nuevo:
        # primer día con RS a 12 meses para casi todo el universo
        validos = M["rs"].notna().sum(axis=1) >= 0.8 * M["rs"].shape[1]
        if not validos.any():
            sys.exit("No hay precios suficientes para empezar el registro.")
        pend = dias[dias >= validos.idxmax()]
        reg.update({"inicio": str(pend[0].date()), "envivo": str(pend[-1].date()), "ops": []})
    else:
        pend = dias[dias > pd.Timestamp(reg["sesion"])]
        if len(pend) and dias[0] > pd.Timestamp(reg["sesion"]):
            print("[AVISO] Hay un hueco sin precios entre la última sesión guardada y hoy.")
    dentro = {o["sym"]: o for o in reg["ops"] if not o.get("sal")}
    for d in pend:
        rec = nuevo and d != pend[-1]
        for s in list(dentro):
            o = dentro[s]
            if s not in M["ok"]:            # sin datos: o ha salido del índice o falló la descarga
                o["sindatos"] = o.get("sindatos", 0) + 1
                if o["sindatos"] >= FUERA_MAX:
                    o.update({"sal": str(d.date()), "mot": "Sin datos"})
                    o.pop("fuera", None); dentro.pop(s)
                continue
            o.pop("sindatos", None)
            if M["ok"].at[d, s]:
                o["fuera"] = 0; o.pop("mot", None)
                o["rsmax"] = max(o["rsmax"], int(round(M["rs"].at[d, s])))
            else:
                if not o["fuera"]:
                    o["mot"] = motivo(M, d, s)
                o["fuera"] += 1
                if o["fuera"] >= FUERA_MAX:
                    o["sal"] = str(d.date()); o.pop("fuera"); dentro.pop(s)
                    medir(o, M, d)
        hoy = M["ok"].loc[d]
        for s in hoy.index[hoy]:
            if s in dentro or any(o["sym"] == s and o.get("sal") == str(d.date()) for o in reg["ops"][-80:]):
                continue
            u, rs = info[s], int(round(M["rs"].at[d, s]))
            o = {"sym": s, "t": u["t"], "n": u["n"], "sec": u["sec"], "ent": str(d.date()), "rs": rs, "rsmax": rs,
                 "adr": round(float(M["adr"].at[d, s]), 1), "pe": round(float(M["px"].at[d, s]), 2), "fuera": 0}
            if nuevo and d == pend[0]:
                o["previa"] = 1             # ya estaba dentro al empezar: la entrada real es anterior
            if rec:
                o["rec"] = 1
            reg["ops"].append(o); dentro[s] = o
        reg["sesion"] = str(d.date())
    for o in dentro.values():
        medir(o, M, dias[-1])
        if o["sym"] in M["rs"] and pd.notna(M["rs"].at[dias[-1], o["sym"]]):
            o["rshoy"] = int(round(M["rs"].at[dias[-1], o["sym"]]))
    reg["dentro"] = len(dentro)
    return len(pend)


def resultados(reg):
    """Días hasta los próximos resultados de las que están dentro (si Yahoo los da)."""
    import yfinance as yf
    hoy = dt.datetime.now(NY).date()
    for o in reg["ops"]:
        o.pop("earn", None)
        if o.get("sal"):
            continue
        try:
            f = [x for x in (yf.Ticker(o["sym"]).calendar or {}).get("Earnings Date", []) if x and x >= hoy]
            if f:
                o["earn"] = str(min(f))
        except Exception:
            continue


def leer(ruta):
    if not os.path.exists(ruta):
        return {}
    t = open(ruta, encoding="utf-8").read()
    return json.loads(t[t.index("{"):t.rindex("}") + 1])   # si está roto, mejor fallar que empezar de cero


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--ver", action="store_true")
    a = ap.parse_args()
    reg, uni = leer(SALIDA), universo()
    info = {u["sym"]: u for u in uni}
    # las que siguen dentro se vigilan aunque hayan salido del índice
    for o in reg.get("ops", []):
        if not o.get("sal") and o["sym"] not in info:
            info[o["sym"]] = {k: o[k] for k in ("sym", "t", "n", "sec")}
    velas = descargar(list(info))
    if bf.BENCHMARK["symbol"] not in velas or len(velas) < MIN_VALORES:
        sys.exit(f"Descarga incompleta ({len(velas)} valores): no toco el registro.")
    n = actualizar(reg, matrices(velas), info)
    print(f"{n} sesiones nuevas · última {reg['sesion']} · {reg['dentro']} dentro · {len(reg['ops'])} entradas registradas")
    if a.ver or not n:
        return
    resultados(reg)
    reg["generado"] = dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")
    with open(SALIDA + ".tmp", "w", encoding="utf-8") as f:
        f.write(PREFIJO + json.dumps(reg, ensure_ascii=False, separators=(",", ":")) + ";\n")
    os.replace(SALIDA + ".tmp", SALIDA)


if __name__ == "__main__":
    main()
