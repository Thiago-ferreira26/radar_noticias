"""Painel TV Wind Nordeste — app próprio no Streamlit Cloud (mesmo repositório do Radar).

    streamlit run wind_tv.py
Abre direto os slides em tela cheia de pages/wind.py (a mesma página que o Radar mostra em /wind).
Com st.navigation, a pasta pages/ (páginas do Radar) não entra neste app. Não usa banco nem Secrets.
"""
import streamlit as st

st.navigation(
    [st.Page("pages/wind.py", title="Painel TV Wind Nordeste", icon="🌬️", default=True)],
    position="hidden",
).run()
