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
        linha["% de envio"] = pct(len(lw), len(n))  # leads enviados na semana ÷ notícias da semana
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


def excel(semanas: pd.DataFrame, executivos: pd.DataFrame, lista: pd.DataFrame,
          verticais: pd.DataFrame | None = None) -> bytes:
    buf = io.BytesIO()
    tab = semanas.drop(columns=["inicio"]).copy()
    for c in ("Conversão", "% de envio"):
        if c in tab:
            tab[c] = (tab[c] * 100).round(1)
    tab = tab.rename(columns={"Conversão": "Conversão (%)", "% de envio": "% de envio (%)"})
    exe = executivos.map(lambda x: int(x) if isinstance(x, str) and x.isdigit() else x)  # números voltam a ser número
    with pd.ExcelWriter(buf, engine="openpyxl") as xw:
        tab.to_excel(xw, sheet_name="Por semana", index=False)
        if verticais is not None:
            vt = verticais.copy()
            for c in [c for c in vt.columns if c.startswith("% ")]:
                vt[c] = (vt[c] * 100).round(1)
            vt.to_excel(xw, sheet_name="Por vertical", index=False)
        exe.to_excel(xw, sheet_name="Por executivo", index=False)
        lista.to_excel(xw, sheet_name="Leads enviados", index=False)
        for ws in xw.book.worksheets:
            for col in ws.columns:
                largura = max(len(str(c.value or "")) for c in col)
                ws.column_dimensions[col[0].column_letter].width = min(60, max(10, largura + 2))
            ws.freeze_panes = "B2"
    return buf.getvalue()


def pct(parte: float, todo: float) -> float:
    """Percentual de envio (0–1); 0 quando não há notícias."""
    return (parte / todo) if todo else 0.0


def fmt_pct(v: float) -> str:
    return f"{v * 100:.1f}%".replace(".", ",")


def por_vertical(nws: pd.DataFrame, lds: pd.DataFrame, semana: date | None = None) -> pd.DataFrame:
    """Notícias, leads enviados ao Bitrix e % de envio por vertical — na semana pedida e em todo o período.

    % de envio = leads enviados ÷ notícias (mesma vertical, mesmo período; o lead conta na semana em que foi enviado).
    """
    nw = nws[nws["semana"] == semana] if semana is not None else nws.iloc[0:0]
    lw = lds[lds["semana"] == semana] if (semana is not None and len(lds)) else lds.iloc[0:0]
    extras = [v for v in (lds["vert"].unique() if len(lds) else []) if v not in VERTICAIS]
    linhas = []
    for v in VERTICAIS + sorted(extras) + ["Total"]:
        sel_n = (lambda d: d) if v == "Total" else (lambda d, v=v: d[d["vert"] == v])
        sel_l = (lambda d: d) if v == "Total" else (lambda d, v=v: d[d["vert"] == v])
        n_s, l_s = len(sel_n(nw)), len(sel_l(lw))
        n_t, l_t = len(sel_n(nws)), len(sel_l(lds))
        linhas.append({"Vertical": v,
                       "Notícias na semana": n_s, "Enviados ao Bitrix na semana": l_s, "% de envio na semana": pct(l_s, n_s),
                       "Notícias (todo o período)": n_t, "Enviados ao Bitrix (todo o período)": l_t,
                       "% de envio (todo o período)": pct(l_t, n_t)})
    return pd.DataFrame(linhas)


def executivo_com_totais(executivos: pd.DataFrame, semanas_df: pd.DataFrame) -> pd.DataFrame:
    """Tabela por executivo + linhas de total: leads enviados, notícias geradas e % de envio por semana (texto)."""
    sem = semanas_df.set_index(semanas_df["inicio"].map(lambda d: f"{d:%d/%m}"))
    cols = [c for c in executivos.columns if c not in ("Executivo", "Total")]
    enviados = {c: int(sem.at[c, "Leads enviados na semana"]) for c in cols}
    geradas = {c: int(sem.at[c, "Notícias"]) for c in cols}
    tot_e, tot_g = sum(enviados.values()), sum(geradas.values())
    out = executivos.astype({c: object for c in cols + ["Total"]}).copy()
    out = pd.concat([out, pd.DataFrame([
        {"Executivo": "Total enviado ao Bitrix", **enviados, "Total": tot_e},
        {"Executivo": "Notícias geradas", **geradas, "Total": tot_g},
        {"Executivo": "% de envio", **{c: fmt_pct(pct(enviados[c], geradas[c])) for c in cols},
         "Total": fmt_pct(pct(tot_e, tot_g))},
    ])], ignore_index=True)
    return out.astype({c: str for c in cols + ["Total"]})


def leads_do_executivo(lds: pd.DataFrame, all_news: pd.DataFrame, executivo: str,
                       semana: date | None = None) -> pd.DataFrame:
    """Leads enviados ao Bitrix por um executivo (opcionalmente só numa semana de envio), do mais recente ao mais antigo."""
    sel = lds[lds["executivo"] == executivo]
    if semana is not None:
        sel = sel[sel["semana"] == semana]
    if sel.empty:
        return pd.DataFrame()
    sel = sel.sort_values("sent_at", ascending=False)
    info = all_news.set_index("id")
    nid = pd.to_numeric(sel["news_id"], errors="coerce")
    cod = sel["obra_cod"].fillna("").astype(str)
    titulo = nid.map(info["title"]).fillna(cod.map(lambda c: ("Minas Gerais · " if c.startswith("IM-MG-")
                                                              else "Carajás · " if c.startswith("IM-PA-")
                                                              else "Mapa de Obras · ") + c if c else ""))
    col = lambda c: nid.map(info[c]) if c in info else pd.Series([None] * len(sel), index=sel.index)
    return pd.DataFrame({
        "Enviado em": sel["dia"].map(lambda d: f"{d:%d/%m/%Y}"),
        "Semana do envio": sel["semana"].map(rotulo),
        "Vertical": sel["vert"],
        "Notícia / oportunidade": titulo,
        "Nota": col("nota"),
        "Faixa": col("faixa"),
        "Notícia (link)": sel["news_url"].where(sel["news_url"].fillna("").str.startswith("http"), None),
        "lead_id": sel["lead_id"],
    }).reset_index(drop=True)
