"""Painel TV Wind Nordeste — slides em tela cheia para a TV (rota /wind).

    http://<servidor>:8501/wind
Cronograma das oportunidades de eólico e energia de 2027, empresas de cada mês, detalhe de cada
oportunidade (torres e % já atendido pela Cordeiro), frota Wind de janeiro e idade dos parques.
Os dados vêm de radar/wind_dados.json, gerado por scripts/atualizar_wind_tv.py a partir do
relatório Wind Nordeste, sem faturamento do Protheus nem CNPJs (o repositório é público).
"""
from __future__ import annotations

import json
from pathlib import Path

import streamlit as st
import streamlit.components.v1 as components

from radar.ui import NO_TRANSLATE_JS

st.set_page_config(page_title="Painel TV Wind Nordeste", page_icon="📺", layout="wide",
                   initial_sidebar_state="collapsed")

# Esconde toda a interface do Streamlit e estica os slides para a tela inteira.
st.markdown(
    """<style>
    header, footer, [data-testid="stHeader"], [data-testid="stToolbar"], [data-testid="stSidebar"],
    [data-testid="stSidebarCollapsedControl"], [data-testid="stDecoration"], [data-testid="stStatusWidget"]{display:none !important;}
    html, body, .stApp, [data-testid="stAppViewContainer"]{background:#020a1c !important; overflow:hidden !important;}
    .block-container{padding:0 !important; max-width:100% !important;}
    iframe{position:fixed !important; inset:0 !important; width:100vw !important; height:100vh !important;
      border:0 !important; z-index:1000;}
    </style>""",
    unsafe_allow_html=True,
)

raiz = Path(__file__).resolve().parent.parent / "radar"
dados = json.loads((raiz / "wind_dados.json").read_text(encoding="utf-8"))
js = lambda o: json.dumps(o, ensure_ascii=False).replace("</", "<\\/")  # noqa: E731
page = ((raiz / "wind_tv.html").read_text(encoding="utf-8")
        .replace("__NO_TRANSLATE__", NO_TRANSLATE_JS)
        .replace("__D__", js(dados["D"]))
        .replace("__SV__", js(dados["SV"])))
components.html(page, height=1080, scrolling=False)
