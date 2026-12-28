#!/usr/bin/env python3
"""
DeepView · Aviso diario por correo
==================================
Lee feed.json (recién generado por build_feed.py), aplica "Giro temprano" y manda
un aviso con lo que ha cambiado. Un solo aviso por sesión, con Wall Street cerrado.
Publica una "issue" en el repositorio que menciona a AVISAR_A, y GitHub se la envía
por correo. No usa contraseñas. OJO: las issues son públicas.

No compra ni recomienda nada: solo dice qué mirar.

  python alertas.py             # envía si hay una sesión cerrada sin avisar
  python alertas.py --ver       # enseña el mensaje sin enviarlo ni guardar nada
  python alertas.py --forzar    # envía aunque ya se hubiera avisado
"""

import argparse, datetime as dt, json, os, subprocess, sys
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

# --- AJUSTES ---
MAX_NUEVAS = 5          # valores nuevos por aviso
YA_EXTENDIDA = 20.0     # % de subida desde mínimos (63 sesiones) para marcarla
DIAS_FUERA = 5          # sesiones fuera de la lista para volver a ser "nueva"
CAIDA_MIN = -25.0       # % desde máximos de 52 semanas
REBOTE_MIN = 5.0        # % desde mínimos de 52 semanas
HISTORIAL = "historial_avisos.json"
AVISAR_A = "didomarw-rgb"   # usuario de GitHub que recibe el correo
WEB = "https://didomarw-rgb.github.io/Deepview/"


def matriz_precios(feed):
    filas = [r for r in feed["rows"] if r.get("prices")]
    largo = max(len(r["prices"]) for r in filas)
    return pd.DataFrame({r["sym"]: r["prices"] for r in filas if len(r["prices"]) == largo})


def giro_temprano(P):
    """Misma regla que giroTemprano() en index.html: si cambias una, cambia la otra."""
    puesto = lambda k: (P.pct_change(k, fill_method=None).rank(axis=1, pct=True) * 98 + 1).round()
    sma20 = P.rolling(20).mean()
    return ((P / P.rolling(252).max() - 1) * 100 <= CAIDA_MIN) \
        & ((P / P.rolling(252).min() - 1) * 100 >= REBOTE_MIN) \
        & (puesto(21) > puesto(126)) & (P > sma20) & (sma20 > sma20.shift(3))


def analizar(feed, fund):
    P = matriz_precios(feed)
    G = giro_temprano(P)
    hoy, antes = G.iloc[-1], G.iloc[-1 - DIAS_FUERA:-1].any()
    info = {r["sym"]: r for r in feed["rows"]}
    subida = (P.iloc[-1] / P.iloc[-63:].min() - 1) * 100

    def ficha(s):
        f = fund.get(s) or {}
        return {"sym": s, "t": info[s]["t"], "n": info[s]["n"], "sec": info[s]["sec"], "px": info[s]["px"],
                "caida": info[s]["pctFromHigh"], "subida": round(float(subida[s]), 1),
                "beneficio": f.get("profit"), "ventas": f.get("sales")}

    nuevas = [ficha(s) for s in P.columns if hoy[s] and not antes[s]]
    # primero las que no se han escapado, luego las que ganan dinero, luego las que menos han subido
    nuevas.sort(key=lambda x: (x["subida"] > YA_EXTENDIDA, x["beneficio"] is not True, x["subida"]))
    ayer = G.iloc[-2]
    return {"total": int(hoy.sum()), "total_ayer": int(ayer.sum()), "nuevas": nuevas,
            "salen": [info[s]["t"] for s in P.columns if ayer[s] and not hoy[s]],
            "lista": [s for s in P.columns if hoy[s]], "precios": {s: info[s]["px"] for s in P.columns if hoy[s]},
            "ndx": sum(r["idx"] == "NDX" for r in feed["rows"]), "universo": len(feed["rows"])}


def limpio(t):
    """Texto de fuera (nombres de empresa) sin caracteres que formen menciones o enlaces."""
    return "".join(c for c in str(t) if c not in "@#<>[]`*_|").strip()


def titulo(a, sesion):
    dia = dt.date.fromisoformat(sesion).strftime("%d/%m")
    n = len(a["nuevas"])
    que = "ninguna nueva" if not n else f"{n} nueva{'s' if n > 1 else ''}: " + ", ".join(limpio(x["t"]) for x in a["nuevas"][:MAX_NUEVAS])
    return f"DeepView {dia} · {que}"


def mensaje(a, sesion):
    fecha = dt.date.fromisoformat(sesion).strftime("%d/%m/%Y")
    m = [f"**Cierre del {fecha}** · En giro temprano hay **{a['total']}** (sesión anterior: {a['total_ayer']}).", ""]
    if a["nuevas"]:
        m += ["### Nuevas", ""]
        for x in a["nuevas"][:MAX_NUEVAS]:
            sube = f"+{x['subida']:.0f}% desde mínimos" + (" ⚠️ ya ha subido mucho" if x["subida"] > YA_EXTENDIDA else "")
            if x["beneficio"] is None:
                neg = "sin datos de beneficios"
            else:
                neg = ("gana dinero" if x["beneficio"] else "⚠️ pierde dinero") + (f", ventas {x['ventas']:+.0f}%" if x["ventas"] is not None else "")
            m.append(f"- **{limpio(x['t'])}** · {limpio(x['n'])} ({limpio(x['sec'])})<br>Precio {x['px']:g} · {x['caida']:.0f}% desde máximos · {sube}<br>{neg}")
        resto = a["nuevas"][MAX_NUEVAS:]
        if resto:
            m += ["", "Otras nuevas: " + ", ".join(limpio(x["t"]) for x in resto)]
    else:
        m.append("Hoy no hay ninguna nueva.")
    if a["salen"]:
        extra = f" y {len(a['salen']) - 12} más" if len(a["salen"]) > 12 else ""
        m += ["", "### Salen de la lista", "", ", ".join(limpio(t) for t in a["salen"][:12]) + extra]
    if a["ndx"] < 90 or a["universo"] < 550:
        m += ["", f"⚠️ **Faltan datos:** {a['universo']} valores, {a['ndx']} del Nasdaq."]
    m += ["", f"[Abrir DeepView]({WEB})", "", "Es una lista para mirar, no una orden de compra. Comprueba la fecha de resultados.",
          "", f"@{AVISAR_A}"]
    return "\n".join(m)


def sesion_cerrada(feed):
    """Fecha de la última sesión si los datos se bajaron con Wall Street ya cerrado."""
    sesion, generado = feed.get("lastSession"), feed.get("generatedUtc")
    if not sesion or not generado:
        return None
    ny = dt.datetime.fromisoformat(generado).astimezone(ZoneInfo("America/New_York"))
    cierre = dt.datetime.combine(dt.date.fromisoformat(sesion), dt.time(16, 20), ZoneInfo("America/New_York"))
    return sesion if ny >= cierre else None


def enviar(asunto, texto):
    if not os.environ.get("GH_TOKEN"):
        print("[AVISO] Falta GH_TOKEN; no envío nada.")
        return False
    r = subprocess.run(["gh", "issue", "create", "--title", asunto, "--body-file", "-"],
                       input=texto, text=True, capture_output=True)
    print(r.stdout.strip() or r.stderr.strip()[:300])
    return r.returncode == 0


def leer(ruta, defecto):
    try:
        with open(ruta, encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        return defecto


def leer_fund():
    try:
        t = open("fundamentals.js", encoding="utf-8").read()
        return json.loads(t[t.index("{"):t.rindex("}") + 1]).get("rows", {})
    except (FileNotFoundError, ValueError):
        return {}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--ver", action="store_true")
    ap.add_argument("--forzar", action="store_true")
    a = ap.parse_args()

    feed = leer("feed.json", None)
    if not feed:
        sys.exit("No encuentro feed.json; ejecuta antes build_feed.py.")
    sesion = sesion_cerrada(feed)
    if a.ver or a.forzar:
        sesion = sesion or feed.get("lastSession") or feed["generatedAt"]
    if not sesion:
        print("Wall Street sigue abierto (o faltan fechas): hoy todavía no toca aviso.")
        return
    hist = leer(HISTORIAL, {})
    if hist.get(sesion, {}).get("enviado") and not (a.forzar or a.ver):
        print(f"La sesión {sesion} ya se avisó.")
        return

    r = analizar(feed, leer_fund())
    texto = mensaje(r, sesion)
    asunto = titulo(r, sesion)
    if a.forzar:
        asunto = "[Prueba] " + asunto
    print(asunto + "\n\n" + texto)
    if a.ver:
        return
    ok = enviar(asunto, texto)
    if sesion_cerrada(feed):     # una prueba a media sesión no se guarda
        hist[sesion] = {"enviado": ok or hist.get(sesion, {}).get("enviado", False), "total": r["total"],
                        "nuevas": {x["sym"]: x["px"] for x in r["nuevas"]}, "lista": r["precios"]}
        with open(HISTORIAL, "w", encoding="utf-8") as f:
            json.dump(hist, f, ensure_ascii=False, separators=(",", ":"), sort_keys=True)
    if not ok:
        sys.exit("El aviso no se ha podido publicar.")


if __name__ == "__main__":
    main()
