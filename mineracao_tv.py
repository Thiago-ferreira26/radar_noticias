"""Painel TV Mineração Norte e Sudeste — app próprio no Streamlit Cloud (mesmo repositório do Radar).

    streamlit run mineracao_tv.py
Abre direto os slides em tela cheia de pages/mineracao.py (a mesma página que o Radar mostra em
/mineracao). Com st.navigation, a pasta pages/ (páginas do Radar) não entra neste app. Não usa
banco nem Secrets.
"""
import streamlit as st

st.navigation(
    [st.Page("pages/mineracao.py", title="Painel TV Mineração", icon="⛏️", default=True)],
    position="hidden",
).run()
