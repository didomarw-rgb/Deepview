#!/usr/bin/env python3
"""
DeepView · Aviso diario por Telegram
====================================
Lee feed.json (recién generado por build_feed.py), aplica "Giro temprano" y manda
un mensaje con lo que ha cambiado. Un solo aviso por sesión, con Wall Street cerrado.

No compra ni recomienda nada: solo dice qué mirar.

  python alertas.py             # envía si hay una sesión cerrada sin avisar
  python alertas.py --ver       # enseña el mensaje sin enviarlo ni guardar nada
  python alertas.py --forzar    # envía aunque ya se hubiera avisado
"""

import argparse, datetime as dt, html, json, os, sys, urllib.request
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


def mensaje(a, sesion):
    e = html.escape
    fecha = dt.date.fromisoformat(sesion).strftime("%d/%m/%Y")
    m = [f"<b>DeepView · cierre del {fecha}</b>",
         f"Giro temprano: <b>{a['total']}</b> (sesión anterior: {a['total_ayer']})", ""]
    if a["nuevas"]:
        m.append(f"<b>Nuevas ({len(a['nuevas'])})</b>")
        for x in a["nuevas"][:MAX_NUEVAS]:
            m.append(f"• <b>{e(x['t'])}</b> {e(x['n'])} · {e(x['sec'])}")
            datos = f"   a {x['px']:g} · {x['caida']:.0f}% desde máx. · +{x['subida']:.0f}% desde mín."
            if x["subida"] > YA_EXTENDIDA:
                datos += " ⚠️ ya ha subido mucho"
            m.append(datos)
            if x["beneficio"] is None:
                m.append("   sin datos de beneficios")
            else:
                v = f" · ventas {x['ventas']:+.0f}%" if x["ventas"] is not None else ""
                m.append(f"   {'gana dinero' if x['beneficio'] else '⚠️ pierde dinero'}{v}")
        resto = a["nuevas"][MAX_NUEVAS:]
        if resto:
            m.append("Otras: " + e(", ".join(x["t"] for x in resto)))
    else:
        m.append("Ninguna nueva.")
    if a["salen"]:
        extra = f" y {len(a['salen']) - 12} más" if len(a["salen"]) > 12 else ""
        m += ["", "Salen: " + e(", ".join(a["salen"][:12])) + extra]
    if a["ndx"] < 90 or a["universo"] < 550:
        m += ["", f"⚠️ <b>Faltan datos</b>: {a['universo']} valores, {a['ndx']} del Nasdaq."]
    m += ["", "Comprueba la fecha de resultados antes de comprar.", f'<a href="{WEB}">Abrir DeepView</a>']
    return "\n".join(m)


def sesion_cerrada(feed):
    """Fecha de la última sesión si los datos se bajaron con Wall Street ya cerrado."""
    sesion, generado = feed.get("lastSession"), feed.get("generatedUtc")
    if not sesion or not generado:
        return None
    ny = dt.datetime.fromisoformat(generado).astimezone(ZoneInfo("America/New_York"))
    cierre = dt.datetime.combine(dt.date.fromisoformat(sesion), dt.time(16, 20), ZoneInfo("America/New_York"))
    return sesion if ny >= cierre else None


def enviar(texto):
    token, chat = os.environ.get("TELEGRAM_TOKEN"), os.environ.get("TELEGRAM_CHAT_ID")
    if not token or not chat:
        print("[AVISO] Faltan los secretos TELEGRAM_TOKEN y TELEGRAM_CHAT_ID; no envío nada.")
        return False
    hora = dt.datetime.now(ZoneInfo("Europe/Madrid")).hour
    datos = {"chat_id": chat, "text": texto, "parse_mode": "HTML", "disable_web_page_preview": True,
             "disable_notification": hora >= 22 or hora < 7}   # de noche llega sin sonido
    req = urllib.request.Request(f"https://api.telegram.org/bot{token}/sendMessage",
                                 json.dumps(datos).encode(), {"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return bool(json.load(r).get("ok"))
    except Exception as ex:
        # nunca se imprime la dirección: lleva la clave dentro
        print(f"[ERROR] Telegram no aceptó el mensaje: {type(ex).__name__} {getattr(ex, 'code', '')}")
        return False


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
    print(texto)
    if a.ver:
        return
    ok = enviar(texto)
    if sesion_cerrada(feed):     # una prueba a media sesión no se guarda
        hist[sesion] = {"enviado": ok or hist.get(sesion, {}).get("enviado", False), "total": r["total"],
                        "nuevas": {x["sym"]: x["px"] for x in r["nuevas"]}, "lista": r["precios"]}
        with open(HISTORIAL, "w", encoding="utf-8") as f:
            json.dump(hist, f, ensure_ascii=False, separators=(",", ":"), sort_keys=True)


if __name__ == "__main__":
    main()
