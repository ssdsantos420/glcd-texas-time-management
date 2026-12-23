"""app.py — Streamlit: panel de merchandising (Admin + Merchandiser)."""
from __future__ import annotations

import hashlib
import html as _html
import json
import os
import time
from datetime import datetime, timedelta

from fechas import ATAJOS, calcular_rango

import pandas as pd
import streamlit as st

import database as db
import expediente
import imagenes
import importar_rutas
from pdf_report import (generar_reporte_dia, generar_reporte_periodo,
                        resumen_periodo, generar_reporte_creditos,
                        creditos_a_csv)

def _icono_de_pagina():
    """Ícono propio si existe el archivo; si no, el emoji de siempre.

    Nunca debe tumbar el arranque: si el archivo falta o no se puede leer,
    la app tiene que abrir igual.
    """
    try:
        from pathlib import Path as _P
        from PIL import Image as _Img
        ruta = _P(__file__).resolve().with_name("static") / "icon-192.png"
        if ruta.exists():
            return _Img.open(ruta)
    except Exception:
        pass
    return "🏪"


st.set_page_config(page_title="GLCD TEXAS TIME MANAGEMENT",
                   page_icon=_icono_de_pagina(), layout="wide")

# Lo que convierte la web en una app instalable en el teléfono: el manifiesto
# le dice al navegador el nombre, el ícono y que abra sin barra de direcciones.
# Streamlit sirve los archivos de la carpeta static en /app/static/.
PWA_ETIQUETAS = """
<link rel="manifest" href="app/static/manifest.json">
<link rel="apple-touch-icon" href="app/static/apple-touch-icon.png">
<meta name="theme-color" content="#0D47A1">
<meta name="apple-mobile-web-app-capable" content="yes">
<meta name="apple-mobile-web-app-status-bar-style" content="default">
<meta name="apple-mobile-web-app-title" content="GLCD Texas">
<meta name="mobile-web-app-capable" content="yes">
"""
try:
    st.markdown(PWA_ETIQUETAS, unsafe_allow_html=True)
except Exception:
    pass

CSS_MOVIL = """
<style>
/* ============================================================
   GLCD TEXAS TIME MANAGEMENT — hoja de estilos de la interfaz
   ------------------------------------------------------------
   Bloque 1 de 2 · TEMA CLARO  (variable CSS_MOVIL de app.py)
   Versión serena: la misma identidad navy + cobre, con el cromo
   bajado y el fondo menos blanco para que no encandile. Una sola
   familia fría manda; el cobre aparece sólo como acento.
   Todos los tokens viven en :root.
   ============================================================ */
:root{
  --mt-fondo:#F1EEE8;
  --mt-superficie:#FBF9F6;
  --mt-superficie-2:#E9E4DB;
  --mt-superficie-3:#F5F1EA;
  --mt-texto:#22282B;
  --mt-texto-suave:#5A6469;
  --mt-titulo:#2C5570;
  --mt-navy:#2C5570;
  --mt-navy-fuerte:#20415A;
  --mt-navy-suave:#E4EBF0;
  --mt-cobre:#9A6238;
  --mt-cobre-texto:#7E4E2B;
  --mt-cobre-suave:#F2E7DC;
  --mt-btn:#2C5570;
  --mt-btn-hover:#20415A;
  --mt-borde:#DFD8CD;
  --mt-borde-fuerte:#C6BCAC;
  --mt-anillo:rgba(44,85,112,.32);
  --mt-sombra:0 1px 1px rgba(34,40,43,.03), 0 6px 18px rgba(34,40,43,.05);
  --mt-sombra-fuerte:0 1px 2px rgba(34,40,43,.05), 0 12px 30px rgba(34,40,43,.08);
  --mt-radio:12px;
  --mt-radio-sm:9px;
  --mt-ritmo:1;
  --mt-esp:calc(1rem * var(--mt-ritmo));
  --mt-ancho:1080px;
  --mt-dur:140ms;
  --mt-curva:cubic-bezier(.22,.68,.24,1);
  --mt-exito:#3F6B4E; --mt-exito-fondo:#E7EFE9; --mt-exito-borde:#C7DCCD;
  --mt-aviso:#7A5A1E; --mt-aviso-fondo:#F5EDDD; --mt-aviso-borde:#E2D2B2;
  --mt-error:#94413B; --mt-error-fondo:#F6E7E5; --mt-error-borde:#E5C8C4;
  --mt-info:#2C5570;  --mt-info-fondo:#E8EEF2;  --mt-info-borde:#C8D8E2;
}

html, body, [data-testid="stAppViewContainer"]{
  font-family:"Segoe UI","Segoe UI Variable Text",-apple-system,BlinkMacSystemFont,"Helvetica Neue",Arial,sans-serif;
  color:var(--mt-texto);
  line-height:1.6;
  -webkit-font-smoothing:antialiased;
  -moz-osx-font-smoothing:grayscale;
}
[data-testid="stAppViewContainer"]{background-color:var(--mt-fondo)}
::selection{background:rgba(44,85,112,.16);color:var(--mt-navy-fuerte)}

/* ---- franja superior: un hilo, no un degradado llamativo ---- */
[data-testid="stHeader"]{background-color:transparent}
[data-testid="stHeader"]::after{
  content:"";position:absolute;top:0;left:0;right:0;height:3px;
  background:linear-gradient(90deg,#2C5570 0%,#3E6B85 62%,#9A6238 100%);opacity:.9;
}
[data-testid="stDecoration"]{
  background:linear-gradient(90deg,#2C5570 0%,#3E6B85 62%,#9A6238 100%);height:3px;opacity:.9;
}
[data-testid="stToolbar"]{background:transparent}

/* ---- tipografía: peso medio, nada grita ---- */
h1,h2,h3,h4{color:var(--mt-titulo)!important;letter-spacing:-.012em;font-weight:600;line-height:1.3}
h1{font-size:1.6rem}h2{font-size:1.3rem}h3{font-size:1.06rem}h4{font-size:.98rem}
p,li{color:var(--mt-texto);line-height:1.62}
a{color:var(--mt-navy);text-underline-offset:2px;text-decoration-thickness:1px}
a:hover{color:var(--mt-navy-fuerte)}
hr{border-color:var(--mt-borde);margin:calc(1.2rem * var(--mt-ritmo)) 0;opacity:.8}
[data-testid="stCaptionContainer"] p{color:var(--mt-texto-suave);font-size:.78rem;letter-spacing:.004em;line-height:1.55}

/* ---- barra lateral ---- */
[data-testid="stSidebar"],[data-testid="stSidebarContent"]{background-color:var(--mt-superficie-2)}
[data-testid="stSidebar"]{border-right:1px solid var(--mt-borde)}
[data-testid="stSidebar"] h1,[data-testid="stSidebar"] h2,[data-testid="stSidebar"] h3{color:var(--mt-titulo)!important}
[data-testid="stSidebarNav"] a{border-radius:var(--mt-radio-sm);min-height:44px;display:flex;align-items:center;
  transition:background-color var(--mt-dur) var(--mt-curva),color var(--mt-dur) var(--mt-curva)}
[data-testid="stSidebarNav"] a:hover{background-color:var(--mt-superficie)}

/* ---- contenedor ---- */
[data-testid="stMainBlockContainer"]{max-width:var(--mt-ancho);margin:0 auto}
[data-testid="stVerticalBlock"]{gap:calc(.9rem * var(--mt-ritmo))}

/* ---- tarjetas de formulario ---- */
[data-testid="stForm"]{
  background-color:var(--mt-superficie);
  border:1px solid var(--mt-borde);
  border-radius:var(--mt-radio);
  box-shadow:var(--mt-sombra);
  padding:calc(1.4rem * var(--mt-ritmo)) calc(1.5rem * var(--mt-ritmo));
  transition:border-color var(--mt-dur) var(--mt-curva),box-shadow var(--mt-dur) var(--mt-curva);
}
[data-testid="stForm"]:focus-within{border-color:var(--mt-borde-fuerte);box-shadow:var(--mt-sombra-fuerte)}

/* ---- botones ---- */
[data-testid="stBaseButton-primary"],
[data-testid="stBaseButton-secondary"],
[data-testid="stBaseButton-tertiary"]{
  border-radius:var(--mt-radio-sm);
  font-weight:600;letter-spacing:.005em;min-height:44px;
  transition:background-color var(--mt-dur) var(--mt-curva),border-color var(--mt-dur) var(--mt-curva),
             color var(--mt-dur) var(--mt-curva),box-shadow var(--mt-dur) var(--mt-curva);
}
[data-testid="stBaseButton-primary"]{
  background-color:var(--mt-btn)!important;border-color:var(--mt-btn)!important;color:#FBF9F6!important;
  box-shadow:0 1px 2px rgba(34,40,43,.10);
}
[data-testid="stBaseButton-primary"]:hover{background-color:var(--mt-btn-hover)!important;border-color:var(--mt-btn-hover)!important}
[data-testid="stBaseButton-secondary"]{
  background-color:var(--mt-superficie)!important;color:var(--mt-navy)!important;
  border:1px solid var(--mt-borde-fuerte)!important;
}
[data-testid="stBaseButton-secondary"]:hover{border-color:var(--mt-navy)!important;background-color:var(--mt-superficie-3)!important}
[data-testid="stBaseButton-tertiary"]{color:var(--mt-texto-suave)!important;background:transparent!important;border-color:transparent!important}
[data-testid="stBaseButton-tertiary"]:hover{color:var(--mt-navy)!important;background-color:rgba(44,85,112,.06)!important}
[data-testid="stFormSubmitButton"] button{width:100%}
[data-testid="stBaseButton-primary"]:focus-visible,
[data-testid="stBaseButton-secondary"]:focus-visible,
[data-testid="stBaseButton-tertiary"]:focus-visible{outline:2px solid var(--mt-anillo);outline-offset:2px}
[data-testid="stBaseButton-primary"]:disabled,
[data-testid="stBaseButton-secondary"]:disabled{opacity:.45;cursor:not-allowed;box-shadow:none}

/* ---- campos ---- */
[data-baseweb="input"],[data-baseweb="textarea"],[data-baseweb="select"]>div{
  background-color:var(--mt-superficie);border-radius:var(--mt-radio-sm)!important;
  transition:border-color var(--mt-dur) var(--mt-curva),box-shadow var(--mt-dur) var(--mt-curva);
}
[data-baseweb="input"]:focus-within,[data-baseweb="textarea"]:focus-within,[data-baseweb="select"]:focus-within{
  border-color:var(--mt-navy)!important;box-shadow:0 0 0 2px var(--mt-anillo)!important;
}
[data-baseweb="input"] input,[data-baseweb="textarea"] textarea{min-height:44px;color:var(--mt-texto)}
[data-baseweb="popover"],[data-baseweb="menu"]{background-color:var(--mt-superficie)!important;border:1px solid var(--mt-borde)!important}
[data-baseweb="menu"] [role="option"]{min-height:44px;color:var(--mt-texto)}
[data-baseweb="menu"] [role="option"]:hover{background-color:var(--mt-navy-suave)}
[data-testid="stCheckbox"] label{min-height:44px;display:flex;align-items:center;gap:.6rem;cursor:pointer}
[data-testid="stCheckbox"] input{accent-color:var(--mt-navy)}
[data-testid="stProgressBar"]>div{background-color:var(--mt-superficie-2);border-radius:99px}
[data-testid="stProgressBar"]>div>div{background:linear-gradient(90deg,var(--mt-navy),var(--mt-cobre));border-radius:99px}
[data-testid="stSpinner"]{color:var(--mt-navy)}

/* ---- pestañas ---- */
[data-testid="stTabs"] [role="tablist"]{gap:.2rem;border-bottom:1px solid var(--mt-borde)}
[data-testid="stTabs"] [role="tab"]{
  border-radius:var(--mt-radio-sm) var(--mt-radio-sm) 0 0;padding:.55rem 1rem;min-height:44px;
  font-weight:550;color:var(--mt-texto-suave);background:transparent;
  transition:color var(--mt-dur) var(--mt-curva),background-color var(--mt-dur) var(--mt-curva);
}
[data-testid="stTabs"] [role="tab"]:hover{color:var(--mt-navy);background:rgba(251,249,246,.7)}
[data-testid="stTabs"] [role="tab"][aria-selected="true"]{color:var(--mt-navy);background:var(--mt-superficie);font-weight:650}
[data-testid="stTabs"] [role="tab"]:focus-visible{outline:2px solid var(--mt-anillo);outline-offset:-2px}
[data-testid="stTabs"] [data-baseweb="tab-highlight"]{background-color:var(--mt-cobre);height:2px}

/* ---- métricas: el número manda, el resto se retira ---- */
[data-testid="stMetric"]{
  background-color:var(--mt-superficie);border:1px solid var(--mt-borde);
  border-left:3px solid var(--mt-cobre);border-radius:var(--mt-radio);
  padding:calc(.95rem * var(--mt-ritmo)) calc(1.1rem * var(--mt-ritmo));
  box-shadow:var(--mt-sombra);
  transition:border-color var(--mt-dur) var(--mt-curva),box-shadow var(--mt-dur) var(--mt-curva);
}
[data-testid="stMetric"]:hover{box-shadow:var(--mt-sombra-fuerte)}
[data-testid="stMetricLabel"] p{
  color:var(--mt-texto-suave)!important;font-weight:550;font-size:.72rem;letter-spacing:.07em;
  text-transform:uppercase;margin:0 0 .3rem;
}
[data-testid="stMetricValue"]{
  color:var(--mt-navy)!important;font-weight:650;font-size:1.75rem;letter-spacing:-.02em;line-height:1.15;
  font-variant-numeric:tabular-nums;
}

/* ---- desplegables ---- */
[data-testid="stExpander"]{
  background-color:var(--mt-superficie);border:1px solid var(--mt-borde)!important;
  border-radius:var(--mt-radio)!important;overflow:hidden;box-shadow:none;
}
[data-testid="stExpander"] summary{
  font-weight:600;color:var(--mt-navy);padding:calc(.8rem * var(--mt-ritmo)) 1.05rem;min-height:44px;
  display:flex;align-items:center;cursor:pointer;
  transition:background-color var(--mt-dur) var(--mt-curva),color var(--mt-dur) var(--mt-curva);
}
[data-testid="stExpander"] summary:hover{background-color:var(--mt-superficie-3)}
[data-testid="stExpander"][open] summary{border-bottom:1px solid var(--mt-borde)}
[data-testid="stExpander"] summary:focus-visible{outline:2px solid var(--mt-anillo);outline-offset:-2px}

/* ---- tablas ---- */
[data-testid="stDataFrame"],[data-testid="stDataEditor"]{
  border:1px solid var(--mt-borde);border-radius:var(--mt-radio);overflow:hidden;
  box-shadow:var(--mt-sombra);background-color:var(--mt-superficie);
}
/* st.table sí es HTML: acá sí se pueden pintar filas alternas y hover.
   st.dataframe dibuja en canvas y no acepta CSS de filas. */
[data-testid="stTable"]{
  border:1px solid var(--mt-borde);border-radius:var(--mt-radio);overflow:hidden;
  box-shadow:var(--mt-sombra);background-color:var(--mt-superficie);
}
[data-testid="stTable"] table{width:100%;border-collapse:collapse;font-variant-numeric:tabular-nums}
[data-testid="stTable"] thead th{
  background-color:var(--mt-superficie-2);color:var(--mt-navy);font-size:.72rem;letter-spacing:.07em;
  text-transform:uppercase;font-weight:650;text-align:left;padding:.7rem .9rem;
  border-bottom:1px solid var(--mt-borde-fuerte);position:sticky;top:0;z-index:1;
}
[data-testid="stTable"] tbody td{padding:.68rem .9rem;border-bottom:1px solid var(--mt-borde);font-size:.88rem}
[data-testid="stTable"] tbody tr:nth-child(even){background-color:var(--mt-superficie-3)}
[data-testid="stTable"] tbody tr:hover{background-color:var(--mt-navy-suave)}
[data-testid="stTable"] tbody tr:last-child td{border-bottom:0}
[data-testid="stTable"] tbody tr{transition:background-color var(--mt-dur) var(--mt-curva)}

/* ---- avisos: color semántico apagado, borde fino ---- */
[data-testid="stAlertContainer"]{
  border-radius:var(--mt-radio);border:1px solid var(--mt-info-borde);
  border-left:3px solid var(--mt-info);background-color:var(--mt-info-fondo)!important;
  padding:calc(.8rem * var(--mt-ritmo)) 1rem;color:var(--mt-texto);
}
[data-testid="stAlertContainer"]:has([data-baseweb="notification"][kind="positive"]),
[data-testid="stAlertContainer"].stSuccess{border-color:var(--mt-exito-borde);border-left-color:var(--mt-exito);background-color:var(--mt-exito-fondo)!important}
[data-testid="stAlertContainer"]:has([data-baseweb="notification"][kind="warning"]),
[data-testid="stAlertContainer"].stWarning{border-color:var(--mt-aviso-borde);border-left-color:var(--mt-aviso);background-color:var(--mt-aviso-fondo)!important}
[data-testid="stAlertContainer"]:has([data-baseweb="notification"][kind="negative"]),
[data-testid="stAlertContainer"].stError{border-color:var(--mt-error-borde);border-left-color:var(--mt-error);background-color:var(--mt-error-fondo)!important}
[data-testid="stAlertContainer"] p{margin:0;font-size:.88rem;line-height:1.55}
[data-testid="stToast"]{background-color:var(--mt-superficie)!important;border:1px solid var(--mt-borde-fuerte)!important;
  border-radius:var(--mt-radio)!important;box-shadow:var(--mt-sombra-fuerte)!important;color:var(--mt-texto)!important}

/* ---- subida de fotos ---- */
[data-testid="stFileUploaderDropzone"]{
  border:1px dashed var(--mt-borde-fuerte);border-radius:var(--mt-radio);
  background-color:var(--mt-superficie-3);padding:calc(1.2rem * var(--mt-ritmo)) 1rem;
  text-align:center;min-height:96px;
  transition:border-color var(--mt-dur) var(--mt-curva),background-color var(--mt-dur) var(--mt-curva);
}
[data-testid="stFileUploaderDropzone"]:hover,[data-testid="stFileUploaderDropzone"]:focus-within{
  border-color:var(--mt-cobre);background-color:var(--mt-cobre-suave);
}
[data-testid="stFileUploaderDropzone"] small{color:var(--mt-texto-suave)}

/* ---- acceso (login) ---- */
.marca-login{display:flex;align-items:center;justify-content:center;gap:1rem;margin:.5rem 0 .3rem}
.marca-login-linea{height:1px;width:72px;background:linear-gradient(90deg,transparent,var(--mt-cobre));opacity:.6}
.marca-login-linea:last-of-type{background:linear-gradient(90deg,var(--mt-cobre),transparent)}
.marca-login-emblem{
  width:58px;height:58px;border-radius:15px;
  background:linear-gradient(158deg,#3E6B85 0%,#28495C 62%,#8A5A34 148%);
  color:#F2F6F8;display:flex;align-items:center;justify-content:center;
  font-weight:650;font-size:1.2rem;letter-spacing:.04em;
  box-shadow:0 6px 18px rgba(40,73,92,.22),inset 0 1px 0 rgba(255,255,255,.12);
}
.marca-login-lema{
  text-align:center;font-size:.68rem;letter-spacing:.24em;text-transform:uppercase;
  color:var(--mt-texto-suave);margin:.45rem 0 0;font-weight:550;
}
.subtitulo-login{text-align:center;color:var(--mt-texto-suave);font-size:.92rem;margin:.2rem 0 1rem}
[data-testid="stMainBlockContainer"]:has(.marca-login) h1{text-align:center;margin:.5rem 0 .2rem}
[data-testid="stMainBlockContainer"]:has(.marca-login) [data-testid="stForm"]{
  max-width:440px;margin-left:auto;margin-right:auto;border-top:2px solid var(--mt-cobre);
}

/* ---- móvil primero: 44 px reales y métricas en fila ---- */
@media (max-width:768px){
  .stButton>button,.stDownloadButton>button,
  [data-testid="stBaseButton-primary"],
  [data-testid="stBaseButton-secondary"],
  [data-testid="stBaseButton-tertiary"]{min-height:48px;padding:.7rem 1rem}
  .stTextInput input,[data-baseweb="input"] input{min-height:46px}
  [data-testid="stForm"]{padding:calc(1.15rem * var(--mt-ritmo)) calc(1rem * var(--mt-ritmo))}
  .marca-login-linea{width:42px}
  .marca-login-lema{letter-spacing:.15em}
  h1{font-size:1.42rem}h2{font-size:1.18rem}
  [data-testid="stMetric"]{
    padding:.8rem .95rem;display:flex;align-items:center;justify-content:space-between;gap:1rem;
  }
  [data-testid="stMetricLabel"] p{margin:0}
  [data-testid="stMetricValue"]{font-size:1.35rem;text-align:right}
  [data-testid="stTabs"] [role="tab"]{padding:.7rem .9rem;min-height:48px}
  [data-testid="stExpander"] summary{padding:.95rem 1rem;min-height:48px}
  [data-testid="stTable"] thead th{padding:.65rem .7rem;font-size:.66rem}
  [data-testid="stTable"] tbody td{padding:.65rem .7rem;font-size:.83rem}
}
</style>
"""

CSS_OSCURO = """
<style>
/* ============================================================
   Bloque 2 de 2 · TEMA OSCURO  (variable CSS_OSCURO de app.py)
   Es el tema recomendado por defecto: una sola familia fría
   (pizarra petróleo) con un único acento cálido apagado.
   Nada de blanco puro ni de azules eléctricos: la mirada descansa.
   ============================================================ */
:root{
  --mt-fondo:#101619;
  --mt-superficie:#171F23;
  --mt-superficie-2:#131A1D;
  --mt-superficie-3:#1D262B;
  --mt-texto:#D6DEE1;
  --mt-texto-suave:#9BA8AD;
  --mt-titulo:#C3D2DA;
  --mt-navy:#8FB0C4;
  --mt-navy-fuerte:#AEC7D6;
  --mt-navy-suave:#1B252B;
  --mt-cobre:#C08457;
  --mt-cobre-texto:#D2A177;
  --mt-cobre-suave:#241D17;
  --mt-btn:#3E6B85;
  --mt-btn-hover:#4A7B96;
  --mt-borde:#252F34;
  --mt-borde-fuerte:#37444A;
  --mt-anillo:rgba(143,176,196,.42);
  --mt-sombra:0 1px 1px rgba(0,0,0,.28), 0 6px 18px rgba(0,0,0,.26);
  --mt-sombra-fuerte:0 1px 2px rgba(0,0,0,.34), 0 12px 30px rgba(0,0,0,.36);
  --mt-exito:#8FB89C; --mt-exito-fondo:#16211B; --mt-exito-borde:#2A3D31;
  --mt-aviso:#D0AE6E; --mt-aviso-fondo:#221E15; --mt-aviso-borde:#3E3524;
  --mt-error:#D19A93; --mt-error-fondo:#241A19; --mt-error-borde:#412D2B;
  --mt-info:#9FBACB;  --mt-info-fondo:#161E23;  --mt-info-borde:#2B383F;
}
[data-testid="stAppViewContainer"]{background-color:var(--mt-fondo)}
[data-testid="stHeader"]{background-color:transparent}
[data-testid="stHeader"]::after{background:linear-gradient(90deg,#3E6B85 0%,#4A7B96 58%,#C08457 100%);opacity:.75}
[data-testid="stDecoration"]{background:linear-gradient(90deg,#3E6B85 0%,#4A7B96 58%,#C08457 100%);opacity:.75}
[data-testid="stSidebar"],[data-testid="stSidebarContent"]{background-color:var(--mt-superficie-2)!important}
[data-testid="stSidebar"]{border-right:1px solid var(--mt-borde)!important}
[data-testid="stSidebarNav"] a:hover{background-color:var(--mt-superficie-3)}
/* La regla original forzaba color sobre TODO span, lo que mataba los
   acentos y las pastillas de estado. Se acota a texto real. */
h1,h2,h3,h4{color:var(--mt-titulo)!important}
p,li,td,label{color:var(--mt-texto)!important}
th{color:var(--mt-navy)!important}
[data-testid="stMarkdownContainer"] p{color:var(--mt-texto)!important}
[data-testid="stMetricLabel"] p{color:var(--mt-texto-suave)!important}
[data-testid="stMetricValue"]{color:var(--mt-navy)!important}
[data-testid="stCaptionContainer"] p{color:var(--mt-texto-suave)!important}
[data-baseweb="input"] input,[data-baseweb="textarea"] textarea{color:var(--mt-texto)!important;caret-color:var(--mt-cobre)}
[data-baseweb="input"],[data-baseweb="textarea"],[data-baseweb="select"]>div{
  background-color:var(--mt-superficie-3)!important;border-color:var(--mt-borde-fuerte)!important}
[data-baseweb="select"] select,[data-baseweb="select"] div{color:var(--mt-texto)!important}
[data-baseweb="popover"],[data-baseweb="menu"]{background-color:var(--mt-superficie)!important;border-color:var(--mt-borde-fuerte)!important}
[data-baseweb="menu"] li,[data-baseweb="menu"] [role="option"]{color:var(--mt-texto)!important}
[data-baseweb="menu"] [role="option"]:hover{background-color:var(--mt-superficie-3)!important}
[data-testid="stForm"]{background-color:var(--mt-superficie);border-color:var(--mt-borde)}
[data-testid="stBaseButton-primary"]{color:#F2F6F8!important}
[data-testid="stBaseButton-secondary"]{background-color:var(--mt-superficie-3)!important;color:var(--mt-navy)!important;border-color:var(--mt-borde-fuerte)!important}
[data-testid="stBaseButton-secondary"]:hover{border-color:var(--mt-navy)!important;background-color:#222C32!important}
[data-testid="stBaseButton-tertiary"]{color:var(--mt-texto-suave)!important}
[data-testid="stBaseButton-tertiary"]:hover{color:var(--mt-navy)!important;background-color:rgba(143,176,196,.09)!important}
[data-testid="stMetric"]{background-color:var(--mt-superficie);border-color:var(--mt-borde);border-left-color:var(--mt-cobre)}
[data-testid="stExpander"]{background-color:var(--mt-superficie);border-color:var(--mt-borde)!important}
[data-testid="stExpander"] summary{color:var(--mt-navy)!important}
[data-testid="stExpander"] summary:hover{background-color:var(--mt-superficie-3)}
[data-testid="stTabs"] [role="tab"]{color:var(--mt-texto-suave)}
[data-testid="stTabs"] [role="tab"]:hover{color:var(--mt-navy);background:rgba(143,176,196,.07)}
[data-testid="stTabs"] [role="tab"][aria-selected="true"]{background:var(--mt-superficie);color:var(--mt-navy)!important}
[data-testid="stTable"]{background-color:var(--mt-superficie);border-color:var(--mt-borde)}
[data-testid="stTable"] thead th{background-color:var(--mt-superficie-2);border-bottom-color:var(--mt-borde-fuerte)}
[data-testid="stTable"] tbody td{border-bottom-color:var(--mt-borde)}
[data-testid="stTable"] tbody tr:nth-child(even){background-color:#1A2226}
[data-testid="stTable"] tbody tr:hover{background-color:#1F2A30}
[data-testid="stDataFrame"],[data-testid="stDataEditor"]{border-color:var(--mt-borde);background-color:var(--mt-superficie)}
[data-testid="stFileUploaderDropzone"]{background-color:var(--mt-superficie-2)!important;border-color:var(--mt-borde-fuerte)}
[data-testid="stFileUploaderDropzone"]:hover{border-color:var(--mt-cobre);background-color:var(--mt-superficie-3)!important}
[data-testid="stProgressBar"]>div{background-color:var(--mt-superficie-3)}
.marca-login-emblem{
  background:linear-gradient(158deg,#4A7B96 0%,#2C5164 62%,#8A5A34 148%);
  box-shadow:0 6px 20px rgba(0,0,0,.4),inset 0 1px 0 rgba(255,255,255,.10);
}
</style>
"""


def _inyectar_estilos() -> None:
    st.markdown(CSS_MOVIL, unsafe_allow_html=True)
    if st.session_state.get("oscuro"):
        st.markdown(CSS_OSCURO, unsafe_allow_html=True)


FRESCURA_GPS_SEG = 180      # el clock out exige una ubicación reciente


def _gps_fresco(segundos: int = FRESCURA_GPS_SEG) -> bool:
    """¿La ubicación en pantalla se capturó hace poco? (bloque 5)

    El widget de geolocalización no trae marca de tiempo: se guarda el
    reloj de cuándo llegó la ubicación y se exige que sea reciente para el
    clock out. Si es vieja, no se registra: se pide una captura fresca.
    """
    momento = st.session_state.get("gps_momento")
    if momento is None:
        return False
    return (time.time() - float(momento)) <= segundos


def _coordenadas() -> tuple:
    """Lat/lon SOLO desde el GPS del navegador (obligatorio para clock).

    Guarda además el reloj de captura (``gps_momento``): el widget devuelve
    siempre la última ubicación guardada, así que sin reloj no se puede
    saber si es de ahora o de hace media hora.
    """
    try:
        from streamlit_geolocation import streamlit_geolocation
        ubicacion = streamlit_geolocation()
        if ubicacion and ubicacion.get("latitude") is not None:
            nuevas = (float(ubicacion["latitude"]),
                      float(ubicacion["longitude"]))
            if st.session_state.get("gps") != nuevas:
                st.session_state["gps_momento"] = time.time()
                st.success("📍 Ubicación capturada.")
            st.session_state["gps"] = nuevas
            # La precisión en metros la informa el navegador: sirve para
            # marcar los tramos de millas "poco confiables".
            precision = ubicacion.get("accuracy")
            if precision is not None:
                st.session_state["gps_precision"] = float(precision)
    except Exception:
        pass
    gps = st.session_state.get("gps")
    if gps:
        momento = st.session_state.get("gps_momento")
        if momento is None:
            edad_txt = "sin hora de captura"
        else:
            edad = int(max(0, time.time() - float(momento)))
            edad_txt = (f"capturada hace {edad // 60} min {edad % 60:02d} s"
                        if edad >= 60 else f"capturada hace {edad} s")
        st.caption(f"📍 GPS: {gps[0]:.5f}, {gps[1]:.5f} · {edad_txt}")
        if not _gps_fresco():
            if st.button("📍 Confirmar ubicación actual",
                         key="btn_gps_fresco", width="stretch"):
                st.session_state["gps_momento"] = time.time()
                st.rerun()
            st.caption("Para el clock out hace falta una ubicación reciente: "
                       "toca el botón de ubicación o confirma la actual.")
    else:
        st.caption("📍 Toca el botón de ubicación y concede el permiso "
                   "para poder registrar tu clock in/out.")
    return gps



def _cartel_de_base() -> None:
    """Dice en el login contra qué base está hablando la app.

    Existe por un dolor real: la laptop y la nube pueden estar usando bases
    distintas, y entonces las contraseñas no coinciden y parece que la clave
    está mal. Con esto se ve de un vistazo qué base es y cuántos usuarios hay.
    """
    try:
        con_postgres = db.hay_postgres()
        usuarios = db.listar_usuarios()
    except Exception:
        st.caption("Base de datos: no responde ahora mismo.")
        return
    if con_postgres:
        st.caption(f"Base: **compartida (Supabase)** · "
                   f"{len(usuarios)} usuario(s) cargados")
    else:
        # Alarma, no nota al pie: si la app vuelve a la base temporal, todo lo
        # que se registre se pierde al redesplegar. Hay que verlo.
        st.error("⚠ Esta app está usando la base **temporal del servidor**. "
                 "Todo lo que se registre acá se borra cuando la app se "
                 "redespliega. Falta configurar `DATABASE_URL` en los "
                 "Secretos de Streamlit para volver a la base compartida.")


def iniciar_sesion() -> None:
    st.markdown(
        '<div class="marca-login">'
        '  <div class="marca-login-linea"></div>'
        '  <div class="marca-login-emblem">GL</div>'
        '  <div class="marca-login-linea"></div>'
        '</div>'
        '<div class="marca-login-lema">'
        'Control de jornada y rutas · Texas</div>',
        unsafe_allow_html=True,
    )
    st.title("GLCD TEXAS TIME MANAGEMENT")
    st.markdown(
        '<p class="subtitulo-login">Accede con tu cuenta de equipo para '
        'gestionar rutas, visitas e incidencias.</p>',
        unsafe_allow_html=True,
    )
    # Diagnóstico visible: sin usuarios nadie puede entrar y el error de
    # "contraseña incorrecta" no explica nada. Se dice qué falta.
    _cartel_de_base()
    try:
        hay_usuarios = bool(db.listar_usuarios())
    except Exception:
        hay_usuarios = True
    if not hay_usuarios:
        st.error(
            "La base está vacía: todavía no hay ningún usuario creado.")
        st.info(
            "Falta configurar la clave del administrador. En Streamlit "
            "Cloud: **Settings → Secrets** y agregá una línea así:\n\n"
            "```\nMERCH_ADMIN_PASSWORD = \"tu-clave\"\n```\n\n"
            "Guardá y reiniciá la app. Después entrás con el usuario "
            "**luis** y esa misma clave.")
        return
    with st.form("login"):
        usuario = st.text_input("Usuario")
        password = st.text_input("Contraseña", type="password")
        recordar = st.checkbox("Recordar este dispositivo (30 días)",
                               help="La sesión queda abierta en este equipo "
                                    "aunque se cierre el navegador.")
        if st.form_submit_button("Entrar", type="primary"):
            datos = db.autenticar(usuario, password)
            if datos is None:
                bloqueo = db.estado_bloqueo(usuario)
                if bloqueo:
                    st.error(f"Demasiados intentos fallidos. Espera "
                             f"{bloqueo // 60 + 1} min antes de reintentar.")
                else:
                    st.error("Usuario o contraseña incorrectos (o cuenta "
                             "desactivada).")
            else:
                st.session_state["usuario"] = datos
                if recordar:
                    try:
                        import secrets as _secrets
                        from componentes.cookies import cookie_accion
                        token = _secrets.token_urlsafe(32)
                        user_agent = str(st.context.headers.get(
                            "User-Agent", ""))[:120] or None
                        db.crear_sesion_dispositivo(datos["id"], token,
                                                    dispositivo=user_agent)
                        cookie_accion("escribir", valor=token, dias=30,
                                      key="cookie_escribir")
                        st.session_state["token_sesion"] = token
                    except Exception:
                        pass  # la sesión funciona igual, sin persistencia
                st.rerun()


# --------------------------------------------------------- reportes
def bloque_reporte(merch_id: int, fecha: str):
    """Genera el PDF del día y muestra el botón de descarga."""
    try:
        pdf = generar_reporte_dia(merch_id, fecha)
    except Exception as exc:
        st.error(f"No se pudo generar el PDF: {exc}")
        return
    st.download_button(
        "⬇️ Descargar PDF del día",
        data=pdf, file_name=f"reporte_{fecha}_{merch_id}.pdf",
        mime="application/pdf")


def bloque_periodo(merch_id: int, desde, hasta, clave: str = "per"):
    """Tabla de tiempos del rango + PDF descargable.

    `desde`/`hasta` son objetos date. La tabla en pantalla y el PDF salen de
    la misma función (pdf_report.resumen_periodo), así nunca se contradicen.
    """
    d_ini, d_fin = desde.isoformat(), hasta.isoformat()
    try:
        filas = resumen_periodo(merch_id, d_ini, d_fin)
    except Exception as exc:
        st.error(f"No se pudo leer el período: {exc}")
        return

    if not filas:
        st.info("No hay actividad registrada en ese período. "
                "Los tiempos aparecen cuando hay clock in/out o visitas.")
        return

    total_min = sum(f["minutos"] for f in filas)
    total_tiendas = sum(len(f["visitas"]) for f in filas)
    horas, minutos = divmod(int(round(total_min)), 60)

    c1, c2, c3 = st.columns(3)
    c1.metric("Horas del período", f"{horas} h {minutos:02d} min")
    c2.metric("Tiendas visitadas", total_tiendas)
    c3.metric("Días con actividad", len(filas))

    tabla = []
    for f in filas:
        h, m = divmod(int(round(f["minutos"])), 60)
        tabla.append({
            "Día": f["fecha"],
            "Entrada": (f["entrada"] or "--:--")[11:16],
            "Salida": ((f["salida"] or "--:--")[11:16]
                       + (" *" if f["abierta"] else "")),
            "Horas": f"{h} h {m:02d} min",
            "Tiendas": len(f["visitas"]),
        })
    st.dataframe(pd.DataFrame(tabla), hide_index=True, width="stretch")
    if any(f["abierta"] for f in filas):
        st.caption("* jornada sin clock out registrado")

    try:
        pdf = generar_reporte_periodo(merch_id, d_ini, d_fin)
    except Exception as exc:
        st.error(f"No se pudo generar el PDF del período: {exc}")
        return
    st.download_button(
        "⬇️ Descargar PDF del período",
        data=pdf, file_name=f"reporte_{d_ini}_a_{d_fin}_{merch_id}.pdf",
        mime="application/pdf", key=f"dl_{clave}_{merch_id}")


def selector_periodo(clave: str):
    """Devuelve (desde, hasta) con atajos de semana y rango manual."""
    hoy_dt = datetime.strptime(db.hoy(), "%Y-%m-%d").date()
    atajo = st.radio(
        "Período",
        list(ATAJOS),
        horizontal=True, key=f"atajo_{clave}")
    if atajo != "Elegir fechas":
        return calcular_rango(atajo, hoy_dt)
    rango = st.date_input(
        "Desde / hasta", value=(hoy_dt - timedelta(days=6), hoy_dt),
        max_value=hoy_dt, key=f"rango_{clave}")
    if isinstance(rango, tuple) and len(rango) == 2:
        return rango[0], rango[1]
    return hoy_dt - timedelta(days=6), hoy_dt


# ------------------------------------------------------------ admin
def capturar_foto(etiqueta: str, clave: str):
    """Devuelve el archivo de foto elegido, sin dejar la cámara abierta.

    En el teléfono conviene la cámara nativa: se abre desde el selector de
    archivos, toma la foto y se cierra sola. La cámara dentro de la página
    deja el lente encendido mientras el widget está visible, así que queda
    como opción explícita y no como camino por defecto.
    """
    modo = st.radio(
        etiqueta,
        ["Cámara del teléfono", "Cámara en pantalla"],
        horizontal=True,
        key=f"modo_{clave}",
        label_visibility="collapsed",
    )
    if modo == "Cámara en pantalla":
        st.caption("La cámara queda encendida mientras este recuadro esté "
                   "visible. Al guardar, la pantalla se reinicia y se apaga.")
        return st.camera_input("Tomar foto", key=f"cam_{clave}")
    return st.file_uploader(
        etiqueta, type=["jpg", "jpeg", "png"], key=f"up_{clave}",
        help="Abre la cámara o la galería del teléfono. La cámara se cierra "
             "sola al terminar la foto.")


def _validar_hora(texto: str) -> bool:
    """True si `texto` es una hora válida con formato HH:MM."""
    try:
        datetime.strptime((texto or "").strip(), "%H:%M")
        return True
    except ValueError:
        return False


def historial_kpis(dias: int = 14) -> pd.DataFrame:
    """Visitas e incidencias por fecha de los últimos `dias` días."""
    fechas = [(db.ahora() - timedelta(days=d)).strftime("%Y-%m-%d")
              for d in range(dias - 1, -1, -1)]
    visitas = dict.fromkeys(fechas, 0)
    incidencias = dict.fromkeys(fechas, 0)
    with db._conexion() as con:
        rutas = con.execute(
            "SELECT id, fecha FROM rutas WHERE fecha BETWEEN ? AND ?",
            (fechas[0], fechas[-1])).fetchall()
    for r in rutas:
        if r["fecha"] in visitas:
            visitas[r["fecha"]] += len(db.listar_visitas(r["id"]))
    for i in db.listar_incidencias(fecha=None):
        if i["fecha"] in incidencias:
            incidencias[i["fecha"]] += 1
    return pd.DataFrame({
        "Fecha": fechas,
        "Visitas": [visitas[f] for f in fechas],
        "Incidencias": [incidencias[f] for f in fechas],
    })


# ------------------------------------------------- créditos de tienda (B4)
ETIQUETAS_MOTIVO = {
    "vencido": "Vencido",
    "planograma": "Salió del planograma",
    "otro": "Otro",
}


def _limpiar_foto_pendiente(clave: str) -> None:
    """Vacía la foto del helper capturar_foto.

    Se llama ANTES de volver a crear los widgets (después de guardar), que
    es el único momento en que Streamlit deja tocar sus claves.
    """
    for prefijo in ("modo_", "up_", "cam_"):
        st.session_state.pop(prefijo + clave, None)


def _etiqueta_credito(c: dict) -> str:
    """Texto de una opción del selector de créditos."""
    texto = f"{c['fecha']} · {c['tienda']} · {c['cajas']} cajas"
    if c.get("numero_recibo"):
        texto += f" · recibo {c['numero_recibo']}"
    return texto


# ------------------------------------------ millas del día (B3.1)
def _form_millas(uid: int, fecha: str, clave: str) -> None:
    """Cifras del día, botón para medir tramos y odómetro declarado.

    Lo usan el merchandiser (su día) y el administrador (desde Reportes).
    Los tramos ya medidos por calle no se recalculan nunca.
    """
    millas = db.millas_del_dia(uid, fecha)
    c1, c2, c3 = st.columns(3)
    c1.metric("Por calle", f"{millas['millas_calle']:.1f} mi")
    c2.metric("Estimadas", f"{millas['millas_estimadas']:.1f} mi",
              help=f"{millas['tramos_estimados']} de "
                   f"{millas['tramos_total']} tramos sin medición real "
                   "(respaldo: línea recta x1.3).")
    c3.metric("Oficial del día", f"{millas['millas_oficiales']:.1f} mi")
    if millas["millas_declaradas"] is not None:
        st.caption(f"Odómetro declarado: "
                   f"{millas['millas_declaradas']:.1f} mi - es la cifra "
                   "oficial del reporte.")
    for aviso in millas["avisos"]:
        st.caption("· " + aviso)
    if st.button("Calcular distancia del día", width="stretch",
                 key=f"btn_distancias_{clave}"):
        resultado = db.recalcular_tramos_del_dia(uid, fecha)
        medidos = resultado.get(db.METODO_CALLE, 0)
        estimados = resultado.get(db.METODO_RECTO, 0)
        if not medidos and not estimados:
            st.info("Todos los tramos ya estaban medidos: no se recalculó "
                    "nada.")
        else:
            st.success(f"Medidos por calle: {medidos} · todavía estimados: "
                       f"{estimados}.")
            st.rerun()
    ajuste = millas.get("ajuste") or {}
    valor_actual = ajuste.get("millas_odometro")
    with st.form(f"form_millas_{clave}"):
        valor = st.text_input(
            "Millas del odómetro (opcional)",
            value="" if valor_actual is None else str(valor_actual),
            key=f"odometro_{clave}")
        nota = st.text_input("Nota (por qué se corrige)",
                             value=ajuste.get("nota") or "",
                             key=f"odometro_nota_{clave}")
        if st.form_submit_button("Guardar odómetro"):
            try:
                db.guardar_ajuste_millas(uid, fecha, valor, nota)
            except ValueError as exc:
                st.error(str(exc))
            else:
                st.success("Odómetro guardado: ahora es la cifra oficial.")
                st.rerun()


def panel_creditos(yo: dict) -> None:
    """Pestaña Créditos (bloque 4, etapa A).

    Inventario rápido de las cajas que ya están en casa: formulario corto
    que se limpia al guardar, resumen por estado, lista con filtros y
    descarga en PDF/CSV para reclamar a GLCD.
    """
    st.subheader("Créditos de tienda")
    st.caption("Mercancía que salió de la tienda por vencimiento o cambio "
               "de planograma. GLCD es responsable y la tienda entrega un "
               "recibo de crédito. El monto es opcional: hay recibos que "
               "solo traen cajas y producto.")

    totales = db.totales_creditos()
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("En casa (cajas)", totales["por_estado"]["en_casa"])
    c2.metric("Entregado a GLCD", totales["por_estado"]["entregado_glcd"])
    c3.metric("Acreditado", totales["por_estado"]["acreditado"])
    c4.metric("Total de cajas", totales["cajas_total"])
    if totales["hay_montos"]:
        st.metric("Total en dinero", f"${totales['monto_total']:,.2f}",
                  help="Suma de los montos que traen los recibos cargados.")
    else:
        st.caption("Todavía no hay montos cargados: los totales son solo "
                   "cajas.")

    # --- carga rápida --------------------------------------------------
    st.markdown("**Carga rápida**")
    if st.session_state.pop("_credito_guardado", False):
        for clave in ("cred_tienda", "cred_cajas", "cred_desc", "cred_recibo",
                      "cred_monto", "cred_notas"):
            st.session_state.pop(clave, None)
        _limpiar_foto_pendiente("credito")
    if st.session_state.pop("_foto_credito_guardada", False):
        _limpiar_foto_pendiente("credito_edit")
    if st.session_state.get("credito_ultimo"):
        st.success(f"Último crédito cargado: "
                   f"{st.session_state['credito_ultimo']}")
    if st.session_state.get("credito_aviso"):
        st.warning(st.session_state.pop("credito_aviso"))

    fecha_carga = st.date_input(
        "Fecha del crédito",
        value=datetime.strptime(db.hoy(), "%Y-%m-%d").date(),
        key="cred_fecha",
        help="Puede ser una fecha pasada: es la carga de cajas que ya "
             "están en casa.")
    col_t, col_c = st.columns([2, 1])
    tienda = col_t.text_input("Tienda", key="cred_tienda",
                              placeholder="Número o nombre: 6742")
    cajas = col_c.number_input("Cajas", min_value=1, step=1, value=1,
                               key="cred_cajas")
    descripcion = st.text_input("Qué trae (opcional)", key="cred_desc",
                                placeholder="Ej.: 3 cajas de té Tadín")
    col_m, col_r, col_mo = st.columns(3)
    motivo = col_m.selectbox("Motivo", list(db.MOTIVOS_CREDITO),
                             format_func=lambda m: ETIQUETAS_MOTIVO.get(m, m),
                             key="cred_motivo")
    numero_recibo = col_r.text_input("N° de recibo (opcional)",
                                     key="cred_recibo")
    monto = col_mo.text_input("Monto (si el recibo lo trae)",
                              key="cred_monto", placeholder="125.50")
    notas = st.text_input("Notas (opcional)", key="cred_notas")
    foto = capturar_foto("Foto del recibo (opcional)", "credito")
    if st.button("Agregar crédito", type="primary", width="stretch",
                 key="btn_agregar_credito"):
        try:
            cid = db.crear_credito(
                yo["id"], fecha_carga.isoformat(), tienda, int(cajas),
                motivo=motivo, numero_recibo=numero_recibo,
                descripcion=descripcion, monto=monto, notas=notas)
        except Exception as exc:
            st.error(f"No se pudo guardar el crédito: {exc}")
        else:
            if foto is not None:
                try:
                    db.crear_foto_credito(
                        cid, imagenes.comprimir_recibo(foto.getvalue()))
                except Exception as exc:
                    st.session_state["credito_aviso"] = (
                        "El crédito se guardó, pero la foto falló: "
                        f"{exc}")
            st.session_state["credito_ultimo"] = (
                f"{int(cajas)} cajas en {tienda.strip()}")
            st.session_state["_credito_guardado"] = True
            st.rerun()

    # --- lista con filtros ---------------------------------------------
    st.divider()
    st.markdown("**Lista de créditos**")
    f1, f2 = st.columns(2)
    filtro_estado = f1.selectbox(
        "Estado", ["Todos"] + list(db.ESTADOS_CREDITO),
        format_func=lambda e: "Todos" if e == "Todos"
        else db.ETIQUETAS_ESTADO_CREDITO.get(e, e), key="fil_cred_estado")
    filtro_tienda = f2.selectbox(
        "Tienda", ["Todas"] + db.tiendas_de_creditos(), key="fil_cred_tienda")
    desde_dt, hasta_dt = selector_periodo("creditos")
    desde, hasta = desde_dt.isoformat(), hasta_dt.isoformat()
    estado_f = None if filtro_estado == "Todos" else filtro_estado
    tienda_f = None if filtro_tienda == "Todas" else filtro_tienda
    filas = db.listar_creditos(estado=estado_f, tienda=tienda_f,
                               desde=desde, hasta=hasta)
    tot = db.totales_creditos(estado=estado_f, tienda=tienda_f,
                              desde=desde, hasta=hasta)
    resumen = f"{len(filas)} crédito(s) · {tot['cajas_total']} cajas"
    if tot["hay_montos"]:
        resumen += f" · ${tot['monto_total']:,.2f}"
    st.caption(resumen)
    if not filas:
        st.info("No hay créditos con ese filtro.")
        return

    st.dataframe(pd.DataFrame([{
        "Fecha": c["fecha"],
        "Tienda": c["tienda"],
        "Recibo": c.get("numero_recibo") or "",
        "Motivo": ETIQUETAS_MOTIVO.get(c["motivo"], c["motivo"]),
        "Cajas": c["cajas"],
        "Monto": ("" if c.get("monto") is None else f"${c['monto']:,.2f}"),
        "Estado": db.ETIQUETAS_ESTADO_CREDITO.get(c["estado"], c["estado"]),
    } for c in filas]), hide_index=True, width="stretch")

    gestion = st.selectbox("Crédito a gestionar", filas,
                           format_func=_etiqueta_credito, key="cred_gestion")
    fotos = db.listar_fotos_credito(gestion["id"])
    col_e, col_f = st.columns(2)
    posicion = (list(db.ESTADOS_CREDITO).index(gestion["estado"])
                if gestion["estado"] in db.ESTADOS_CREDITO else 0)
    nuevo_estado = col_e.selectbox(
        "Cambiar estado", list(db.ESTADOS_CREDITO), index=posicion,
        format_func=lambda e: db.ETIQUETAS_ESTADO_CREDITO.get(e, e),
        key="cred_estado")
    if col_e.button("Guardar estado", key="btn_cambiar_estado",
                    width="stretch"):
        try:
            db.cambiar_estado_credito(gestion["id"], nuevo_estado)
        except Exception as exc:
            st.error(f"No se pudo cambiar el estado: {exc}")
        else:
            st.rerun()
    with col_f:
        st.caption(f"Fotos del recibo: {len(fotos)}")
        if fotos and st.checkbox("Ver fotos", key="ver_fotos_credito"):
            for f in fotos:
                datos = db.obtener_imagen_credito(f["id"])
                if datos:
                    st.image(datos["imagen"], width=180,
                             caption=f"Foto {f['orden']}")
                if st.button(f"Quitar foto {f['orden']}",
                             key=f"quitar_foto_credito_{f['id']}"):
                    db.eliminar_foto_credito(f["id"])
                    st.rerun()

    foto_extra = capturar_foto("Agregar foto al crédito", "credito_edit")
    if st.button("Agregar foto", key="btn_foto_credito", width="stretch"):
        if foto_extra is None:
            st.error("Toma o sube la foto del recibo primero.")
        else:
            try:
                db.crear_foto_credito(
                    gestion["id"],
                    imagenes.comprimir_recibo(foto_extra.getvalue()))
            except Exception as exc:
                st.error(f"No se pudo guardar la foto: {exc}")
            else:
                st.session_state["_foto_credito_guardada"] = True
                st.rerun()

    with st.expander("Borrar este crédito"):
        confirmar = st.checkbox(
            "Confirmo borrar el crédito y sus fotos",
            key=f"conf_borrar_credito_{gestion['id']}")
        if st.button("Borrar crédito", disabled=not confirmar,
                     key=f"borrar_credito_{gestion['id']}",
                     width="stretch"):
            try:
                db.eliminar_credito(gestion["id"])
            except Exception as exc:
                st.error(f"No se pudo borrar: {exc}")
            else:
                st.rerun()

    # --- descargas del filtro -------------------------------------------
    col_p, col_c = st.columns(2)
    try:
        pdf = generar_reporte_creditos(desde, hasta, estado=estado_f,
                                       tienda=tienda_f)
    except Exception as exc:
        col_p.error(f"No se pudo generar el PDF: {exc}")
    else:
        col_p.download_button(
            "⬇️ PDF de créditos", data=pdf,
            file_name=f"creditos_{desde}_a_{hasta}.pdf",
            mime="application/pdf", width="stretch", key="dl_cred_pdf")
    col_c.download_button(
        "⬇️ CSV de créditos", data=creditos_a_csv(filas),
        file_name=f"creditos_{desde}_a_{hasta}.csv", mime="text/csv",
        width="stretch", key="dl_cred_csv")


def bloque_gastos(yo: dict, fecha: str, propio: bool = True) -> None:
    """Gastos del día: cargar y ver. Sirve para días de ruta y de viaje."""
    uid = yo["id"] if propio else None
    st.subheader(f"Gastos del día ({fecha})")
    gastos = db.listar_gastos(fecha, uid)
    resumen = db.total_gastos(fecha, uid)
    if gastos:
        for g in gastos:
            monto = (f"${g['monto']:,.2f}"
                     if g.get("monto") is not None else "sin monto")
            quien = ""
            if not propio:
                us = db.listar_usuarios()
                nombre = next((u["nombre"] for u in us
                               if u["id"] == g["usuario_id"]), "")
                quien = f" ({nombre})" if nombre else ""
            st.write(f"- {g['concepto']} · {g.get('descripcion') or ''} · "
                     f"{monto}{quien}")
        aviso = f"Total: ${resumen['total']:,.2f}"
        if resumen["sin_monto"]:
            aviso += f" · {resumen['sin_monto']} sin monto"
        st.caption(aviso)
    else:
        st.info("Sin gastos cargados este día.")

    # Nivel 1: escribir/dictar en palabras y precargar el formulario.
    prop = st.session_state.get(f"gasto_prop_{fecha}")
    # Dictado por voz (el navegador transcribe y devuelve el texto).
    try:
        from componentes.microfono import transcribir_voz
        voz = transcribir_voz(idioma="es-ES", key=f"voz_{fecha}")
        if isinstance(voz, dict):
            if voz.get("texto"):
                # El componente repite su valor en cada render: procesar el
                # dictado una sola vez (si no, la app entra en bucle).
                clave_voz = f"ultima_voz_{fecha}"
                if voz["texto"] != st.session_state.get(clave_voz):
                    st.session_state[clave_voz] = voz["texto"]
                    st.session_state[f"nl_gasto_{fecha}"] = voz["texto"]
                    st.rerun()
            elif voz.get("error"):
                st.caption("El dictado por voz no está disponible en este "
                           "navegador (usá Chrome en Android o Safari en "
                           "iPhone).")
    except Exception:
        pass
    texto_nl = st.text_input(
        "Describí el gasto con tus palabras (opcional)",
        key=f"nl_gasto_{fecha}",
        placeholder="gasolina 30 dolares en la I-35")
    if st.button("Interpretar", key=f"interp_{fecha}"):
        import nl_ligero
        p = nl_ligero.interpretar_gasto(texto_nl)
        if p is None:
            st.warning("No pude interpretarlo. Completá los campos a mano.")
        else:
            st.session_state[f"gasto_prop_{fecha}"] = p
            st.rerun()
    if prop:
        resumen = f"Propuesta: {prop['concepto']}"
        resumen += (f" · ${prop['monto']:,.2f}"
                    if prop["monto"] is not None else " · sin monto")
        if prop.get("descripcion"):
            resumen += f" · {prop['descripcion']}"
        st.caption(resumen)

    foto = capturar_foto("Foto del recibo (opcional)", f"gasto_foto_{fecha}")
    with st.form(f"form_gasto_{fecha}", clear_on_submit=True):
        idx_concepto = (db.CONCEPTOS_GASTO.index(prop["concepto"])
                        if prop and prop["concepto"] in db.CONCEPTOS_GASTO
                        else 0)
        concepto = st.selectbox("Concepto", db.CONCEPTOS_GASTO,
                                index=idx_concepto)
        monto = st.text_input(
            "Monto (USD)",
            value=(str(prop["monto"])
                   if prop and prop["monto"] is not None else ""),
            help="Dejalo vacío si falta el recibo; queda "
                 "'pendiente de confirmar'.")
        descripcion = st.text_input(
            "Descripción",
            value=(prop or {}).get("descripcion") or "")
        if st.form_submit_button("Agregar gasto"):
            try:
                gid = db.crear_gasto(yo["id"], fecha, concepto,
                                     monto or None, descripcion)
                if foto is not None:
                    datos = imagenes.comprimir_recibo(foto.getvalue())
                    db.crear_foto_gasto(gid, datos,
                                        foto.type or "image/jpeg")
                st.session_state.pop(f"gasto_prop_{fecha}", None)
                st.success("Gasto agregado.")
                st.rerun()
            except ValueError as exc:
                st.error(str(exc))
            except Exception as exc:
                st.error(f"No se pudo guardar: {exc}")


def bloque_eventos(yo: dict, fecha: str, propio: bool = True) -> None:
    """Eventos del día (para días de viaje sin ruta)."""
    uid = yo["id"] if propio else None
    st.subheader(f"Eventos del día ({fecha})")
    eventos = db.listar_eventos_dia(fecha, uid)
    if eventos:
        for e in eventos:
            texto = e["titulo"] + (f": {e['texto']}" if e.get("texto") else "")
            st.write(f"- {texto}")
    else:
        st.info("Sin eventos cargados.")
    with st.form(f"form_evento_{fecha}", clear_on_submit=True):
        titulo = st.text_input("Título")
        texto = st.text_area("Detalle")
        if st.form_submit_button("Agregar evento"):
            try:
                db.crear_evento_dia(yo["id"], fecha, titulo, texto)
                st.success("Evento agregado.")
                st.rerun()
            except ValueError as exc:
                st.error(str(exc))



def bloque_correccion_hora(yo: dict) -> None:
    """El merch pide corregir un clock in/out; el admin lo aprueba."""
    st.subheader("Corregir mi hora")
    st.caption("¿Olvidaste el clock out o quedó mal? Pedilo acá: el "
               "administrador lo aprueba y la hora entra al reporte.")
    with st.form("form_corr_hora", clear_on_submit=True):
        fecha_c = st.date_input(
            "Día", value=datetime.strptime(db.hoy(), "%Y-%m-%d").date(),
            max_value=datetime.strptime(db.hoy(), "%Y-%m-%d").date(),
            key="corr_fecha")
        tipo_c = st.radio("Qué marcaje",
                          ["Salida (clock out)", "Entrada (clock in)"],
                          horizontal=True, key="corr_tipo")
        hora_c = st.time_input(
            "Hora correcta",
            value=datetime.strptime("17:00", "%H:%M").time(),
            key="corr_hora")
        motivo_c = st.text_input("Motivo", key="corr_motivo",
                                 placeholder="se me olvidó fichar la salida")
        if st.form_submit_button("Pedir corrección"):
            try:
                db.crear_solicitud_hora(
                    yo["id"], fecha_c.strftime("%Y-%m-%d"),
                    "out" if "Salida" in tipo_c else "in",
                    hora_c.strftime("%H:%M"), motivo_c)
                st.success("Solicitud enviada al administrador.")
                st.rerun()
            except ValueError as exc:
                st.error(str(exc))
    solicitudes = db.listar_solicitudes_hora(uid=yo["id"])
    if solicitudes:
        for s in solicitudes[:5]:
            estado_txt = {"pendiente": "pendiente", "aprobada": "aprobada",
                          "rechazada": "rechazada"}.get(s["estado"],
                                                        s["estado"])
            tipo_txt = "salida" if s["tipo"] == "out" else "entrada"
            st.write(f"• {s['fecha']} {tipo_txt} → {s['hora_nueva']} "
                     f"({estado_txt})")


def bloque_aprobaciones_hora(yo: dict) -> None:
    """El admin aprueba o rechaza las correcciones de hora pendientes."""
    solicitudes = db.listar_solicitudes_hora(estado="pendiente")
    if not solicitudes:
        st.info("No hay correcciones pendientes.")
        return
    usuarios = {u["id"]: u for u in db.listar_usuarios()}
    for s in solicitudes:
        nombre = usuarios.get(s["usuario_id"], {}).get("nombre", "?")
        original = (f" · marcó {s['hora_original']}"
                    if s.get("hora_original") else " · no fichó")
        motivo = f" · {s['motivo']}" if s.get("motivo") else ""
        tipo_txt = "salida" if s["tipo"] == "out" else "entrada"
        st.write(f"**{nombre}** · {s['fecha']} · {tipo_txt} → "
                 f"**{s['hora_nueva']}**{original}{motivo}")
        c1, c2 = st.columns(2)
        if c1.button("Aprobar", key=f"apr_{s['id']}"):
            db.decidir_solicitud_hora(s["id"], True, yo["id"])
            st.rerun()
        if c2.button("Rechazar", key=f"rech_{s['id']}"):
            db.decidir_solicitud_hora(s["id"], False, yo["id"])
            st.rerun()


def bloque_embarques_tienda(yo: dict) -> None:
    """Pedidos de una tienda según el seguimiento de GLCD + comentarios."""
    st.subheader("Pedidos de la tienda (GLCD)")
    numero = st.text_input("Número de tienda", key="emb_tienda_num",
                           placeholder="7422")
    if not numero.strip():
        st.info("Escribí el número de la tienda para ver sus pedidos.")
        return
    filas = db.listar_embarques(activo=True, buscar=numero.strip(),
                                limite=100)
    filas = [e for e in filas
             if str(e.get("tienda") or "") == numero.strip()]
    if not filas:
        st.info(f"No hay embarques para la tienda {numero.strip()}.")
        return
    for e in filas:
        titulo = (f"Orden {e['orden_id']} · {e['est']} · "
                  f"{e.get('inv') or 'sin factura'}")
        with st.expander(titulo):
            st.write(f"**Cajas:** {e.get('n_cajas') or 0} · "
                     f"**Envío:** {e.get('f_envio') or '—'} · "
                     f"**Entrega:** {e.get('f_entrega') or '—'}")
            for c in db.listar_comentarios_embarque(e["orden_id"]):
                st.write(f"• {c['texto']} ({c['tipo']})")
            with st.form(f"form_com_m_{e['orden_id']}", clear_on_submit=True):
                texto_c = st.text_input("Comentario / incidencia")
                tipo_c = st.radio("Tipo", ["comentario", "incidencia"],
                                  horizontal=True,
                                  key=f"tipo_com_m_{e['orden_id']}")
                if st.form_submit_button("Guardar"):
                    try:
                        db.crear_comentario_embarque(e["orden_id"], yo["id"],
                                                     texto_c, tipo_c)
                        st.rerun()
                    except ValueError as exc:
                        st.error(str(exc))


def bloque_nota_rapida(yo: dict) -> None:
    """Captura sin clasificar: hablar o escribir ahora, ordenar después.

    Va en la barra lateral para estar siempre a mano. No pide fecha, tienda
    ni categoría: el dueño procrastina y la captura no puede exigir nada.
    """
    with st.sidebar:
        with st.expander("Nota rápida", expanded=False):
            try:
                from componentes.microfono import transcribir_voz
                voz = transcribir_voz(idioma="es-ES", key="voz_nota")
                if isinstance(voz, dict) and voz.get("texto"):
                    # Procesar cada dictado una sola vez (evita el bucle).
                    if voz["texto"] != st.session_state.get(
                            "ultima_voz_nota"):
                        st.session_state["ultima_voz_nota"] = voz["texto"]
                        st.session_state["nota_rapida_texto"] = voz["texto"]
                        st.rerun()
            except Exception:
                pass
            texto = st.text_area(
                "Capturá sin clasificar",
                key="nota_rapida_texto",
                placeholder="el lunes gasoliné 40 dólares en la I-10",
                height=68)
            if st.button("Guardar nota", width="stretch"):
                try:
                    db.crear_nota_rapida(yo["id"], texto)
                    st.session_state["nota_rapida_texto"] = ""
                    st.success("Nota guardada en pendientes.")
                    st.rerun()
                except ValueError as exc:
                    st.error(str(exc))


def bloque_pendientes(yo: dict) -> None:
    """Bandeja de notas sin clasificar: interpretar, convertir o descartar."""
    es_admin = yo["rol"].lower() == "admin"
    notas = db.listar_notas_rapidas("pendiente",
                                    None if es_admin else yo["id"])
    if not notas:
        st.info("No hay notas pendientes.")
        return
    usuarios = {u["id"]: u for u in db.listar_usuarios()}
    st.caption(f"{len(notas)} nota(s) sin clasificar. Procesalas cuando "
               "quieras: no se pierden.")
    for n in notas:
        quien = usuarios.get(n["usuario_id"], {}).get("nombre", "?")
        creada = (n["creado"] or "")[:16].replace("T", " ")
        with st.expander(f"{creada} · {quien} · {n['texto'][:50]}"):
            st.write(n["texto"])
            prop = st.session_state.get(f"prop_nota_{n['id']}")
            c1, c2, c3 = st.columns(3)
            with c1:
                if st.button("Interpretar", key=f"inp_{n['id']}"):
                    import nl_ligero
                    p = nl_ligero.interpretar_gasto(n["texto"])
                    st.session_state[f"prop_nota_{n['id']}"] = (
                        {"falla": True} if p is None else p)
                    st.rerun()
            if prop:
                if prop.get("falla"):
                    st.warning("No se pudo interpretar como gasto.")
                else:
                    st.caption(
                        f"Propuesta: {prop['concepto']}"
                        + (f" · ${prop['monto']:,.2f}"
                           if prop["monto"] is not None else " · sin monto")
                        + (f" · {prop['descripcion']}"
                           if prop.get("descripcion") else ""))
                    if st.button("Guardar como gasto de hoy",
                                 key=f"gastar_{n['id']}"):
                        try:
                            db.crear_gasto(n["usuario_id"], db.hoy(),
                                           prop["concepto"], prop["monto"],
                                           prop.get("descripcion"))
                            db.cambiar_estado_nota(n["id"], "convertida")
                            st.session_state.pop(f"prop_nota_{n['id']}",
                                                 None)
                            st.rerun()
                        except ValueError as exc:
                            st.error(str(exc))
            with c2:
                if st.button("Convertida", key=f"ok_{n['id']}"):
                    db.cambiar_estado_nota(n["id"], "convertida")
                    st.rerun()
            with c3:
                if st.button("Descartar", key=f"del_{n['id']}"):
                    db.cambiar_estado_nota(n["id"], "descartada")
                    st.rerun()


def bloque_novedades(yo: dict, fecha: str, ruta=None,
                     es_admin: bool = False) -> None:
    """Novedades del día: cambio de parada y notas merch <-> admin.

    El merchandiser corrige una parada y lo explica; el admin lo ve (y puede
    resolver). El admin también puede dejar notas para el merchandiser.
    """
    es_admin_v = es_admin or yo["rol"].lower() == "admin"
    st.subheader(f"Novedades del día ({fecha})")
    novedades = db.listar_novedades(fecha)
    if novedades:
        usuarios = {u["id"]: u for u in db.listar_usuarios()}
        for n in novedades:
            autor = usuarios.get(n["usuario_id"], {}).get("nombre", "?")
            tipo_txt = "Cambio de parada" if n["tipo"] == "cambio_parada" \
                else "Nota"
            base = f"{tipo_txt} · {autor} · {n['tienda'] or '—'} · " \
                   f"{n['texto']}"
            if es_admin_v:
                c1, c2 = st.columns([5, 1])
                c1.write(("✓ " if n["resuelta"] else "• ") + base)
                estado = "Reabrir" if n["resuelta"] else "Resuelta"
                if c2.button(estado, key=f"nov_res_{n['id']}"):
                    db.marcar_novedad(n["id"],
                                      not bool(n["resuelta"]))
                    st.rerun()
            else:
                st.write(("✓ " if n["resuelta"] else "• ") + base)
    else:
        st.info("Sin novedades este día.")

    tiendas_ruta = []
    if ruta is not None:
        detalle = ruta.get("tiendas_detalle") or []
        tiendas_ruta = [t["direccion"] or t["numero"] for t in detalle
                        if t.get("direccion") or t.get("numero")]
        if not tiendas_ruta:
            tiendas_ruta = [str(t) for t in ruta.get("tiendas", [])]
    with st.form(f"form_novedad_{fecha}", clear_on_submit=True):
        tipo = st.radio("Qué es", ["Nota", "Cambio de parada"],
                        horizontal=True, key=f"tipo_nov_{fecha}")
        tienda = st.selectbox("Tienda (si aplica)",
                              ["—"] + tiendas_ruta,
                              key=f"tienda_nov_{fecha}")
        texto = st.text_area("Explicación",
                             placeholder="La tienda 7207 quedó cerrada y "
                                         "fui a la 7208 que está a 2 millas…",
                             key=f"texto_nov_{fecha}")
        if st.form_submit_button("Guardar novedad"):
            try:
                db.crear_novedad(
                    yo["id"], fecha, texto,
                    tipo=("cambio_parada" if tipo == "Cambio de parada"
                          else "nota"),
                    tienda=None if tienda == "—" else tienda)
                st.success("Novedad guardada. El otro lado la ve en su "
                           "pantalla y en el reporte.")
                st.rerun()
            except ValueError as exc:
                st.error(str(exc))


def bloque_credito_tienda(yo: dict, ruta) -> None:
    """Etapa B: el merchandiser registra el crédito desde la tienda.

    Va antes de llevarse las cajas al storage: la tienda entrega el recibo
    y acá queda con foto, cajas y motivo. La tienda se precarga con la ruta
    del día (la última que visitó o la primera de la ruta).
    """
    st.subheader("Crédito de tienda")
    st.caption("Mercancía vencida o fuera de planograma que la tienda "
               "entrega con su recibo. Registralo antes de llevarte las "
               "cajas al storage.")

    if st.session_state.pop("_credito_tienda_guardado", False):
        for clave in ("cred_tiendas_recibo", "cred_tiendas_cajas",
                      "cred_tiendas_desc", "cred_tiendas_monto",
                      "cred_tiendas_notas"):
            st.session_state.pop(clave, None)
        st.session_state["creditos_tienda_fotos"] = []
        _limpiar_foto_pendiente("credito_tienda")
    if st.session_state.get("credito_tienda_msg"):
        st.success(st.session_state["credito_tienda_msg"])

    tiendas_ruta = list(ruta["tiendas"]) if ruta else []
    visitas_hoy = db.listar_visitas(ruta["id"]) if ruta else []
    sugerida = (visitas_hoy[-1]["tienda"] if visitas_hoy
                else (tiendas_ruta[0] if tiendas_ruta else ""))
    opciones = tiendas_ruta + ["Otra tienda…"]
    indice = opciones.index(sugerida) if sugerida in opciones else 0
    eleccion = st.selectbox("Tienda", opciones, index=indice,
                            key="cred_tienda_elegida")
    if eleccion == "Otra tienda…":
        tienda = st.text_input("Nombre o número de la tienda",
                               key="cred_tienda_otra")
    else:
        tienda = eleccion
    c1, c2 = st.columns([2, 1])
    numero_recibo = c1.text_input("N° de recibo (opcional)",
                                  key="cred_tiendas_recibo")
    cajas = c2.number_input("Cajas", min_value=1, step=1, value=1,
                            key="cred_tiendas_cajas")
    descripcion = st.text_input("Qué trae (opcional)",
                                key="cred_tiendas_desc")
    c3, c4 = st.columns(2)
    motivo = c3.selectbox("Motivo", list(db.MOTIVOS_CREDITO),
                          format_func=lambda m: ETIQUETAS_MOTIVO.get(m, m),
                          key="cred_tiendas_motivo")
    monto = c4.text_input("Monto (si el recibo lo trae)",
                          key="cred_tiendas_monto", placeholder="125.50")

    # Fotos del recibo: se juntan antes de guardar (varias hojas).
    fotos = st.session_state.setdefault("creditos_tienda_fotos", [])
    foto = capturar_foto("Foto del recibo", "credito_tienda")
    if st.button("Agregar foto del recibo", key="btn_foto_credito_tienda",
                 width="stretch"):
        if foto is None:
            st.error("Toma o sube la foto del recibo primero.")
        else:
            try:
                fotos.append(imagenes.comprimir_recibo(foto.getvalue()))
            except Exception as exc:
                st.error(f"No se pudo preparar la foto: {exc}")
            else:
                st.session_state["creditos_tienda_fotos"] = fotos
                st.rerun()
    if fotos:
        st.caption(f"{len(fotos)} foto(s) listas para este crédito.")
        columnas = st.columns(min(len(fotos), 3))
        for i, datos in enumerate(fotos):
            with columnas[i % len(columnas)]:
                st.image(datos, width=140)
                if st.button("Quitar", key=f"quitar_foto_tienda_{i}",
                             width="stretch"):
                    fotos.pop(i)
                    st.session_state["creditos_tienda_fotos"] = fotos
                    st.rerun()

    if st.button("Registrar crédito", type="primary", width="stretch",
                 key="btn_credito_tienda"):
        try:
            cid = db.crear_credito(
                yo["id"], db.hoy(), tienda, int(cajas), motivo=motivo,
                numero_recibo=numero_recibo, descripcion=descripcion,
                monto=monto)
        except Exception as exc:
            st.error(f"No se pudo registrar el crédito: {exc}")
        else:
            guardadas = 0
            for datos in fotos:
                try:
                    db.crear_foto_credito(cid, datos)
                    guardadas += 1
                except Exception as exc:
                    st.error("El crédito se guardó, pero una foto falló: "
                             f"{exc}")
            st.session_state["credito_tienda_msg"] = (
                f"Crédito registrado: {int(cajas)} cajas en {tienda} "
                f"({guardadas} foto(s)).")
            st.session_state["_credito_tienda_guardado"] = True
            st.rerun()

    propios = db.listar_creditos(uid=yo["id"], desde=db.hoy(),
                                 hasta=db.hoy())
    if propios:
        total = db.totales_creditos(uid=yo["id"], desde=db.hoy(),
                                    hasta=db.hoy())
        resumen = f"{total['cajas_total']} cajas en {len(propios)} crédito(s)"
        if total["hay_montos"]:
            resumen += f" · ${total['monto_total']:,.2f}"
        with st.expander(f"Mis créditos de hoy ({len(propios)})"):
            st.dataframe(pd.DataFrame([{
                "Hora": (c["momento"] or "")[11:16],
                "Tienda": c["tienda"],
                "Recibo": c.get("numero_recibo") or "",
                "Motivo": ETIQUETAS_MOTIVO.get(c["motivo"], c["motivo"]),
                "Cajas": c["cajas"],
                "Monto": ("" if c.get("monto") is None
                          else f"${c['monto']:,.2f}"),
            } for c in propios]), hide_index=True, width="stretch")
            st.caption(resumen)


def vista_admin(yo: dict) -> None:
    st.title(f"Hola, {yo['nombre']}")
    hoy = db.hoy()

    k = db.kpis_admin(hoy)
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Visitas de hoy", k["visitas"])
    c2.metric("Incidencias de hoy", k["incidencias"])
    c3.metric("Pendientes", k["pendientes"])
    c4.metric("Fecha", hoy)

    (pestaña_kpis, pestaña_creditos, pestaña_sucesos, pestaña_exp, pestaña1,
     pestaña2, pestaña3, pestaña4, pestaña5, pestaña6) = st.tabs(
        ["Resumen", "Créditos", "Sucesos", "Expediente", "Rutas", "Usuarios",
         "Incidencias", "Reportes", "📍 Ubicaciones", "Embarques"])

    # ------------------------------------------------ KPIs con gráficas
    with pestaña_kpis:
        st.subheader("Actividad de los últimos 14 días")
        df_kpi = historial_kpis(14)
        if df_kpi[["Visitas", "Incidencias"]].sum().sum() == 0:
            st.info("Aún no hay visitas ni incidencias registradas.")
        else:
            st.bar_chart(df_kpi.set_index("Fecha"))
            with st.expander("Ver tabla de datos"):
                st.dataframe(df_kpi)
            tipos = pd.Series(
                [i["tipo"] for i in db.listar_incidencias(fecha=None)
                 if i["fecha"] in set(df_kpi["Fecha"])]).value_counts()
            if not tipos.empty:
                st.subheader("Incidencias por tipo (últimos 14 días)")
                st.bar_chart(tipos)

    # ------------------------------------------------------ créditos
    with pestaña_creditos:
        panel_creditos(yo)

    # --------------------------------------------- hilo de sucesos (B5)
    with pestaña_sucesos:
        st.subheader("Hilo de sucesos por visita")
        st.caption("Lo que pasó en cada visita queda como historial: sólo "
                   "se agrega, no se edita ni se borra. El admin puede "
                   "comentar cualquier visita.")
        usuarios_s = db.listar_usuarios()
        merchs_s = [u for u in usuarios_s
                    if u["rol"].lower() != "admin"]
        if not merchs_s:
            st.info("No hay merchandisers todavía.")
        else:
            m_s = st.selectbox("Merchandiser", merchs_s,
                               format_func=lambda u: u["nombre"],
                               key="sucesos_merch")
            hoy_s = datetime.strptime(db.hoy(), "%Y-%m-%d").date()
            fecha_s = st.date_input("Día de la visita",
                                    value=hoy_s, max_value=hoy_s,
                                    key="sucesos_fecha")
            ruta_s = db.obtener_ruta_del_dia(m_s["id"],
                                             fecha_s.strftime("%Y-%m-%d"))
            visitas_s = db.listar_visitas(ruta_s["id"]) if ruta_s else []
            if not visitas_s:
                st.info("Ese día no tiene visitas registradas.")
            else:
                v_s = st.selectbox(
                    "Visita", visitas_s,
                    format_func=lambda v: f"{v['tienda']} · "
                                          f"{v['hora_inicio']}-"
                                          f"{v['hora_fin']}",
                    key="sucesos_visita")
                bloque_sucesos_visita(yo, v_s, f"adm_{v_s['id']}")

    # ------------------------------------- expediente y reporte (B7)
    with pestaña_exp:
        st.subheader("Reporte automático del día")
        st.caption("Arma el texto para WhatsApp con lo cargado: POD, "
                   "visitas, productos, acuerdos, incidencias, créditos y "
                   "pendientes. No modifica ningún dato.")
        usuarios_e = db.listar_usuarios()
        merchs_e = [u for u in usuarios_e if u["rol"].lower() != "admin"]
        if not merchs_e:
            st.info("No hay merchandisers todavía.")
        else:
            m_e = st.selectbox("Merchandiser", merchs_e,
                               format_func=lambda u: u["nombre"],
                               key="exp_merch")
            hoy_e = datetime.strptime(db.hoy(), "%Y-%m-%d").date()
            fecha_e = st.date_input("Día del reporte", value=hoy_e,
                                    max_value=hoy_e, key="exp_fecha")
            dia_e = fecha_e.strftime("%Y-%m-%d")
            if st.button("Generar reporte del día", type="primary",
                         key="btn_reporte_dia"):
                try:
                    texto_e = expediente.generar_reporte_dia(m_e["id"],
                                                             dia_e)
                except Exception as exc:
                    st.error(f"No se pudo generar el reporte: {exc}")
                else:
                    st.session_state["reporte_dia_txt"] = texto_e
                    st.session_state["reporte_dia_nombre"] = (
                        f"reporte_dia_{dia_e}_{m_e['usuario']}.txt")
                    st.session_state["reporte_dia_meta"] = (m_e["id"], dia_e)
            texto_rep = st.session_state.get("reporte_dia_txt")
            meta_rep = st.session_state.get("reporte_dia_meta")
            if texto_rep and meta_rep == (m_e["id"], dia_e):
                st.code(texto_rep, language=None)
                _boton_copiar(texto_rep)
                st.download_button(
                    "⬇️ Descargar reporte (.txt)",
                    data=texto_rep.encode("utf-8"),
                    file_name=st.session_state.get(
                        "reporte_dia_nombre", "reporte_dia.txt"),
                    mime="text/plain", key="dl_reporte_dia")
            elif texto_rep:
                st.caption(
                    f"Cambiaste el merchandiser o la fecha: pulsá "
                    f"«Generar reporte del día» para armar el de "
                    f"{m_e['nombre']} ({dia_e}).")

            # --- Ficha de visita (admin) -------------------------------
            ruta_e = db.obtener_ruta_del_dia(m_e["id"], dia_e)
            visitas_e = db.listar_visitas(ruta_e["id"]) if ruta_e else []
            with st.expander("Ficha de visita (checklist, productos, "
                             "acuerdos y POD)"):
                if not visitas_e:
                    st.info("Ese día no tiene visitas registradas.")
                else:
                    v_e = st.selectbox(
                        "Visita", visitas_e,
                        format_func=lambda v: (
                            f"{v['tienda']} · {v['hora_inicio']}-"
                            f"{v['hora_fin']}"),
                        key=f"exp_visita_adm_{m_e['id']}_{dia_e}")
                    _expediente_visita(yo, v_e, f"adm_{v_e['id']}")

        st.divider()
        st.subheader("Productos no reconocidos")
        st.caption("Textos de producto que no están en el catálogo. "
                   "Mapealos a un producto real (queda como alias para la "
                   "próxima vez) o marcalos como producto nuevo. Mientras "
                   "tanto el reporte los muestra marcados.")
        no_reconocidos = db.productos_no_reconocidos()
        catalogo = db.listar_productos()
        if not no_reconocidos:
            st.success("No hay productos sin reconocer.")
        for item in no_reconocidos:
            clave_nr = hashlib.sha1(
                item["texto_original"].encode("utf-8")).hexdigest()[:10]
            with st.expander(f"\"{item['texto_original']}\" · "
                             f"{item['n']} línea(s)"):
                if catalogo:
                    ids = [0] + [p["id"] for p in catalogo]
                    destino = st.selectbox(
                        "¿A qué producto corresponde?", ids,
                        format_func=lambda pid: (
                            "Es producto nuevo (crear con ese texto)"
                            if pid == 0 else
                            next(p["nombre"] for p in catalogo
                                 if p["id"] == pid)),
                        key=f"mapa_destino_{clave_nr}")
                else:
                    st.caption("El catálogo está vacío: se va a crear un "
                               "producto nuevo con ese texto.")
                    destino = 0
                if st.button("Mapear", key=f"btn_mapa_{clave_nr}"):
                    try:
                        if destino == 0:
                            res = db.mapear_producto_no_reconocido(
                                item["texto_original"],
                                nuevo_nombre=item["texto_original"])
                        else:
                            res = db.mapear_producto_no_reconocido(
                                item["texto_original"], producto_id=destino)
                    except Exception as exc:
                        st.error(str(exc))
                    else:
                        st.success(
                            f"Mapeado: {res['lineas']} línea(s) ahora tienen "
                            f"producto. Alias guardados: "
                            + " | ".join(res["alias"]))
                        st.rerun()

        st.divider()
        st.subheader("Catálogo de productos")
        if catalogo:
            st.dataframe(pd.DataFrame([
                {"ID": p["id"], "Producto": p["nombre"],
                 "UPC": p.get("upc") or "",
                 "Alias": p.get("alias") or "",
                 "Activo": bool(p.get("activo"))}
                for p in catalogo]))
        else:
            st.caption("El catálogo está vacío.")
        with st.form("form_producto", clear_on_submit=True):
            c1, c2 = st.columns([2, 2])
            nombre_p = c1.text_input("Nombre canónico del producto",
                                     key="prod_nombre_admin")
            upc_p = c2.text_input("UPC (opcional)", key="prod_upc_admin")
            alias_p = st.text_input(
                "Alias (separados por |)",
                placeholder="Camphor | alcanfor", key="prod_alias_admin")
            if st.form_submit_button("Agregar producto"):
                try:
                    db.crear_producto(nombre_p, upc=upc_p, alias=alias_p)
                except Exception as exc:
                    st.error(str(exc))
                else:
                    st.success("Producto agregado.")
                    st.rerun()
        if catalogo:
            with st.form("form_alias"):
                c1, c2 = st.columns([2, 2])
                prod_alias = c1.selectbox(
                    "Agregar alias a", catalogo,
                    format_func=lambda p: p["nombre"], key="alias_producto")
                alias_nuevo = c2.text_input("Alias nuevo",
                                            placeholder="p. ej. Mutton",
                                            key="alias_nuevo")
                if st.form_submit_button("Agregar alias"):
                    try:
                        partes = db.agregar_alias_producto(
                            prod_alias["id"], alias_nuevo)
                    except Exception as exc:
                        st.error(str(exc))
                    else:
                        st.success("Alias agregado: " + " | ".join(partes))
                        st.rerun()

    # --------------------------------------------------------- rutas
    with pestaña1:
        usuarios = db.listar_usuarios()
        merchs = [u for u in usuarios if u["rol"].lower() != "admin"]
        if merchs:
            st.subheader("Asignar ruta del día")
            elegido = st.selectbox(
                "Merchandiser", merchs, format_func=lambda u: u["nombre"])
            st.markdown("**Importar una ruta pegada**")
            st.caption("Pega el mensaje tal como llega (por ejemplo de "
                       "WhatsApp). No se guarda nada: la ruta se precarga en "
                       "la cuadrícula para que la revises antes de guardar.")
            texto_ruta = st.text_area(
                "Ruta pegada", key="texto_ruta_pegada", height=170,
                label_visibility="collapsed",
                placeholder="Ruta de Santiago (actualizada)\n"
                            "1.\t#6742 CVS y Más, Channelview, 814 Sheldon "
                            "Rd: temprano. Check-in y merchandising.")
            no_reconocidas = st.session_state.get("ruta_imp_olvidadas") or []
            if st.button("Importar y revisar", width="stretch",
                         key="btn_importar_ruta"):
                importadas, olvidadas = \
                    importar_rutas.parsear_ruta_completa(texto_ruta)
                no_reconocidas = olvidadas
                if importadas:
                    st.session_state["ruta_imp_tiendas"] = importadas
                    st.session_state["ruta_imp_uid"] = elegido["id"]
                    st.session_state["ruta_imp_olvidadas"] = olvidadas
                    st.session_state["ruta_imp_version"] = (
                        st.session_state.get("ruta_imp_version", 0) + 1)
                    st.success(f"{len(importadas)} tiendas importadas: "
                               "revisa la cuadrícula y después guarda.")
                else:
                    st.error("No se reconoció ninguna tienda en el texto "
                             "pegado. Revisa el mensaje o carga la ruta a "
                             "mano.")
            if no_reconocidas:
                st.warning(
                    "Estas líneas no se pudieron interpretar y quedaron "
                    "fuera de la ruta:\n\n"
                    + "\n".join(f"- {linea}" for linea in no_reconocidas))
            detalle = (db.obtener_ruta_del_dia(elegido["id"], hoy)
                       or {}).get("tiendas_detalle") or []
            if st.session_state.get("ruta_imp_uid") != elegido["id"]:
                # Lo importado era de otro merchandiser: no se mezcla.
                for clave in ("ruta_imp_tiendas", "ruta_imp_uid",
                              "ruta_imp_olvidadas"):
                    st.session_state.pop(clave, None)
            elif st.session_state.get("ruta_imp_tiendas"):
                # Precargado del texto pegado, todavía sin guardar.
                detalle = st.session_state["ruta_imp_tiendas"]
            if not detalle:
                detalle = [{"numero": "", "direccion": "", "accion": "",
                            "contacto": ""}]
            df_ruta = pd.DataFrame(detalle, columns=[
                "numero", "direccion", "accion", "contacto"]).rename(
                columns={"numero": "Número", "direccion": "Dirección",
                         "accion": "Acción a tomar",
                         "contacto": "Contacto (si hay)"})
            st.caption("Edita la cuadrícula: agrega filas con el botón de "
                       "abajo o elimina con la papelera de cada fila.")
            # La versión en la clave del editor fuerza una cuadrícula
            # nueva cuando cambia la base (importación o guardado).
            version_editor = st.session_state.get("ruta_imp_version", 0)
            editado = st.data_editor(df_ruta, num_rows="dynamic",
                                     width="stretch",
                                     key=f"editor_rutas_{version_editor}")
            if st.button("Guardar ruta del día", width="stretch"):
                filas = editado.rename(columns={
                    "Número": "numero", "Dirección": "direccion",
                    "Acción a tomar": "accion",
                    "Contacto (si hay)": "contacto"}).to_dict("records")
                tiendas = [{"numero": str(f["numero"] or "").strip(),
                            "direccion": str(f["direccion"] or "").strip(),
                            "accion": str(f["accion"] or "").strip(),
                            "contacto": str(f["contacto"] or "").strip()}
                           for f in filas]
                tiendas = [t for t in tiendas
                           if t["direccion"] or t["numero"]]
                if not tiendas:
                    st.error("Agrega al menos una tienda con dirección "
                             "o número.")
                else:
                    db.asignar_ruta_estructurada(
                        elegido["id"], hoy, tiendas, admin_id=yo["id"])
                    for clave in ("ruta_imp_tiendas", "ruta_imp_uid",
                                  "ruta_imp_olvidadas"):
                        st.session_state.pop(clave, None)
                    st.session_state["ruta_imp_version"] = version_editor + 1
                    st.success(f"Ruta de {elegido['nombre']} guardada "
                               f"para hoy ({len(tiendas)} tiendas).")
                    st.rerun()
        else:
            st.info("No hay merchandisers todavía.")

    # ------------------------------------------------------ usuarios
    with pestaña2:
        st.subheader("Usuarios")
        with st.expander("Ver lista de usuarios"):
            st.dataframe(pd.DataFrame(usuarios))
        with st.form("nuevo_usuario"):
            st.subheader("Crear usuario")
            nombre = st.text_input("Nombre completo")
            usuario = st.text_input("Usuario (login)")
            rol = st.selectbox("Rol", ["Merchandiser", "Admin"])
            password = st.text_input("Contraseña", type="password")
            if st.form_submit_button("Crear", type="primary"):
                if not (nombre and usuario and password):
                    st.error("Nombre, usuario y contraseña son "
                             "obligatorios.")
                elif len(password) < 8:
                    st.error("La contraseña debe tener al menos 8 "
                             "caracteres.")
                else:
                    try:
                        db.crear_usuario(nombre, usuario, rol, password)
                    except db.ErrorIntegridad:
                        st.error(f"El usuario '{usuario}' ya existe. "
                                 "Elige otro login.")
                    except ValueError as exc:
                        st.error(str(exc))
                    else:
                        st.success(f"Usuario '{usuario}' creado.")
                        st.rerun()
        with st.expander("Activar / desactivar un usuario"):
            if not usuarios:
                st.info("Todavía no hay usuarios registrados.")
            else:
                sel_usr = st.selectbox(
                    "Usuario",
                    usuarios,
                    format_func=lambda u: (
                        f"{u['nombre']} · {u['usuario']} · "
                        f"{'ACTIVO' if u['activo'] else 'INACTIVO'}"),
                    key="sel_usuario_estado")
                activo_ahora = bool(sel_usr["activo"])
                st.caption(
                    f"Rol: **{sel_usr['rol']}** · Estado actual: "
                    f"**{'activo' if activo_ahora else 'inactivo'}**")
                accion = "Desactivar" if activo_ahora else "Activar"
                if sel_usr["id"] == yo["id"]:
                    st.warning("No puedes cambiar el estado de tu propia "
                               "cuenta. Pídeselo a otro administrador.")
                elif st.button(f"{accion} a {sel_usr['nombre']}"):
                    db.set_activo(sel_usr["id"], not activo_ahora)
                    st.success(
                        f"{sel_usr['nombre']} quedó "
                        f"{'inactivo' if activo_ahora else 'activo'}.")
                    st.rerun()

    # --------------------------------------------------- incidencias
    with pestaña3:
        incs = db.listar_incidencias(fecha=hoy)
        if incs:
            st.subheader(f"Incidencias de hoy ({len(incs)})")
            with st.expander("Ver lista de incidencias"):
                df_incs = pd.DataFrame(incs)
                if "categoria" in df_incs.columns:
                    df_incs["categoria"] = df_incs["categoria"].map(
                        lambda c: db.ETIQUETAS_CATEGORIA_INCIDENCIA.get(
                            c or "otro", c))
                st.dataframe(df_incs)
            with st.expander("Tipificar una incidencia (categoría)"):
                inc_tip = st.selectbox(
                    "Incidencia", incs,
                    format_func=lambda i: f"#{i['id']} · {i['tienda']} · "
                                          f"{i['tipo']}",
                    key="inc_tip_sel")
                cats_inc = list(db.CATEGORIAS_INCIDENCIA)
                cat_actual = inc_tip.get("categoria") or "otro"
                idx_cat = (cats_inc.index(cat_actual)
                           if cat_actual in cats_inc else cats_inc.index("otro"))
                cat_tip = st.selectbox(
                    "Categoría", cats_inc,
                    index=idx_cat,
                    format_func=lambda c: db.ETIQUETAS_CATEGORIA_INCIDENCIA.get(
                        c, c), key=f"inc_tip_cat_{inc_tip['id']}")
                if st.button("Guardar categoría", key="btn_inc_tip"):
                    try:
                        db.actualizar_categoria_incidencia(inc_tip["id"],
                                                           cat_tip)
                    except Exception as exc:
                        st.error(str(exc))
                    else:
                        st.success("Categoría guardada.")
                        st.rerun()
            with st.expander("Resolver / reabrir una incidencia"):
                iid = st.number_input("ID de incidencia",
                                      min_value=1, step=1)
                if st.button("Cambiar estado"):
                    objetivo = next(
                        (i for i in incs if i["id"] == int(iid)), None)
                    if objetivo is None:
                        st.error(f"No hay una incidencia con ID "
                                 f"{int(iid)} hoy.")
                    else:
                        nuevo = not objetivo["resuelta"]
                        db.resolver_incidencia(int(iid), nuevo)
                        st.success("Incidencia reabierta."
                                   if objetivo["resuelta"]
                                   else "Incidencia marcada como resuelta.")
                        st.rerun()
            fotos = [i for i in incs if i["foto"]]
            if fotos:
                with st.expander("Fotos de incidencias", expanded=True):
                    columnas = st.columns(min(3, len(fotos)))
                    for col, i in zip(columnas, fotos):
                        p = imagenes.ruta_absoluta(i["foto"])
                        if p is not None and p.exists():
                            col.image(str(p),
                                      caption=f"{i['sku']} — {i['tipo']} "
                                              f"({i['tienda']})",
                                      width="stretch")
                        else:
                            col.warning(f"Foto no encontrada: {i['foto']}")
            else:
                st.info("Las incidencias de hoy no tienen fotos.")
        else:
            st.info("Sin incidencias hoy.")

    # ----------------------------------------------------- reportes
    with pestaña4:
        st.subheader("Reportes PDF")
        hoy_dt = datetime.strptime(db.hoy(), "%Y-%m-%d").date()
        if merchs:
            m = st.selectbox("Merchandiser (reporte)", merchs,
                             format_func=lambda u: u["nombre"], key="rep")
            modo = st.radio("Tipo de reporte", ["Un día", "Por período"],
                            horizontal=True, key="modo_reporte")
            if modo == "Un día":
                fecha_sel = st.date_input(
                    "Fecha del reporte (hoy o días anteriores)",
                    value=hoy_dt, max_value=hoy_dt)
                dia_rep = fecha_sel.strftime("%Y-%m-%d")
                with st.expander("Millas del día: calcular y odómetro"):
                    _form_millas(m["id"], dia_rep, clave="admin")
                bloque_reporte(m["id"], dia_rep)
            else:
                desde, hasta = selector_periodo("admin")
                bloque_periodo(m["id"], desde, hasta, clave="admin")
        else:
            st.info("No hay merchandisers para generar reportes.")

        st.divider()
        st.subheader("Gastos y eventos (cualquier día)")
        st.caption("Sirve para días de viaje o días sin ruta: se cargan acá "
                   "y salen en el reporte con el mismo formato de siempre.")
        fecha_g = st.date_input("Fecha de gastos", value=hoy_dt,
                                max_value=hoy_dt, key="fecha_gastos")
        fg = fecha_g.strftime("%Y-%m-%d")
        propio_g = st.checkbox("Solo mis gastos", value=False,
                               key="propio_gastos")
        bloque_gastos(yo, fg, propio=propio_g)
        bloque_eventos(yo, fg, propio=propio_g)

        st.divider()
        st.subheader("Pendientes (notas rápidas)")
        st.caption("Lo que capturaste sin clasificar, para ordenar cuando "
                   "quieras.")
        bloque_pendientes(yo)

        st.divider()
        bloque_novedades(yo, fg, None, es_admin=True)

        st.divider()
        st.subheader("Correcciones de hora")
        bloque_aprobaciones_hora(yo)

    with pestaña6:
        st.subheader("Embarques GLCD")
        st.caption("Espejo del seguimiento de GLCD (solo lectura): pedidos, "
                   "facturas, trackings y comentarios propios. Nada se envía "
                   "de vuelta a su página.")
        if st.button("Actualizar desde GLCD", type="primary"):
            try:
                import glcd_track
                res = glcd_track.sincronizar_embarques()
                st.success(f"Actualizado: {res['agregados']} nuevos, "
                           f"{res['actualizados']} al día, "
                           f"{res['desactivados']} fuera del origen.")
            except Exception as exc:
                st.error(f"No se pudo actualizar: {exc}")
        ultima = db.ultima_consulta_embarques()
        if ultima:
            st.caption(f"Última consulta: {ultima[:16].replace('T', ' ')}")

        med = db.medidor_embarques()
        if med["total"] == 0:
            st.info("Todavía no hay embarques cargados. Tocá 'Actualizar "
                    "desde GLCD'.")
        else:
            cols = st.columns(4)
            cols[0].metric("Órdenes", med["total"])
            cols[1].metric("Excepción UPS", med["con_excepcion"])
            cols[2].metric("Incidencias abiertas",
                           med["incidencias_abiertas"])
            cols[3].metric("Estatus distintos", len(med["por_estatus"]))
            if med["tiendas_afectadas"]:
                st.subheader("Tiendas más afectadas")
                st.dataframe(pd.DataFrame(med["tiendas_afectadas"]),
                             use_container_width=True)

            est_sel = st.selectbox("Estatus",
                                   ["Todos"] + sorted(med["por_estatus"]),
                                   key="emb_est")
            buscar = st.text_input("Buscar tienda / ciudad / orden",
                                   key="emb_q")
            filas = db.listar_embarques(
                activo=True,
                est=None if est_sel == "Todos" else est_sel,
                buscar=buscar or None, limite=200)
            nombres_emb = {u["id"]: u["nombre"]
                           for u in db.listar_usuarios()}
            import json as _json_emb
            for e in filas:
                titulo = (f"{e['orden_id']} · {e['tienda']} · {e['city']}"
                          f" · {e['est']}")
                with st.expander(titulo):
                    st.write(f"**Factura:** {e.get('inv') or '—'} · "
                             f"**Cajas:** {e.get('n_cajas') or 0} · "
                             f"**Envío:** {e.get('f_envio') or '—'} · "
                             f"**Entrega:** {e.get('f_entrega') or '—'}")
                    try:
                        cajas = _json_emb.loads(e["cajas"]) \
                            if e.get("cajas") else []
                    except Exception:
                        cajas = []
                    for i, c in enumerate(cajas, 1):
                        t = c.get("t") if isinstance(c, dict) else None
                        if t:
                            st.write(
                                f"{i}. [UPS {t}]"
                                f"(https://www.ups.com/track?loc=en_US"
                                f"&tracknum={t}&requester=ST)")
                    for c in db.listar_comentarios_embarque(e["orden_id"]):
                        autor = nombres_emb.get(c["usuario_id"], "?")
                        marca = "✓" if c["resuelta"] else "•"
                        st.write(f"{marca} {autor}: {c['texto']} "
                                 f"({c['tipo']})")
                        if c["tipo"] == "incidencia" and not c["resuelta"]:
                            if st.button("Marcar resuelta",
                                         key=f"res_com_{c['id']}"):
                                db.marcar_comentario_resuelto(c["id"], True)
                                st.rerun()
                    with st.form(f"form_com_{e['orden_id']}",
                                 clear_on_submit=True):
                        texto_c = st.text_input("Comentario / incidencia")
                        tipo_c = st.radio("Tipo", ["comentario",
                                                   "incidencia"],
                                          horizontal=True,
                                          key=f"tipo_com_{e['orden_id']}")
                        if st.form_submit_button("Guardar"):
                            try:
                                db.crear_comentario_embarque(
                                    e["orden_id"], yo["id"], texto_c, tipo_c)
                                st.rerun()
                            except ValueError as exc:
                                st.error(str(exc))

    with pestaña5:
        st.subheader("📍 Ubicaciones y asistencia de hoy")
        st.caption("El GPS registra clock in/out y visitas. Informa a tu "
                   "equipo que la ubicación se registra con fines de "
                   "supervisión de rutas (cumple la normativa local de "
                   "privacidad laboral).")
        marcajes = db.listar_marcajes(hoy)
        if not marcajes:
            st.info("Todavía no hay marcajes ni ubicaciones hoy.")
        else:
            df = pd.DataFrame(marcajes)
            puntos = df.dropna(subset=["lat", "lon"]).rename(
                columns={"lat": "latitude", "lon": "longitude"})
            if not puntos.empty:
                st.map(puntos[["latitude", "longitude"]], size=10)
            st.dataframe(df[["momento", "nombre", "tipo", "lat", "lon"]])
            st.subheader("Horas trabajadas hoy")
            cols = st.columns(min(3, len(merchs) or 1))
            for col, u in zip(cols, merchs):
                horas = db.horas_trabajadas(u["id"], hoy) / 60.0
                col.metric(u["nombre"], f"{horas:.2f} h")


# ----------------------------------------------------- merchandiser
def bloque_sucesos_visita(yo: dict, visita: dict, clave: str) -> None:
    """Hilo de sucesos de una visita (bloque 5).

    Sólo se agregan: no hay editar ni borrar (db.crear_suceso no lo
    permite). Merchandiser sólo en sus visitas; admin en cualquiera: eso
    lo valida la base. ``clave`` mantiene únicos los widgets entre
    pantallas (hoy / admin / visita anterior).
    """
    sucesos = db.listar_sucesos(visita["id"])
    with st.expander(f"Sucesos de {visita.get('tienda', '')} "
                     f"({len(sucesos)})"):
        if sucesos:
            for s in sucesos:
                autor = s.get("autor") or s.get("autor_usuario") or "Autor"
                st.markdown(f"**{s['momento'][11:16]} · {autor}** — "
                            f"{s['texto']}")
                if s.get("n_fotos"):
                    fotos = db.fotos_por_suceso([s["id"]]).get(s["id"], [])
                    columnas = st.columns(min(len(fotos), 3))
                    for i, f in enumerate(fotos):
                        datos = db.obtener_imagen_suceso(f["id"])
                        if datos:
                            columnas[i % len(columnas)].image(
                                datos["imagen"], width=130)
                st.divider()
        else:
            st.caption("Sin sucesos todavía.")

        clave_fotos = f"sucesos_pend_{clave}"
        pendientes = st.session_state.setdefault(clave_fotos, [])
        foto = capturar_foto("Foto del suceso (opcional)",
                             f"suceso_{clave}")
        if st.button("Agregar foto al suceso", width="stretch",
                     key=f"btn_foto_suceso_{clave}"):
            if foto is None:
                st.error("Toma o sube la foto primero.")
            else:
                try:
                    pendientes.append(
                        imagenes.comprimir_recibo(foto.getvalue()))
                except Exception as exc:
                    st.error(f"No se pudo preparar la foto: {exc}")
                else:
                    st.session_state[clave_fotos] = pendientes
                    st.rerun()
        if pendientes:
            st.caption(f"{len(pendientes)} foto(s) listas para el suceso.")
            columnas = st.columns(min(len(pendientes), 3))
            for i, datos in enumerate(pendientes):
                with columnas[i % len(columnas)]:
                    st.image(datos, width=120)
                    if st.button("Quitar",
                                 key=f"quitar_foto_suceso_{clave}_{i}"):
                        pendientes.pop(i)
                        st.session_state[clave_fotos] = pendientes
                        st.rerun()
        with st.form(f"form_suceso_{clave}"):
            texto = st.text_area("Comentario del suceso",
                                 key=f"suceso_texto_{clave}")
            if st.form_submit_button("Agregar suceso"):
                try:
                    db.crear_suceso(visita["id"], yo["id"], texto,
                                    fotos=pendientes)
                except Exception as exc:
                    st.error(f"No se pudo guardar el suceso: {exc}")
                else:
                    st.session_state[clave_fotos] = []
                    _limpiar_foto_pendiente(f"suceso_{clave}")
                    st.success("Suceso agregado.")
                    st.rerun()


def bloque_sucesos_anteriores(yo: dict) -> None:
    """Comentar una visita de días anteriores (bloque 5)."""
    st.markdown("**Comentar una visita de días anteriores**")
    recientes = db.visitas_recientes(yo["id"], dias=14)
    if not recientes:
        st.caption("No hay visitas de los últimos 14 días.")
        return
    eleccion = st.selectbox(
        "Visita anterior", recientes,
        format_func=lambda v: f"{v.get('fecha', '')} · {v['tienda']} · "
                              f"{v['hora_inicio']} "
                              f"({v.get('n_sucesos', 0)} sucesos)",
        key="suceso_visita_anterior")
    bloque_sucesos_visita(yo, eleccion, f"prev_{eleccion['id']}")


# --------------------------------- expediente de la visita (B7)
def _al_cambiar_tarea(tarea_id: int, clave: str) -> None:
    """Callback del checkbox del checklist: guarda hecha/pendiente."""
    db.marcar_tarea(tarea_id, bool(st.session_state.get(clave)))


def _al_cambiar_solo_venta(visita_id: int, clave: str) -> None:
    """Callback del "solo venta": no se le exige POD a la visita."""
    db.marcar_solo_venta(visita_id, bool(st.session_state.get(clave)))


def _aviso_exp(clave: str, nivel: str, texto: str) -> None:
    """Deja un aviso para mostrar en la próxima pasada del panel."""
    st.session_state[f"exp_msg_{clave}"] = (nivel, texto)


def _boton_copiar(texto: str) -> None:
    """Botón que copia el reporte al portapapeles (con respaldo sin HTTPS)."""
    try:
        escapado = _html.escape(texto)
        doc = (
            "<!DOCTYPE html><html><body style='margin:0'>"
            "<textarea id='rep-src' readonly "
            "style='position:fixed;left:-9999px;top:0'>"
            f"{escapado}</textarea>"
            "<button id='btn-copiar-reporte' onclick='copiar()' "
            "style='padding:8px 14px;border-radius:8px;border:1px solid #0D47A1;"
            "background:#0D47A1;color:#fff;font-weight:600;cursor:pointer;'>"
            "Copiar reporte</button>"
            "<script>"
            "function aviso(t){"
            "document.getElementById('btn-copiar-reporte').textContent=t;}"
            "function respaldo(el){"
            "el.select();el.setSelectionRange(0,el.value.length);"
            "try{aviso(document.execCommand('copy')?'Copiado':"
            "'No se pudo copiar: usar el botón del bloque de texto');}"
            "catch(e){aviso('No se pudo copiar: usar el botón del bloque de texto');}}"
            "function copiar(){"
            "var el=document.getElementById('rep-src');"
            "if(navigator.clipboard&&navigator.clipboard.writeText){"
            "navigator.clipboard.writeText(el.value).then("
            "function(){aviso('Copiado');},function(){respaldo(el);});}"
            "else{respaldo(el);}}"
            "</script></body></html>"
        )
        if hasattr(st, "iframe"):
            st.iframe(doc, height=52)
        else:
            from streamlit.components.v1 import html as componente
            componente(doc, height=55)
    except Exception:
        pass


def _expediente_visita(yo: dict, visita: dict, clave: str) -> None:
    """Panel de una visita: checklist, productos, acuerdos y POD (B7).

    Lo que no se reconoce contra el catálogo queda marcado ("Producto no
    reconocido") y se sugiere; NUNCA se reemplaza sin confirmación.
    """
    vid = visita["id"]
    aviso = st.session_state.pop(f"exp_msg_{clave}", None)
    if aviso:
        nivel, texto = aviso
        if nivel == "ok":
            st.success(texto)
        elif nivel == "aviso":
            st.warning(texto)
        else:
            st.info(texto)

    # --- Checklist -----------------------------------------------------
    st.markdown("**Checklist de tareas**")
    tareas = db.listar_tareas_visita(vid)
    if tareas:
        for t in tareas:
            clave_w = f"tarea_{clave}_{t['id']}"
            c1, c2 = st.columns([5, 1])
            c1.checkbox(t["nombre"], value=bool(t["hecha"]), key=clave_w,
                        on_change=_al_cambiar_tarea,
                        args=(t["id"], clave_w))
            if c2.button("Quitar", key=f"quitar_tarea_{clave}_{t['id']}",
                         width="stretch"):
                db.eliminar_tarea(t["id"])
                st.rerun()
    else:
        st.caption("Sin checklist cargado.")
    c1, c2 = st.columns(2)
    if c1.button("Agregar tareas sugeridas", width="stretch",
                 key=f"tareas_sug_{clave}"):
        nuevas = db.crear_tareas_sugeridas(vid)
        _aviso_exp(clave, "ok" if nuevas else "info",
                   f"Se agregaron {len(nuevas)} tarea(s) al checklist."
                   if nuevas else
                   "El checklist ya tenía todas las tareas sugeridas.")
        st.rerun()
    with c2.form(f"form_tarea_{clave}", clear_on_submit=True):
        nueva_tarea = st.text_input("Tarea nueva",
                                    key=f"tarea_nueva_{clave}")
        if st.form_submit_button("Agregar tarea"):
            try:
                db.registrar_tarea_visita(vid, nueva_tarea)
            except Exception as exc:
                st.error(str(exc))
            else:
                st.rerun()

    # --- Productos -----------------------------------------------------
    st.markdown("**Productos de la visita**")
    lineas = db.listar_productos_visita(vid)
    if lineas:
        for linea in lineas:
            estado = db.ETIQUETAS_ESTADO_PRODUCTO.get(
                linea["estado"], linea["estado"])
            if linea.get("producto_id") is None:
                texto = (f"{estado} — ⚠ Producto no reconocido: "
                         f"\"{linea['texto_original']}\" × "
                         f"{linea['cantidad']:g}")
            else:
                texto = f"{estado} — {linea['nombre']} × {linea['cantidad']:g}"
            c1, c2 = st.columns([5, 1])
            c1.markdown(texto)
            if c2.button("Quitar", width="stretch",
                         key=f"quitar_prod_{clave}_{linea['id']}"):
                db.eliminar_producto_visita(linea["id"])
                st.rerun()
    else:
        st.caption("Sin productos cargados.")
    with st.form(f"form_prod_{clave}", clear_on_submit=True):
        texto_prod = st.text_input(
            "Producto (como lo dicta el POD o la tienda)",
            key=f"prod_texto_{clave}")
        c1, c2 = st.columns(2)
        cantidad_prod = c1.number_input(
            "Cantidad", min_value=0.01, step=1.0, value=1.0,
            key=f"prod_cant_{clave}")
        estado_prod = c2.selectbox(
            "Estado", list(db.ESTADOS_PRODUCTO),
            format_func=lambda e: db.ETIQUETAS_ESTADO_PRODUCTO.get(e, e),
            key=f"prod_estado_{clave}")
        if st.form_submit_button("Agregar producto"):
            try:
                res = db.registrar_producto_visita(
                    vid, texto_prod, cantidad_prod, estado_prod)
            except Exception as exc:
                st.error(str(exc))
            else:
                if res["reconocido"]:
                    _aviso_exp(clave, "ok",
                               f"Producto agregado: {res['nombre']}.")
                else:
                    aviso_txt = (
                        "Producto no reconocido: se guardó el texto tal "
                        f"cual (\"{res['texto_original']}\") y queda marcado "
                        "para confirmarlo en el panel del administrador.")
                    if res["sugerencias"]:
                        aviso_txt += (" ¿Querías decir: "
                                      + ", ".join(res["sugerencias"])
                                      + "? NO se corrigió solo: lo "
                                        "confirmás vos.")
                    _aviso_exp(clave, "aviso", aviso_txt)
                st.rerun()

    # --- Acuerdos y programas ------------------------------------------
    st.markdown("**Acuerdos y programas**")
    acuerdos = db.listar_acuerdos_visita(vid)
    if acuerdos:
        for acuerdo in acuerdos:
            tipo = db.ETIQUETAS_TIPO_ACUERDO.get(acuerdo["tipo"],
                                                 acuerdo["tipo"])
            extra = ""
            if acuerdo.get("nombre_producto"):
                extra = f" ({acuerdo['nombre_producto']}"
                if acuerdo.get("cantidad") is not None:
                    extra += f" × {acuerdo['cantidad']:g}"
                extra += ")"
            elif acuerdo.get("cantidad") is not None:
                extra = f" (× {acuerdo['cantidad']:g})"
            c1, c2 = st.columns([5, 1])
            c1.markdown(f"{tipo}: {acuerdo['texto']}{extra}")
            if c2.button("Quitar", width="stretch",
                         key=f"quitar_acuerdo_{clave}_{acuerdo['id']}"):
                db.eliminar_acuerdo_visita(acuerdo["id"])
                st.rerun()
    else:
        st.caption("Sin acuerdos cargados.")
    with st.form(f"form_acuerdo_{clave}", clear_on_submit=True):
        c1, c2 = st.columns([1, 2])
        tipo_ac = c1.selectbox(
            "Tipo", list(db.TIPOS_ACUERDO),
            format_func=lambda t: db.ETIQUETAS_TIPO_ACUERDO.get(t, t),
            key=f"acuerdo_tipo_{clave}")
        texto_ac = c2.text_input("Acuerdo, programa o prueba",
                                 key=f"acuerdo_texto_{clave}")
        c3, c4 = st.columns(2)
        prod_ac = c3.text_input("Producto (opcional)",
                                key=f"acuerdo_prod_{clave}")
        cant_ac = c4.number_input("Cantidad (opcional)", min_value=0.0,
                                  step=1.0, value=0.0,
                                  key=f"acuerdo_cant_{clave}")
        if st.form_submit_button("Agregar acuerdo"):
            producto_id = None
            aviso_prod = None
            if str(prod_ac or "").strip():
                encontrado = db.buscar_producto(prod_ac)
                if encontrado:
                    producto_id = encontrado["id"]
                else:
                    aviso_prod = (
                        f"El producto \"{prod_ac.strip()}\" no está en el "
                        "catálogo: el acuerdo se guardó sin producto.")
            try:
                db.registrar_acuerdo_visita(
                    vid, tipo_ac, texto_ac, producto_id=producto_id,
                    cantidad=(cant_ac if cant_ac and cant_ac > 0 else None))
            except Exception as exc:
                st.error(str(exc))
            else:
                if aviso_prod:
                    _aviso_exp(clave, "aviso", aviso_prod)
                st.rerun()

    # --- Datos del POD --------------------------------------------------
    st.markdown("**Datos del POD**")
    pod = db.obtener_pod(vid) or {}
    st.caption(f"Fotos del POD subidas: {db.contar_recibos(vid)} "
               "(la foto se carga en «Comprobantes de entrega»).")
    with st.form(f"form_pod_{clave}"):
        c1, c2, c3 = st.columns(3)
        factura = c1.text_input(
            "N° de factura", value=pod.get("numero_factura") or "",
            key=f"pod_factura_{clave}")
        monto = c2.text_input(
            "Monto total",
            value="" if pod.get("monto") is None else f"{pod['monto']:.2f}",
            key=f"pod_monto_{clave}")
        unidades = c3.text_input(
            "Unidades",
            value="" if pod.get("unidades") is None
            else str(pod["unidades"]), key=f"pod_unidades_{clave}")
        c4, c5 = st.columns(2)
        fecha_fact = c4.text_input(
            "Fecha de factura (AAAA-MM-DD)",
            value=pod.get("fecha_factura") or "",
            key=f"pod_ff_{clave}")
        fecha_rec = c5.text_input(
            "Fecha de recibido (AAAA-MM-DD)",
            value=pod.get("fecha_recibida") or "",
            key=f"pod_fr_{clave}")
        c6, c7 = st.columns(2)
        paginas = c6.text_input(
            "Páginas subidas",
            value="" if pod.get("paginas") is None
            else str(pod["paginas"]), key=f"pod_pag_{clave}")
        paginas_fact = c7.text_input(
            "Páginas de la factura (si lo dice)",
            value="" if pod.get("paginas_factura") is None
            else str(pod["paginas_factura"]),
            key=f"pod_pagf_{clave}")
        if st.form_submit_button("Guardar datos del POD"):
            try:
                guardado = db.guardar_pod(
                    vid, factura, monto, unidades, fecha_fact,
                    fecha_rec, paginas, paginas_fact)
            except Exception as exc:
                st.error(str(exc))
            else:
                _aviso_exp(
                    clave, "ok",
                    "Datos del POD guardados."
                    if guardado else "Datos del POD borrados.")
                st.rerun()
    st.checkbox("Solo venta (no se exige POD)",
                value=bool(visita.get("solo_venta")),
                key=f"solo_venta_{clave}",
                on_change=_al_cambiar_solo_venta,
                args=(vid, f"solo_venta_{clave}"))


def vista_merch(yo: dict) -> None:
    st.title(f"Hola, {yo['nombre']}")
    hoy = db.hoy()
    ruta = db.obtener_ruta_del_dia(yo["id"], hoy)

    # ---------------- Clock in / Clock out con GPS ----------------
    st.subheader("⏰ Asistencia de hoy")
    estado = db.estado_actual(yo["id"])
    if estado == "in":
        st.success("Estás DENTRO (clock in registrado).")
    else:
        st.info("Estás FUERA (sin clock in activo).")
    coords = _coordenadas()
    precision_gps = st.session_state.get("gps_precision")
    c_in, c_out = st.columns(2)
    if c_in.button("⏰ Clock in", width="stretch"):
        if not coords:
            st.error("El GPS es obligatorio para el clock in: toca el "
                     "botón de ubicación y concede el permiso.")
        else:
            db.registrar_marcaje(yo["id"], "in", coords[0], coords[1],
                                 precision_m=precision_gps)
            st.success("Clock in registrado con GPS.")
            st.rerun()
    if c_out.button("⏱ Clock out", width="stretch"):
        if not coords:
            st.error("El GPS es obligatorio para el clock out: toca el "
                     "botón de ubicación y concede el permiso.")
        elif not _gps_fresco():
            st.warning("La ubicación en pantalla es vieja. Antes del clock "
                       "out: toca el botón de ubicación (o «Confirmar "
                       "ubicación actual») y vuelve a pulsar Clock out.")
        else:
            db.registrar_marcaje(yo["id"], "out", coords[0], coords[1],
                                 precision_m=precision_gps)
            st.success("Clock out registrado con GPS.")
            st.rerun()
    marcajes_hoy = [m for m in db.listar_marcajes(hoy)
                    if m["usuario_id"] == yo["id"]]
    if marcajes_hoy:
        with st.expander("Mis marcajes de hoy"):
            st.dataframe(pd.DataFrame([
                {"Momento": m["momento"][11:16], "Tipo": m["tipo"],
                 "Lat": m["lat"], "Lon": m["lon"]}
                for m in marcajes_hoy]))
        st.metric("Horas trabajadas hoy",
                  f"{db.horas_trabajadas(yo['id'], hoy) / 60.0:.2f} h")

    st.divider()

    # Los gastos son del DÍA, no de la ruta: se ven y se cargan aunque hoy
    # no haya ruta asignada (por ejemplo un día de viaje).
    bloque_gastos(yo, db.hoy())
    st.divider()
    bloque_pendientes(yo)
    st.divider()
    bloque_novedades(yo, db.hoy(), ruta)
    st.divider()
    bloque_correccion_hora(yo)
    st.divider()
    bloque_embarques_tienda(yo)
    st.divider()

    if ruta is None:
        st.warning("Aún no tienes ruta asignada para hoy.")
    else:
        detalle = ruta.get("tiendas_detalle") or []
        st.subheader(f"Tu ruta de hoy ({len(ruta['tiendas'])} tiendas)")
        if detalle:
            for t in detalle:
                titulo = t["direccion"] or t["numero"] or "Tienda"
                with st.expander(f"🏪 {titulo}"):
                    if t["numero"]:
                        st.write(f"**Número de tienda:** {t['numero']}")
                    if t["direccion"]:
                        st.write(f"**Dirección:** {t['direccion']}")
                    if t["accion"]:
                        st.write(f"**Acción a tomar:** {t['accion']}")
                    if t["contacto"]:
                        st.write(f"**Contacto:** {t['contacto']}")
        else:
            for t in ruta["tiendas"]:
                st.write(f"• {t}")

        # --- Llegada a la tienda y millas del día ----------------------
        # El punto lo confirma la persona: no hay rastreo en segundo plano
        # (el navegador deja de mandar ubicación al apagar la pantalla).
        st.subheader("Llegué a la tienda")
        nombres_ruta = ([t["direccion"] or t["numero"] for t in detalle]
                        if detalle else list(ruta["tiendas"]))
        visitadas = {v["tienda"] for v in db.listar_visitas(ruta["id"])}
        faltantes = [n for n in nombres_ruta if n and n not in visitadas]
        orden_siguiente = (nombres_ruta.index(faltantes[0]) + 1
                           if faltantes else None)
        millas_hoy = db.millas_del_dia(yo["id"], hoy)
        if faltantes:
            st.caption(f"Siguiente tienda: {faltantes[0]}")
        if st.button("Llegué a la tienda", type="primary", width="stretch",
                     key="btn_llegada"):
            lat_llegada, lon_llegada = coords if coords else (None, None)
            if lat_llegada is None:
                st.warning("El navegador no dio ubicación: la llegada se "
                           "guarda igual y queda marcada «sin ubicación».")
            fila_llegada = db.registrar_llegada(
                yo["id"],
                orden=orden_siguiente or (len(millas_hoy["llegadas"]) + 1),
                lat=lat_llegada, lon=lon_llegada,
                precision_m=st.session_state.get("gps_precision"))
            if fila_llegada.get("ya_registrado"):
                st.session_state["llegada_aviso"] = (
                    "La llegada a esa tienda ya estaba registrada: el punto "
                    "y el tramo no cambian (el tramo ya medido es prueba).")
            st.rerun()
        if st.session_state.pop("llegada_aviso", None):
            st.info("La llegada a esa tienda ya estaba registrada: el punto "
                    "y el tramo no cambian (el tramo ya medido es prueba).")
        if millas_hoy["llegadas"] and millas_hoy["tramos"]:
            ultimo_tramo = millas_hoy["tramos"][-1]
            st.success(f"Tramo: {ultimo_tramo['millas']:.1f} mi · "
                       f"Acumulado hoy: {ultimo_tramo['acumulado']:.1f} mi")
            st.caption("Distancia medida por calle (o estimada si el "
                       "servicio no respondió): no es el odómetro del "
                       "vehículo.")
        with st.expander("Millas del día: calcular y odómetro"):
            _form_millas(yo["id"], hoy, "merch")
        if millas_hoy["llegadas"]:
            with st.expander(f"Llegadas de hoy "
                             f"({len(millas_hoy['llegadas'])})"):
                st.dataframe(pd.DataFrame([
                    {"Hora": llegada["momento"][11:16],
                     "Orden": llegada["orden"],
                     "Tienda": llegada.get("tienda") or "(sin reporte)",
                     "GPS": ("sí" if llegada["lat"] is not None
                             else "sin ubicación")}
                    for llegada in millas_hoy["llegadas"]]))

        # --- Comprobante de entrega del próximo reporte -----------------
        # Fuera del formulario: st.file_uploader no funciona dentro de
        # st.form. La foto se comprime y queda en la base con la visita.
        st.subheader("Comprobante de entrega")
        st.caption("Foto del papel que da la tienda al recibir la "
                   "mercancía. La cámara se abre, toma la foto y se cierra "
                   "sola; se guarda dentro de la base junto con la visita.")
        pendientes = st.session_state.setdefault("recibos_pendientes", [])
        foto_nueva = capturar_foto("Foto del comprobante", "recibo_nuevo")
        if st.button("Agregar comprobante", width="stretch",
                     key="btn_agregar_recibo"):
            if foto_nueva is None:
                st.error("Toma o sube la foto del comprobante primero.")
            else:
                try:
                    pendientes.append(
                        imagenes.comprimir_recibo(foto_nueva.getvalue()))
                except Exception as exc:
                    st.error(f"No se pudo preparar la foto: {exc}")
                else:
                    st.session_state["recibos_pendientes"] = pendientes
                    st.rerun()
        if pendientes:
            st.success(f"{len(pendientes)} comprobante(s) listo(s) para la "
                       "próxima visita.")
            columnas = st.columns(min(len(pendientes), 3))
            for i, datos in enumerate(pendientes):
                with columnas[i % len(columnas)]:
                    st.image(datos, width=140)
                    if st.button("Quitar", key=f"quitar_pend_{i}",
                                 width="stretch"):
                        pendientes.pop(i)
                        st.session_state["recibos_pendientes"] = pendientes
                        st.rerun()
            if st.button("Descartar todos", key="descartar_pend",
                         width="stretch"):
                st.session_state["recibos_pendientes"] = []
                st.rerun()

        st.subheader("Registrar visita")
        # Bloque 5 (idea A): si hay una llegada sin visita, la visita queda
        # anclada a esa llegada: tienda y hora fijas, ubicación heredada.
        pendiente = db.llegada_pendiente(yo["id"], hoy)
        with st.form("visita", clear_on_submit=True):
            if pendiente is not None:
                orden_p = int(pendiente["orden"])
                tienda = (nombres_ruta[orden_p - 1]
                          if 1 <= orden_p <= len(nombres_ruta)
                          else f"Tienda {orden_p}")
                hora_llegada = pendiente["momento"][11:16]
                c1, c2 = st.columns(2)
                c1.text_input("Tienda (fijada por «Llegué»)", tienda,
                              disabled=True)
                hora_inicio = c1.text_input("Hora de inicio (fijada)",
                                            hora_llegada, disabled=True)
                hora_fin = c2.text_input("Hora de fin (HH:MM)", "10:30")
                llegada_id = pendiente["id"]
                lat, lon = pendiente["lat"], pendiente["lon"]
                st.caption("La visita hereda la ubicación de esa llegada: no "
                           "se vuelve a pedir el GPS.")
            else:
                tienda = st.selectbox("Tienda", ruta["tiendas"])
                c1, c2 = st.columns(2)
                hora_inicio = c1.text_input("Hora de inicio (HH:MM)", "09:00")
                hora_fin = c2.text_input("Hora de fin (HH:MM)", "10:30")
                llegada_id = None
                lat, lon = coords if coords else (None, None)
            tipo = st.selectbox("Tipo de visita",
                                ["Regular", "Auditoría", "Surtido",
                                 "Promoción"])
            notas = st.text_area("Notas")
            if pendientes:
                st.caption(f"Se van a guardar {len(pendientes)} "
                           "comprobante(s) con esta visita.")
            if st.form_submit_button("Guardar visita", type="primary"):
                if not (_validar_hora(hora_inicio)
                        and _validar_hora(hora_fin)):
                    st.error("Horas inválidas: usa el formato HH:MM "
                             "(por ejemplo 09:00).")
                elif db.minutos_visita({"hora_inicio": hora_inicio,
                                        "hora_fin": hora_fin}) <= 0:
                    st.error("La hora de fin debe ser distinta a la "
                             "de inicio.")
                else:
                    ya_existia = db.buscar_visita_igual(
                        ruta["id"], tienda, hora_inicio.strip(),
                        hora_fin.strip(), tipo)
                    try:
                        vid = db.registrar_visita(
                            ruta["id"], tienda, hora_inicio.strip(),
                            hora_fin.strip(), tipo, notas, lat, lon,
                            llegada_id=llegada_id)
                    except Exception as exc:
                        st.error(f"No se pudo registrar la visita: {exc}")
                        vid = None
                    if vid is not None:
                        if llegada_id is None and tienda in nombres_ruta:
                            try:
                                db.vincular_llegada(
                                    yo["id"], hoy,
                                    nombres_ruta.index(tienda) + 1, vid)
                            except Exception:
                                pass
                        guardados = 0
                        for datos in pendientes:
                            try:
                                db.crear_recibo(vid, datos)
                                guardados += 1
                            except Exception as exc:
                                st.error("La visita se guardó, pero un "
                                         f"comprobante falló: {exc}")
                        st.session_state["recibos_pendientes"] = []
                        aviso = (f" con {guardados} comprobante(s)"
                                 if guardados else " SIN comprobante")
                        origen = (" (ubicación heredada de la llegada)"
                                  if llegada_id is not None
                                  else (" con GPS" if lat else ""))
                        if ya_existia is not None:
                            st.session_state["visita_aviso"] = (
                                "info",
                                "Esa visita ya estaba registrada: no se "
                                "duplicó." + (f" Se agregaron {guardados} "
                                              "comprobante(s)."
                                              if guardados else ""))
                        else:
                            st.session_state["visita_aviso"] = (
                                "ok", f"Visita a '{tienda}' registrada"
                                      f"{origen}{aviso}.")
                        st.rerun()

        aviso_visita = st.session_state.pop("visita_aviso", None)
        if aviso_visita:
            tipo_aviso, texto_aviso = aviso_visita
            if tipo_aviso == "info":
                st.info(texto_aviso)
            else:
                st.success(texto_aviso)

        visitas = db.listar_visitas(ruta["id"])
        if visitas:
            st.subheader(f"Visitas de hoy ({len(visitas)})")
            with st.expander("Ver tabla de visitas", expanded=True):
                st.dataframe(pd.DataFrame([
                    {"Tienda": v["tienda"],
                     "Inicio": v["hora_inicio"],
                     "Fin": v["hora_fin"],
                     "Minutos": db.minutos_visita(v),
                     "Tipo": v["tipo"]} for v in visitas]))

            # --- Comprobantes ya guardados de cada visita ----------------
            st.markdown("**Comprobantes de entrega de las visitas**")
            for v in visitas:
                recibos = db.listar_recibos(v["id"])
                estado = (f"{len(recibos)} comprobante(s)"
                          if recibos else "SIN COMPROBANTE")
                with st.expander(f"{v['tienda']} · {v['hora_inicio']} · "
                                 f"{estado}"):
                    if recibos:
                        columnas = st.columns(min(len(recibos), 3))
                        for i, recibo in enumerate(recibos):
                            datos = db.obtener_imagen_recibo(recibo["id"])
                            with columnas[i % len(columnas)]:
                                if datos:
                                    st.image(datos["imagen"], width=140)
                                if st.button("Quitar",
                                             key=f"quitar_rec_{recibo['id']}",
                                             width="stretch"):
                                    db.eliminar_recibo(recibo["id"])
                                    st.rerun()
                    foto_extra = capturar_foto(
                        "Agregar otro comprobante", f"rec_{v['id']}")
                    if st.button("Agregar comprobante a esta visita",
                                 key=f"agregar_rec_{v['id']}"):
                        if foto_extra is None:
                            st.error("Toma o sube la foto primero.")
                        else:
                            try:
                                db.crear_recibo(
                                    v["id"], imagenes.comprimir_recibo(
                                        foto_extra.getvalue()))
                            except Exception as exc:
                                st.error(f"No se pudo guardar el "
                                         f"comprobante: {exc}")
                            else:
                                st.success("Comprobante guardado.")
                                st.rerun()

            # --- Hilo de sucesos por visita (bloque 5) ----------------
            st.markdown("**Sucesos de las visitas (sólo se agregan)**")
            for v in visitas:
                bloque_sucesos_visita(yo, v, f"hoy_{v['id']}")

            # --- Expediente de la visita (bloque 7) -------------------
            st.subheader("Expediente de la visita")
            st.caption("Productos con su estado, acuerdos, checklist y "
                       "datos del POD. Lo que no está en el catálogo queda "
                       "marcado: no se corrige solo.")
            visita_exp = st.selectbox(
                "Visita a completar", visitas,
                format_func=lambda v: f"{v['tienda']} · {v['hora_inicio']}",
                key="exp_visita_merch")
            _expediente_visita(yo, visita_exp, f"merch_{visita_exp['id']}")

            # --- Registrar incidencia (SIN st.form: los uploaders de
            # fotos no están permitidos dentro de forms en Streamlit)
            st.subheader("Registrar incidencia (con foto)")
            visita = st.selectbox("Visita", visitas,
                                  format_func=lambda v: v["tienda"])
            tipo = st.selectbox("Tipo de incidencia",
                                ["Dañada", "Movida", "Faltante",
                                 "Vencida", "Otra"])
            categoria_inc = st.selectbox(
                "Categoría (tipificación del bloque 7)",
                list(db.CATEGORIAS_INCIDENCIA),
                format_func=lambda c: db.ETIQUETAS_CATEGORIA_INCIDENCIA.get(
                    c, c),
                index=list(db.CATEGORIAS_INCIDENCIA).index("otro"),
                key="inc_categoria")
            sku = st.text_input("SKU")
            cantidad = st.number_input("Cantidad", min_value=1,
                                       step=1, value=1)
            descripcion = st.text_input("Descripción")
            foto = capturar_foto("Foto de la incidencia", "inc_nueva")
            if st.button("Registrar incidencia", type="primary"):
                if not sku.strip():
                    st.error("Escribe el SKU del producto.")
                else:
                    rel = None
                    if foto is not None:
                        try:
                            rel = imagenes.guardar_foto(foto.getvalue(),
                                                        "incidencias")
                        except Exception as exc:
                            st.error(f"No se pudo guardar la foto: {exc}. "
                                     "La incidencia NO se registró.")
                            rel = None
                    if foto is None or rel is not None:
                        try:
                            db.crear_incidencia(visita["id"], tipo, sku,
                                                int(cantidad), descripcion,
                                                rel, categoria=categoria_inc)
                        except Exception as exc:
                            st.error(f"No se pudo registrar la incidencia: "
                                     f"{exc}")
                        else:
                            st.success("Incidencia registrada.")
                            st.rerun()

            # --- Adjuntar foto a una incidencia existente
            incs = []
            for v in visitas:
                incs.extend(db.listar_incidencias_de_visita(v["id"]))
            if incs:
                st.subheader("Adjuntar foto a una incidencia existente")
                inc = st.selectbox(
                    "Incidencia", incs,
                    format_func=lambda i: f"{i['sku']} — {i['tipo']}")
                foto = capturar_foto("Foto para esta incidencia", "inc_extra")
                if st.button("Adjuntar foto"):
                    if foto is None:
                        st.error("Toma o sube una foto primero.")
                    else:
                        try:
                            rel = imagenes.guardar_foto(foto.getvalue(),
                                                        "incidencias")
                            db.actualizar_foto_incidencia(inc["id"], rel)
                        except Exception as exc:
                            st.error(f"No se pudo adjuntar la foto: {exc}")
                        else:
                            st.success("Foto adjuntada.")
                            st.rerun()

                # Galería de fotos propias del día
                st.subheader("Fotos de hoy")
                fotos = [i for i in incs if i["foto"]]
                if fotos:
                    with st.expander(f"Ver galería ({len(fotos)} fotos)",
                                     expanded=True):
                        columnas = st.columns(min(3, len(fotos)))
                        for col, i in zip(columnas, fotos):
                            p = imagenes.ruta_absoluta(i["foto"])
                            if p is not None and p.exists():
                                col.image(str(p),
                                          caption=f"{i['sku']} — {i['tipo']}",
                                          width="stretch")
                            else:
                                col.warning(f"Foto no encontrada: {i['foto']}")
                else:
                    st.info("Todavía no hay fotos del día.")
        else:
            st.info("Para adjuntar fotos, primero registra una visita "
                    "arriba. Las fotos van dentro de las incidencias.")

        st.subheader("Tu reporte y tus tiempos")
        modo_mio = st.radio("Qué querés ver", ["Por período", "Solo hoy"],
                            horizontal=True, key="modo_mio")
        if modo_mio == "Solo hoy":
            bloque_reporte(yo["id"], hoy)
        else:
            desde_m, hasta_m = selector_periodo("mio")
            bloque_periodo(yo["id"], desde_m, hasta_m, clave="mio")

        st.divider()
        bloque_credito_tienda(yo, ruta)

        st.divider()
        bloque_sucesos_anteriores(yo)

    if st.button("Cerrar sesión"):
        _cerrar_sesion()


def _cerrar_sesion() -> None:
    """Cierra la sesión y revoca el token de este dispositivo."""
    try:
        from componentes.cookies import cookie_accion
        token = st.session_state.pop("token_sesion", None)
        if token:
            db.revocar_sesion_por_token(token)
        cookie_accion("borrar", key="cookie_borrar")
    except Exception:
        pass
    st.session_state.pop("usuario", None)
    st.rerun()


def _sembrar_admin_inicial() -> None:
    """Crea el administrador inicial cuando la base arranca vacía.

    En un despliegue nuevo (servidor sin archivo de base) las tablas se
    crean solas al primer acceso, pero no hay ningún usuario: nadie podría
    entrar. Si la base está vacía y existe MERCH_ADMIN_PASSWORD —por
    variable de entorno o por los secretos de Streamlit—, se siembra el
    admin. Sin esa clave no hace nada: nunca se inventa una contraseña.
    """
    try:
        if db.listar_usuarios():
            return
        # Se aceptan los dos nombres usados en el proyecto: el de la nube
        # (MERCH_ADMIN_PASSWORD en los Secretos de Streamlit) y el del
        # instalador local (ADMIN_PASSWORD en .streamlit/secrets.toml).
        clave = (os.environ.get("MERCH_ADMIN_PASSWORD")
                 or os.environ.get("ADMIN_PASSWORD"))
        if not clave:
            for nombre in ("MERCH_ADMIN_PASSWORD", "ADMIN_PASSWORD"):
                try:
                    valor = st.secrets.get(nombre)
                except Exception:
                    valor = None
                if valor:
                    clave = valor
                    break
        if clave:
            db.init_db(clave)
    except Exception:
        # Si falla el sembrado, la app debe seguir mostrando el login.
        pass


# -------------------------------------------------------------- main
def bloque_mi_cuenta(yo: dict) -> None:
    """Permite a cualquier usuario cambiar su propia contraseña.

    Está en la barra lateral para que no ocupe lugar en el trabajo diario,
    pero quede a mano cuando alguien entra por primera vez con una clave
    genérica y necesita poner la suya.
    """
    with st.sidebar:
        with st.expander("Mi cuenta"):
            st.caption(f"{yo['nombre']} · {yo['rol']}")
            with st.form("form_mi_clave", clear_on_submit=True):
                actual = st.text_input("Contraseña actual", type="password")
                nueva = st.text_input("Contraseña nueva", type="password",
                                      help="Mínimo 8 caracteres.")
                repetir = st.text_input("Repetir la nueva", type="password")
                if st.form_submit_button("Cambiar contraseña"):
                    if db.autenticar(yo["usuario"], actual) is None:
                        st.error("La contraseña actual no es correcta.")
                    elif nueva != repetir:
                        st.error("La contraseña nueva no coincide.")
                    else:
                        try:
                            db.cambiar_password(yo["id"], nueva)
                        except ValueError as exc:
                            st.error(str(exc))
                        except Exception as exc:
                            st.error(f"No se pudo cambiar: {exc}")
                        else:
                            st.success("Contraseña cambiada. Anotala.")
            # Dispositivos con la sesión guardada (bloque 7.1)
            try:
                sesiones = db.listar_sesiones_usuario(yo["id"])
            except Exception:
                sesiones = []
            activas = [s for s in sesiones if not s["revocado"]]
            if activas:
                st.caption(f"Dispositivos con sesión abierta: "
                           f"{len(activas)}")
                for s in activas:
                    etiqueta = s.get("dispositivo") or "dispositivo"
                    ultimo = (s.get("ultimo_uso") or s.get("creado") or "")
                    c1, c2 = st.columns([4, 1])
                    c1.write(f"• {etiqueta[:40]} · {ultimo[:10]}")
                    if c2.button("Revocar", key=f"rev_{s['id']}"):
                        db.revocar_sesion(s["id"])
                        st.rerun()


def _es_error_de_conexion(exc: Exception) -> bool:
    """¿Falla la base, o es un error de la app?"""
    nombre = type(exc).__name__
    texto = str(exc).lower()
    return (nombre in ("OperationalError", "InterfaceError",
                       "ConnectionError", "TimeoutError")
            or "connection" in texto or "timeout" in texto
            or "server closed" in texto or "terminating" in texto)


def _vista_con_rescate(yo: dict) -> None:
    """Dibuja la vista del usuario y, si la base no responde, avisa sin romper.

    La app pasa por una base remota: la red puede fallar. Antes eso mostraba
    una pantalla de error roja y parecía que la app se rompió. Ahora se dice
    qué pasa y se ofrece reintentar, sin perder la sesión.
    """
    try:
        if yo["rol"].lower() == "admin":
            vista_admin(yo)
        else:
            vista_merch(yo)
    except Exception as exc:
        if not _es_error_de_conexion(exc):
            raise
        st.warning("Se perdió la conexión con la base de datos. "
                   "Esto es de red, no se perdió nada de lo que registraste.")
        st.caption(f"Detalle técnico: {type(exc).__name__}")
        if st.button("Reintentar", type="primary"):
            st.rerun()
        st.info("Si sigue igual, revisá la conexión a internet del teléfono. "
                "Los datos que ya estaban guardados siguen en la base.")


def main() -> None:
    _sembrar_admin_inicial()
    with st.sidebar:
        st.toggle("🌙 Modo oscuro", key="oscuro",
                  help="Cambia la apariencia a colores oscuros.")
        st.caption("📱 Optimizado para celulares y tablets")
    _inyectar_estilos()
    if "usuario" not in st.session_state:
        # Sesión persistente: se lee la cookie primero del lado del
        # servidor (st.context.cookies) y, si no, con el componente propio.
        token = None
        try:
            token = (st.context.cookies or {}).get("glcd_sesion")
        except Exception:
            token = None
        if not token:
            try:
                from componentes.cookies import cookie_accion
                lectura = cookie_accion("leer", key="cookie_leer")
                if isinstance(lectura, dict):
                    token = lectura.get("token")
            except Exception:
                pass
        if token:
            try:
                us = db.sesion_valida(token)
                if us is not None:
                    st.session_state["usuario"] = us
                    st.session_state["token_sesion"] = token
                    st.rerun()
            except Exception:
                pass
        iniciar_sesion()
        return
    yo = st.session_state["usuario"]
    bloque_mi_cuenta(yo)
    bloque_nota_rapida(yo)
    _vista_con_rescate(yo)


main()
