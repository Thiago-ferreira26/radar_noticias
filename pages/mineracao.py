"""Painel TV Mineração Norte e Sudeste — slides em tela cheia para a TV (rota /mineracao).

    http://<servidor>:8501/mineracao
Cronograma das oportunidades de mineração de 2027 no Pará e no Sudeste, empresas de cada mês,
detalhe de cada oportunidade (ativos e % de clientes Cordeiro), frota da Unidade Norte em janeiro
e pipeline do Mapa da Mina. Os dados vêm de radar/mineracao_dados.json, gerado por
scripts/atualizar_mineracao_tv.py a partir do relatório, sem o faturamento do Protheus
(o repositório é público).
"""
from __future__ import annotations

import json
from pathlib import Path

import streamlit as st
import streamlit.components.v1 as components

from radar.ui import NO_TRANSLATE_JS

st.set_page_config(page_title="Painel TV Mineração Norte e Sudeste", page_icon="📺", layout="wide",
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
dados = (raiz / "mineracao_dados.json").read_text(encoding="utf-8")
page = ((raiz / "mineracao_tv.html").read_text(encoding="utf-8")
        .replace("__NO_TRANSLATE__", NO_TRANSLATE_JS)
        .replace("__D__", json.dumps(json.loads(dados), ensure_ascii=False).replace("</", "<\\/")))
components.html(page, height=1080, scrolling=False)
