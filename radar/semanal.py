"""Resumo semanal do Radar (pedido da Inteligência de Mercado): notícias por vertical e oportunidades no Bitrix.

Semana = segunda a domingo, no fuso do painel. Duas medidas de oportunidade, porque respondem perguntas diferentes:
  * leads enviados na semana: atividade dos executivos (crm_leads.sent_at dentro da semana);
  * notícias da semana que viraram lead: conversão da "safra" de notícias da semana (enviadas em qualquer data).
Conta só o que o executivo vê no painel: notícias com relação com a Cordeiro (demanda ≠ "Não") e sem repetidas.
Só lê o banco; não grava nada.
"""
from __future__ import annotations

import io
import re
from datetime import date, timedelta

import pandas as pd

from . import config
from .classify import norm

VERTICAIS = ["Energia", "Infraestrutura", "Mineração"]
NOME_VERTICAL = {"Energia": "Energia", "Infraestrutura": "Infraestrutura", "Minerais": "Mineração"}
# Paleta categórica validada (slots 1–3 da referência de dataviz), na ordem fixa das verticais.
CORES = {"Energia": "#257de0", "Infraestrutura": "#f47230", "Mineração": "#00b894"}
EOLICA = re.compile(r"\b(?:eolic|aerogerador|parques? eolico|pas eolicas)")


def inicio_semana(d: date) -> date:
    return d - timedelta(days=d.weekday())


def rotulo(inicio: date) -> str:
    fim = inicio + timedelta(days=6)
    return f"{inicio:%d/%m} a {fim:%d/%m/%Y}"


def _dia_local(serie: pd.Series) -> pd.Series:
    """Data local (fuso do painel) de timestamps ISO com ou sem offset."""
    ts = pd.to_datetime(serie, errors="coerce", format="mixed", utc=False)
    out = []
    for t in ts:
        if pd.isna(t):
            out.append(None)
            continue
        t = t.tz_localize(config.TZ) if t.tzinfo is None else t.tz_convert(config.TZ)
        out.append(t.date())
    return pd.Series(out, index=serie.index, dtype="object")


def noticias(all_news: pd.DataFrame) -> pd.DataFrame:
    """Notícias visíveis no painel, com semana, vertical (nome de exibição) e marca de eólica."""
    df = all_news[all_news["relevante"] & ~all_news["repetida"]].copy()
    df["dia"] = pd.to_datetime(df["collected_day"], errors="coerce").dt.date
    df = df[df["dia"].notna()]
    df["semana"] = df["dia"].map(inicio_semana)
    df["vert"] = df["vertical"].map(NOME_VERTICAL).fillna("Outras")
    texto = (df["title"].fillna("") + " " + df["summary"].fillna("")).map(norm)
    df["eolica"] = (df["vert"] == "Energia") & texto.str.contains(EOLICA)
    return df


def leads(leads_df: pd.DataFrame, all_news: pd.DataFrame) -> pd.DataFrame:
    """Leads enviados com sucesso, com semana do envio, vertical e semana de coleta da notícia de origem."""
    df = leads_df[leads_df["status"] == "ok"].copy()
    if df.empty:
        return df.assign(semana=[], vert=[], executivo=[], semana_noticia=[])
    df["dia"] = _dia_local(df["sent_at"])
    df = df[df["dia"].notna()]
    df["semana"] = df["dia"].map(inicio_semana)
    info = all_news.set_index("id")[["vertical", "collected_day"]]
    nid = pd.to_numeric(df["news_id"], errors="coerce")
    vert = nid.map(info["vertical"]).map(NOME_VERTICAL)
    cod = df["obra_cod"].fillna("")
    vert = vert.where(~(cod.str.startswith("IM-MG-") | cod.str.startswith("IM-PA-")), "Mineração")  # abas MG/Carajás
    df["vert"] = vert.fillna("Sem vertical")
    dia_noticia = pd.to_datetime(nid.map(info["collected_day"]), errors="coerce").dt.date
    df["semana_noticia"] = dia_noticia.map(lambda d: inicio_semana(d) if isinstance(d, date) else None)
    df["executivo"] = df["assigned_name"].fillna("(sem responsável)").str.title()
    return df


def por_semana(nws: pd.DataFrame, lds: pd.DataFrame, hoje: date | None = None) -> pd.DataFrame:
    """Uma linha por semana (mais recente em cima), da primeira semana com notícias até a atual."""
    hoje = hoje or config.today()
    atual = inicio_semana(hoje)
    primeira = min([s for s in [nws["semana"].min() if len(nws) else None,
                                lds["semana"].min() if len(lds) else None] if s] or [atual])
    linhas = []
    s = atual
    while s >= primeira:
        n = nws[nws["semana"] == s]
        lw = lds[lds["semana"] == s] if len(lds) else lds
        convertidas = int(lds.loc[lds["semana_noticia"] == s, "news_id"].nunique()) if len(lds) else 0
        quentes = int(n["faixa"].isin(["Quente", "Morna"]).sum()) if "faixa" in n else 0
        linha = {
            "inicio": s, "Semana": rotulo(s) + (" (em andamento)" if s == atual else ""),
            "Notícias": len(n),
            **{v: int((n["vert"] == v).sum()) for v in VERTICAIS},
            "Eólicas (em Energia)": int(n["eolica"].sum()),
            "Quente ou Morna": quentes,
            "Leads enviados na semana": len(lw),
            **{f"Leads {v}": int((lw["vert"] == v).sum()) if len(lw) else 0 for v in VERTICAIS},
            "Executivos que enviaram": int(lw["executivo"].nunique()) if len(lw) else 0,
            "Notícias da semana que viraram lead": convertidas,
        }
        linha["Conversão"] = (convertidas / len(n)) if len(n) else 0.0
        linhas.append(linha)
        s -= timedelta(days=7)
    return pd.DataFrame(linhas)


def por_executivo(lds: pd.DataFrame, semanas: list[date]) -> pd.DataFrame:
    """Leads enviados por executivo em cada semana (colunas = semanas, mais recente à esquerda) e total."""
    if lds.empty:
        return pd.DataFrame(columns=["Executivo", "Total"])
    tab = (lds[lds["semana"].isin(semanas)].groupby(["executivo", "semana"]).size()
           .unstack(fill_value=0).reindex(columns=semanas, fill_value=0))
    tab.columns = [f"{s:%d/%m}" for s in semanas]
    tab["Total"] = tab.sum(axis=1)
    tab = tab[tab["Total"] > 0].sort_values("Total", ascending=False)
    return tab.reset_index().rename(columns={"executivo": "Executivo"})


def lista_leads(lds: pd.DataFrame, all_news: pd.DataFrame) -> pd.DataFrame:
    """Lista dos leads enviados (para o Excel e para conferência)."""
    if lds.empty:
        return pd.DataFrame()
    titulo = pd.to_numeric(lds["news_id"], errors="coerce").map(all_news.set_index("id")["title"])
    return pd.DataFrame({
        "Semana do envio": lds["semana"].map(rotulo), "Enviado em": lds["dia"].map(lambda d: f"{d:%d/%m/%Y}"),
        "Executivo": lds["executivo"], "Vertical": lds["vert"],
        "Notícia / oportunidade": titulo.fillna(lds["obra_cod"].fillna("")), "Lead Bitrix": lds["lead_id"],
    }).sort_values("Enviado em", key=lambda s: pd.to_datetime(s, format="%d/%m/%Y"), ascending=False)


def excel(semanas: pd.DataFrame, executivos: pd.DataFrame, lista: pd.DataFrame) -> bytes:
    buf = io.BytesIO()
    tab = semanas.drop(columns=["inicio"]).copy()
    tab["Conversão"] = (tab["Conversão"] * 100).round(1)
    tab = tab.rename(columns={"Conversão": "Conversão (%)"})
    with pd.ExcelWriter(buf, engine="openpyxl") as xw:
        tab.to_excel(xw, sheet_name="Por semana", index=False)
        executivos.to_excel(xw, sheet_name="Por executivo", index=False)
        lista.to_excel(xw, sheet_name="Leads enviados", index=False)
        for ws in xw.book.worksheets:
            for col in ws.columns:
                largura = max(len(str(c.value or "")) for c in col)
                ws.column_dimensions[col[0].column_letter].width = min(60, max(10, largura + 2))
            ws.freeze_panes = "B2"
    return buf.getvalue()
