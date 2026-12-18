"""Painel Streamlit do Radar Cordeiro. Lê o SQLite alimentado pelo scheduler.

    streamlit run app.py
"""
from __future__ import annotations

import re
from datetime import date, timedelta

import pandas as pd
import streamlit as st

from radar import auth, carajas, cnpj, config, crm, db, dossier, export, icp, images, minas, score, semanal, ui
from radar.collector import add_from_url, run_collection, set_nota_manual, set_sem_relacao
from radar.classify import CATEGORIES, has_relation

st.set_page_config(page_title="Radar Cordeiro", page_icon="📡", layout="wide")
st.markdown(ui.CSS, unsafe_allow_html=True)
ui.disable_browser_translation()  # evita o erro "removeChild" causado pelo tradutor automático do navegador
try:
    db.init_db()
except db.DatabaseConnectionError as exc:  # Supabase configurado, mas inacessível: mostra o motivo e para
    st.error("**Banco de dados indisponível**\n\n" + str(exc).replace("\n", "  \n"))
    st.caption("Confira SUPABASE_DB_URL em Settings → Secrets (Streamlit Cloud) ou no .env e recarregue a página.")
    st.stop()
if flash := st.session_state.pop("crm_flash", None):  # resultado do último envio ao Bitrix
    st.toast(flash)

POT_RANK = {p: i for i, p in enumerate(ui.POTENTIALS)}


def html(markup: str) -> None:
    st.markdown(markup, unsafe_allow_html=True)


@st.cache_data(ttl=60, show_spinner=False)
def load_news() -> pd.DataFrame:
    df = db.read_sql("SELECT * FROM news ORDER BY collected_at DESC")
    df["pot_rank"] = df["potential"].map(POT_RANK).fillna(9)
    df["sort_date"] = df["published_at"].fillna(df["collected_at"])
    df["uf_list"] = df["ufs"].fillna("").str.split(",")
    df["relevante"] = df["demand"].map(has_relation).astype(bool)
    df["repetida"] = df["duplicate_of"].notna() if "duplicate_of" in df else False  # mesma notícia em outro site
    df["antiga"] = df["antiga"].fillna(0).astype(bool) if "antiga" in df else False  # já enviada em newsletter
    df["lead_im"] = [ui.im_code(r) for r in df.to_dict("records")]
    # Ficha do executivo: pesquisada (importada da newsletter) ou preliminar gerada pelo roteiro padrão.
    researched = dossier.get_dossiers()
    accounts = dossier.get_accounts()
    fichas = [dossier.dossier_for(r, researched) for r in df.to_dict("records")]
    df["ficha"] = fichas
    df["ficha_texto"] = [dossier.as_text(r, f, accounts) for r, f in zip(df.to_dict("records"), fichas)]
    df["entrada"] = [f.get("priority") for f in fichas]
    df["fase"] = [f.get("phase") for f in fichas]
    df["executor"] = [f.get("executor") for f in fichas]
    df["ficha_origem"] = [f.get("origin") for f in fichas]
    # Nota 0–10: chance de a notícia virar relacionamento e demanda (radar/score.py).
    cfg_now = config.load_config()
    w = score.weights(cfg_now)
    notas = [score.score(r, f, cfg_now, w) for r, f in zip(df.to_dict("records"), fichas)]
    df["nota"] = [n["nota"] for n in notas]
    df["faixa"] = [n["faixa"] for n in notas]
    df["motivos"] = [n["motivos"] for n in notas]
    df["icp"] = [n["icp"]["perfil"] for n in notas]  # perfil de cliente ideal (radar/icp.py)
    df["icp_seg"] = [n["icp"]["segmento"] for n in notas]
    df["icp_acionar"] = [n["icp"]["acionar"] for n in notas]
    df["icp_motivo"] = [n["icp"]["motivo"] for n in notas]
    imgs = images.images_by_news()
    df["images"] = [imgs.get(i, []) for i in df["id"]]
    return df


@st.cache_data(ttl=60, show_spinner=False)
def load_accounts() -> dict:
    return dossier.get_accounts()


@st.cache_data(ttl=30, show_spinner=False)
def load_sent() -> dict:
    return crm.sent_by_news()


@st.cache_data(ttl=30, show_spinner=False)
def load_sent_mg() -> dict:
    return crm.sent_by_obra()  # oportunidades de Minas: obra_cod = código IM-MG-…


@st.cache_data(ttl=30, show_spinner=False)
def load_leads() -> pd.DataFrame:
    return db.read_sql("SELECT * FROM crm_leads ORDER BY sent_at DESC")


@st.cache_data(ttl=30, show_spinner=False)
def load_runs(limit: int = 50) -> pd.DataFrame:
    return db.read_sql("SELECT * FROM runs ORDER BY id DESC LIMIT ?", (limit,))


def refresh() -> None:
    load_news.clear()
    load_runs.clear()
    load_accounts.clear()
    load_sent.clear()
    load_sent_mg.clear()
    load_leads.clear()


CARDS_PER_ROW = 3
DAY_LIMIT = 12  # cards por tema na Visão do dia antes do botão "Mostrar todas"


@st.cache_data(ttl=86400, show_spinner=False)
def lookup_cnpj(numero: str) -> dict:
    return cnpj.resumo(cnpj.consultar(numero))


def company_lookup(key: str) -> dict | None:
    """Consulta do CNPJ da empresa (OpenCNPJ) dentro do botão do Bitrix. Devolve o resumo a incluir no lead."""
    st.markdown("**Empresa do lead (CNPJ)**")
    c_in, c_bt = st.columns([3, 1.4], vertical_alignment="bottom")
    numero = c_in.text_input("CNPJ da empresa", placeholder="00.000.000/0000-00", key=f"{key}_cnpj")
    res_key = f"{key}_cnpj_res"
    if c_bt.button("Consultar", key=f"{key}_cnpj_go", width="stretch", disabled=not numero.strip()):
        try:
            st.session_state[res_key] = lookup_cnpj(cnpj.limpar_cnpj(numero))
        except (ValueError, LookupError) as exc:
            st.session_state.pop(res_key, None)
            st.warning(str(exc))
        except Exception:  # rede ou API fora do ar
            st.session_state.pop(res_key, None)
            st.warning("Não foi possível consultar o CNPJ agora (OpenCNPJ indisponível). Tente de novo em instantes.")
    res = st.session_state.get(res_key)
    if not res:
        st.caption("Opcional: informe o CNPJ do dono da obra ou da executora para levar os dados cadastrais ao lead.")
        return None
    html(ui.company_card(res))
    return res if st.checkbox("Incluir os dados da empresa no lead", value=True, key=f"{key}_cnpj_inc") else None


def crm_button(r: dict, key: str, sent: dict | None, send=None) -> None:
    """Botão do card: escolher o usuário do Bitrix, confirmar e criar o lead (crm.lead.add).
    send(user, empresa): envio próprio (oportunidades de Minas); sem ele, envia a notícia r."""
    label = f"✓ Enviado ao Bitrix · {sent['assigned_name']}" if sent else "Enviar para o Bitrix"
    with st.popover(label, width="stretch"):
        if sent:
            st.caption(f"Já enviado em {ui.fmt_date(sent['sent_at'], True)} para **{sent['assigned_name']}** "
                       f"(lead #{sent['lead_id']}). Enviar de novo cria outro lead.")
        if not crm.is_configured():
            st.warning("Configure BITRIX_WEBHOOK_URL no .env (ou em Secrets no Streamlit Cloud).")
            return
        user = st.selectbox("Responsável no Bitrix", crm.users(), index=None, format_func=lambda u: u["nome"],
                            placeholder="Selecione o usuário", key=f"{key}_user")
        st.caption(f"Título do lead: {r['title'][:120]}")
        empresa = company_lookup(key)
        if st.button("Confirmar envio", type="primary", disabled=user is None, key=f"{key}_send", width="stretch"):
            with st.spinner("Enviando ao Bitrix…"):
                res = send(user, empresa) if send else crm.send_lead(r, r["ficha"], user, empresa=empresa)
            if res["ok"]:
                # Recarrega a página para o card já mostrar o ID do lead e o responsável.
                st.session_state["crm_flash"] = f"✅ {res['message']}"
                load_sent.clear()
                load_sent_mg.clear()
                load_leads.clear()
                st.rerun()
            else:
                st.toast(f"❌ Não foi possível enviar: {res['message']}")
                st.error(res["message"])


def render_cards(df: pd.DataFrame, new_day: str | None = None, limit: int | None = None, key: str = "c") -> None:
    rows = (df.head(limit) if limit else df).to_dict("records")
    accounts = load_accounts()
    sent = load_sent()
    for start in range(0, len(rows), CARDS_PER_ROW):
        cols = st.columns(CARDS_PER_ROW, gap="small")
        for col, r in zip(cols, rows[start:start + CARDS_PER_ROW]):
            with col:
                s = sent.get(r["id"])
                html(ui.card(r, is_new=(new_day is not None and r["collected_day"] == new_day),
                             ficha_html=ui.ficha(r, r["ficha"], accounts, r["ficha_texto"]), images=r["images"],
                             crm_html=ui.crm_block(s, crm.lead_url(s["lead_id"]) if s else None)))
                crm_button(r, f"{key}_crm_{r['id']}", s)
                if auth.is_admin():
                    nota_control(r, f"{key}_nota_{r['id']}")
                    relation_button(r, f"{key}_rel_{r['id']}")


MG_FILTERS = {"Todas": lambda o: True, "Prioridade alta": lambda o: o.get("pr") == 1,
              "Até 150 km": lambda o: (o.get("km") or 0) <= 150, "Obras": lambda o: o.get("t") == "Obra",
              "Paradas": lambda o: o.get("t") == "Parada"}
MG_TAG = {1: ("#f7e6cf", "#a1441f"), 2: ("#e0ecea", "#1f5f5a"), 3: ("#e2e8e5", "#51615c")}
MG_TIPO = {"Obra": "Obra: implantação ou expansão de planta; o guindaste fica meses na montagem.",
           "Parada": "Parada: manutenção programada de uma planta em operação; serviço curto e intenso, com data marcada."}
MG_POLO = {"Quadrilátero Sul": "parte sul do Quadrilátero Ferrífero (Ouro Branco, Congonhas, Jeceaba, Ouro Preto), "
                               "a até ~40 km de Ouro Branco",
           "Quadrilátero": "Quadrilátero Ferrífero, a principal região de minério de ferro de MG (Mariana, Itabira, "
                           "Barão de Cocais)",
           "Vale do Aço": "região siderúrgica de Ipatinga, Timóteo e Coronel Fabriciano",
           "Médio Espinhaço": "região de Conceição do Mato Dentro (minério do Minas-Rio)",
           "Alto Paranaíba": "região de Araxá e Serra do Salitre (nióbio, fosfato e fertilizantes)",
           "Vale do Jequitinhonha": "nordeste de MG, região do lítio (Itinga e Araçuaí)"}


def render_mg_ops(ops: list[dict]) -> None:
    """Oportunidades de Minas Gerais como cards do painel, com o botão "Enviar para o Bitrix"."""
    from html import escape

    html('<div id="mg-ops-anchor" style="margin:22px 0 4px"><h2 style="margin:0 0 6px;font-size:clamp(22px,2.8vw,30px)">'
         'Oportunidades para acionar</h2><p style="color:#51615c;margin:0;max-width:75ch;font-size:15px">'
         'Mineradoras e siderúrgicas de MG com obra, expansão ou parada em 2027. Distâncias rodoviárias aproximadas '
         'a partir de Ouro Branco. Use “Enviar para o Bitrix” para criar o lead.</p></div>')
    with st.expander("O que significam as etiquetas dos cards (prioridade, tipo e polo)?"):
        st.markdown(
            "- **Prioridade:** *alta* = obra ou parada perto de Ouro Branco e com janela em 2027 (acionar já); "
            "*média* = boa chance, mas falta confirmar a janela ou fica mais longe; *acompanhar* = longe ou ainda sem data.\n"
            + "".join(f"- **{t}** — {d.split(': ', 1)[1]}\n" for t, d in MG_TIPO.items())
            + "- **Polo** = região de Minas onde fica a oportunidade:\n"
            + "".join(f"    - *{p}*: {d}\n" for p, d in MG_POLO.items())
            + "- **Frota sugerida (Pecém):** estimativa preliminar a partir da frota do Pecém e do tipo de serviço; "
              "confirmar com o plano de içamento (pesos, raios e acesso) antes da proposta.")
    # Empresa: escolhida aqui ou com um clique na linha do tempo / no radar (o iframe aciona este filtro)
    emp = st.pills("Empresa", [o["e"] for o in ops], key="mg_emp",
                   help="Clique numa empresa (aqui, na linha do tempo ou no radar) para ver só ela. "
                        "Clique de novo para ver todas.")
    # Animação 3D da demanda: a da empresa escolhida (ou a escolhida na lista, quando nenhuma está marcada)
    alvo = emp or st.selectbox("Animação 3D: escolha a oportunidade", [o["e"] for o in ops], key="mg_video")
    o_v = next(o for o in ops if o["e"] == alvo)
    html(f'<h3 style="margin:14px 0 2px;font-size:20px">Como seria a demanda: {escape(alvo)} (animação 3D)</h3>'
         '<p style="color:#51615c;margin:0 0 8px;font-size:14px">Do Pecém até a obra: guindaste sugerido, o içamento, '
         'o apoio, a janela e quem acionar. Use ❚❚ para pausar e clique na barra para avançar.</p>')
    import streamlit.components.v1 as components
    components.html(minas.video_page(o_v), height=minas.VIDEO_HEIGHT, scrolling=False)
    if emp:
        shown = [o for o in ops if o["e"] == emp]
    else:
        flt = st.segmented_control("Filtrar oportunidades", list(MG_FILTERS), default="Todas", key="mg_filter",
                                   label_visibility="collapsed") or "Todas"
        shown = [o for o in ops if MG_FILTERS[flt](o)]
    if not shown:
        st.caption("Nenhuma oportunidade neste filtro.")
        return
    sent = load_sent_mg()
    for start in range(0, len(shown), CARDS_PER_ROW):
        cols = st.columns(CARDS_PER_ROW, gap="small")
        for col, o in zip(cols, shown[start:start + CARDS_PER_ROW]):
            bg, fg = MG_TAG.get(o.get("pr"), MG_TAG[3])
            tag = ('<span title="{4}" style="font-size:12.5px;padding:3px 9px;border-radius:6px;background:{0};'
                   'color:{1};font-weight:{2};cursor:help">{3}</span>')
            row = lambda label, value: (f'<dt style="color:#51615c">{label}</dt><dd style="margin:0">{escape(value)}</dd>'
                                        if value else "")
            fontes = " · ".join(f'<a href="{escape(u)}" target="_blank" rel="noopener" style="color:#1f5f5a">'
                                f'{escape(n)} ↗</a>' for n, u in o.get("src") or [])
            s = sent.get(o["im"])
            with col, st.container(border=True):
                html(
                    '<div style="display:flex;flex-wrap:wrap;gap:6px">'
                    + tag.format(bg, fg, 600, escape(o["prioridade"]), "Prioridade da oportunidade")
                    + tag.format("#e2e8e5", "#51615c", 400, escape(o.get("t") or ""),
                                 escape(MG_TIPO.get(o.get("t"), "")))
                    + tag.format("#e2e8e5", "#51615c", 400, escape(o.get("polo") or ""),
                                 escape("Polo: " + MG_POLO.get(o.get("polo"), o.get("polo") or "")))
                    + f'</div><div style="font-size:12px;color:#51615c;margin-top:8px">LEAD IM '
                    f'<code style="background:#f7e6cf;color:#16211f;padding:2px 6px;border-radius:5px">{escape(o["im"])}</code></div>'
                    f'<h3 style="margin:6px 0 2px;font-size:17px;line-height:1.25">{escape(o["e"])}</h3>'
                    f'<div style="font-size:13.5px;color:#51615c">{escape(o.get("p") or "")} · {escape(o.get("c") or "")} · '
                    f'{escape(o["distancia"])}</div>'
                    '<dl style="margin:10px 0 0;display:grid;grid-template-columns:7.5em minmax(0,1fr);gap:4px 10px;'
                    'font-size:13.5px">'
                    + row("Situação", o.get("st")) + row("Demanda", o.get("eq"))
                    + row("Frota sugerida (Pecém)", o.get("gs")) + row("Quem acionar", o.get("q"))
                    + row("Janela 2027", o.get("janela")) + "</dl>"
                    + (f'<p style="margin:10px 0 0;font-size:13px">{fontes}</p>' if fontes else "")
                    + (ui.crm_block(s, crm.lead_url(s["lead_id"])) if s else "")
                )
                crm_button({"title": f"[{o['im']}] {o['e']} — {o.get('p')}"}, f"mg_crm_{o['im']}", s,
                           send=lambda user, empresa, o=o: crm.send_mg_lead(o, user, empresa=empresa))


PA_FILTERS = {"Todos": lambda o: True, "Muito alta e alta": lambda o: (o.get("prioridade") or 9) <= 2,
              "Cobre": lambda o: "Cobre" in (o.get("mineral") or ""),
              "Obras": lambda o: o.get("tipo") in ("Obra", "Emergencial", "Expansão"),
              "Paradas e ramp-up": lambda o: o.get("tipo") in ("Parada", "Ramp-up"),
              "Longo prazo": lambda o: o.get("prioridade") == 4}


def render_pa_ops(ops: list[dict], feed: pd.DataFrame) -> None:
    """Aba Carajás: novidades da watchlist (cards do feed) e os projetos como cards com o botão do Bitrix."""
    from html import escape

    html('<h2 style="margin:22px 0 4px;font-size:clamp(20px,2.4vw,26px)">Novidades da watchlist no feed</h2>'
         '<p style="color:#51615c;margin:0 0 8px;font-size:14px">Notícias com gatilho que a revisão de segunda '
         'incluiu no feed (marca “Watchlist Carajás”). Também aparecem na Visão do dia.</p>')
    if feed.empty:
        st.caption("Nenhuma novidade com gatilho incluída ainda. A primeira revisão automática roda na segunda.")
    else:
        render_cards(feed, limit=9, key="pa")

    html('<h2 style="margin:26px 0 4px;font-size:clamp(20px,2.4vw,26px)">Projetos monitorados</h2>'
         '<p style="color:#51615c;margin:0 0 8px;font-size:14px;max-width:75ch">Os 11 projetos da watchlist, '
         'com situação, demanda provável para a Cordeiro e quem acionar. Use “Enviar para o Bitrix” para criar o lead.</p>')
    flt = st.segmented_control("Filtrar projetos", list(PA_FILTERS), default="Todos", key="pa_filter",
                               label_visibility="collapsed") or "Todos"
    shown = [o for o in ops if PA_FILTERS[flt](o)]
    if not shown:
        st.caption("Nenhum projeto neste filtro.")
        return
    sent = load_sent_mg()  # mesmo registro por código (obra_cod = IM-PA-…)
    row = lambda label, value: (f'<dt style="color:#51615c">{label}</dt><dd style="margin:0">{escape(value)}</dd>'
                                if value else "")
    tag = ('<span style="font-size:12.5px;padding:3px 9px;border-radius:6px;background:{0};color:{1};'
           'font-weight:{2}">{3}</span>')
    for start in range(0, len(shown), CARDS_PER_ROW):
        cols = st.columns(CARDS_PER_ROW, gap="small")
        for col, o in zip(cols, shown[start:start + CARDS_PER_ROW]):
            bg, fg = carajas.PR_CORES.get(o.get("prioridade"), carajas.PR_CORES[4])
            fontes = " · ".join(f'<a href="{escape(u)}" target="_blank" rel="noopener" style="color:#1f5f5a">'
                                f'{escape(n)} ↗</a>' for n, u in o.get("fontes") or [])
            s = sent.get(o["im"])
            with col, st.container(border=True):
                html(
                    '<div style="display:flex;flex-wrap:wrap;gap:6px">'
                    + tag.format(bg, fg, 600, escape(o["prioridade_txt"]))
                    + tag.format("#e2e8e5", "#51615c", 400, escape(o.get("tipo") or ""))
                    + tag.format("#e2e8e5", "#51615c", 400, escape(o.get("mineral") or ""))
                    + f'</div><div style="font-size:12px;color:#51615c;margin-top:8px">LEAD IM '
                    f'<code style="background:#f7e6cf;color:#16211f;padding:2px 6px;border-radius:5px">{escape(o["im"])}</code></div>'
                    f'<h3 style="margin:6px 0 2px;font-size:17px;line-height:1.25">{escape(o["projeto"])}</h3>'
                    f'<div style="font-size:13.5px;color:#51615c">{escape(o.get("empresa") or "")} · '
                    f'{escape(o.get("municipio") or "")} (PA) · {escape(o.get("fase") or "")}</div>'
                    '<dl style="margin:10px 0 0;display:grid;grid-template-columns:7.5em minmax(0,1fr);gap:4px 10px;'
                    'font-size:13.5px">'
                    + row("Situação", o.get("situacao")) + row("Demanda", o.get("demanda"))
                    + row("Quem acionar", o.get("quem_acionar")) + row("Próximo gatilho", o.get("proximo_gatilho"))
                    + row("Início → fim", o.get("janela")) + "</dl>"
                    + (f'<p style="margin:10px 0 0;font-size:13px">{fontes}</p>' if fontes else "")
                    + (ui.crm_block(s, crm.lead_url(s["lead_id"])) if s else "")
                )
                crm_button({"title": f"[{o['im']}] {o['empresa']} — {o['projeto']}"}, f"pa_crm_{o['im']}", s,
                           send=lambda user, empresa, o=o: crm.send_pa_lead(o, user, empresa=empresa))


def nota_control(r: dict, key: str) -> None:
    """Administrador: define a nota da notícia à mão (prevalece sobre o cálculo) ou volta ao cálculo."""
    manual = r.get("nota_manual")
    has_manual = manual is not None and manual == manual  # NaN = sem nota manual
    label = f"Nota ajustada: {manual:.1f}".replace(".", ",") if has_manual else "Ajustar nota"
    with st.popover(label, width="stretch"):
        value = st.number_input("Nota (0 a 10)", 0.0, 10.0, float(manual if has_manual else r.get("nota") or 0),
                                step=0.5, format="%.1f", key=f"{key}_v")
        c1, c2 = st.columns(2)
        if c1.button("Salvar nota", key=f"{key}_save", type="primary", width="stretch"):
            set_nota_manual(int(r["id"]), value)
            refresh()
            st.session_state["crm_flash"] = f"⭐ Nota ajustada para {value:.1f}.".replace(".", ",", 1)
            st.rerun()
        if has_manual and c2.button("Usar cálculo", key=f"{key}_auto", width="stretch",
                                    help="Remove a nota manual e volta à nota calculada pelas regras."):
            set_nota_manual(int(r["id"]), None)
            refresh()
            st.session_state["crm_flash"] = "↩️ A notícia voltou à nota calculada."
            st.rerun()


def relation_button(r: dict, key: str) -> None:
    """Administrador: tira do painel a notícia sem relação com a Cordeiro (ou devolve, no Histórico)."""
    marked = bool(r.get("sem_relacao"))
    label = "Devolver ao painel" if marked else "Sem relação com a Cordeiro"
    if st.button(label, key=key, width="stretch", type="tertiary",
                 help=None if marked else "Oculta a notícia de vez (a reclassificação não a traz de volta)."):
        set_sem_relacao(int(r["id"]), on=not marked)
        refresh()
        st.session_state["crm_flash"] = ("↩️ Notícia devolvida ao painel." if marked
                                         else "🚫 Notícia marcada como sem relação e retirada do painel.")
        st.rerun()


VERTICALS = ["Energia", "Minerais", "Infraestrutura"]
# Atalhos: os mesmos critérios dos indicadores "Novos hoje" e "Alta prioridade" do topo.
HIGHLIGHTS = ["Novas hoje", "Alta prioridade"]
HIGHLIGHT_COLORS = {"Novas hoje": "#1f5f5a", "Alta prioridade": "#c9761a"}
PRAZOS = ["Curto", "Médio", "Longo", "A confirmar"]
UF_PRIORITY = ["CE", "PA", "NE", "BR"]
FILTER_SUFFIXES = ("q", "d", "v", "p", "n", "icp", "pz", "c", "uf", "fase", "exec")
NOTA_LABELS = {"Quente": "Quente (8–10)", "Morna": "Morna (6–7,9)", "Fria": "Fria (4–5,9)", "Baixa": "Baixa (< 4)"}


def prazo_tier(value) -> str:
    m = re.match(r"^(Curto|Médio|Longo)", str(value or "").strip())
    return m.group(1) if m else "A confirmar"


def prazo_label(tier: str) -> str:
    y = config.today().year
    hint = {"Curto": f"{y}–{y + 1}", "Médio": f"{y + 2}–{y + 3}", "Longo": f"{y + 4}+"}.get(tier)
    return f"{tier} ({hint})" if hint else tier


def chip_row(label: str, options: list, key: str, fmt=None, dots: dict | None = None, big: bool = False):
    """Linha de chips no estilo da newsletter: rótulo em caixa alta à esquerda, chips à direita."""
    c_label, c_chips = st.columns([1.15, 8.85], vertical_alignment="center")
    css = ""
    if dots:  # bolinha colorida antes de cada chip, na ordem das opções
        size = 8 if big else 7
        css += (f".st-key-{key} button p::before{{content:'';display:inline-block;width:{size}px;height:{size}px;"
                "border-radius:50%;margin-right:6px;vertical-align:middle;}")
        css += "".join(f".st-key-{key} button:nth-of-type({i}) p::before{{background:{dots.get(o, '#7c8b86')};}}"
                       for i, o in enumerate(options, 1))
    if big:  # chips de Vertical: maiores, condensados e em caixa alta
        css += (f".st-key-{key} button p{{font-family:'IBM Plex Sans Condensed';font-weight:700;font-size:13.5px;"
                f"text-transform:uppercase;letter-spacing:.03em;}}"
                f".st-key-{key} button{{padding:6px 18px !important;border-width:1.5px !important;}}")
    # O <style> vai junto do rótulo para não criar um bloco (e espaçamento) a mais na página.
    c_label.markdown(f'<style>{css}</style><span class="rc-chiprow-label">{label}</span>', unsafe_allow_html=True)
    return c_chips.pills(label, options, selection_mode="multi", key=key, format_func=fmt,
                         label_visibility="collapsed") or []


def clear_filters(key: str) -> None:
    """Volta todos os filtros da barra ao estado inicial (atribuir o vazio também reseta o visual dos chips)."""
    empty = {"q": "", "fase": "Todas as fases", "exec": "Todas as situações"}
    for suffix in FILTER_SUFFIXES:
        st.session_state[f"{key}_{suffix}"] = empty.get(suffix, [])


def newsletter_filters(df: pd.DataFrame, key: str) -> pd.DataFrame:
    """Barra de filtros da newsletter: busca, vertical, potencial, prazo, categoria, região, fase,
    empresa executora e o botão "Baixar Excel organizado" (exporta o resultado filtrado)."""
    c_q, c_clear = st.columns([8.5, 1.5], vertical_alignment="bottom")
    q = c_q.text_input("Buscar", placeholder="Buscar por palavra-chave, empresa, projeto ou Lead IM (ex.: IM-2026-0003)…", key=f"{key}_q",
                       label_visibility="collapsed")
    c_clear.button("Limpar filtros", key=f"{key}_clear", on_click=clear_filters, args=(key,), type="tertiary")

    destaques = chip_row("Destaques", HIGHLIGHTS, f"{key}_d", dots=HIGHLIGHT_COLORS, big=True)
    verts = chip_row("Vertical", VERTICALS, f"{key}_v", dots=ui.VERT_COLORS, big=True)
    pots = chip_row("Potencial", ui.POTENTIALS, f"{key}_p")
    html(ui.criteria())
    notas = chip_row("Nota", list(NOTA_LABELS), f"{key}_n", fmt=NOTA_LABELS.get, dots=ui.NOTA_COLORS)
    html(ui.nota_criteria(score.weights(cfg)))
    perfis = chip_row("Perfil ICP", icp.PERFIS, f"{key}_icp", dots=icp.CORES)
    html(ui.icp_criteria())
    prazos = chip_row("Prazo da demanda", PRAZOS, f"{key}_pz", fmt=prazo_label)
    present = set(df["category"].dropna())
    cats = [c for c in CATEGORIES if c in present] + sorted(present - set(CATEGORIES))
    sel_cats = chip_row("Categoria", cats, f"{key}_c", dots=ui.CAT_COLORS)
    ufs_present = {u for lst in df["uf_list"] for u in lst if u}
    ufs = ([u for u in UF_PRIORITY if u in ufs_present]
           + sorted(ufs_present - set(UF_PRIORITY), key=lambda u: ui.UF_LABEL.get(u, u)))
    sel_ufs = chip_row("Região", ufs, f"{key}_uf", fmt=lambda u: ui.UF_LABEL.get(u, u))

    html('<hr class="rc-sep">')
    c1, c2, c3, c4, c5 = st.columns([1.3, 3.2, 1.5, 3.2, 2], vertical_alignment="center")
    c1.markdown("**Fase do projeto**")
    fase = c2.selectbox("Fase do projeto", ["Todas as fases"] + sorted(df["fase"].dropna().unique()),
                        key=f"{key}_fase", label_visibility="collapsed")
    c3.markdown("**Empresa executora**")
    executor = c4.selectbox("Empresa executora", ["Todas as situações"] + sorted(df["executor"].dropna().unique()),
                            key=f"{key}_exec", label_visibility="collapsed")

    if q:
        text = (df["lead_im"] + " " + df["title"].fillna("") + " " + df["summary"].fillna("") + " "
                + df["source"].fillna(""))
        df = df[text.str.contains(q, case=False, regex=False)]
    if "Novas hoje" in destaques:
        df = df[df["collected_day"] == config.today().isoformat()]
    if "Alta prioridade" in destaques:
        df = df[df["potential"].isin(["Muito Alto", "Alto"])]
    if verts:
        df = df[df["vertical"].isin(verts)]
    if pots:
        df = df[df["potential"].isin(pots)]
    if notas:
        df = df[df["faixa"].isin(notas)]
    if perfis:
        df = df[df["icp"].isin(perfis)]
    if prazos:
        df = df[df["prazo"].map(prazo_tier).isin(prazos)]
    if sel_cats:
        df = df[df["category"].isin(sel_cats)]
    if sel_ufs:
        # astype(bool): com df vazio, apply devolve uma série "object" e o pandas a trataria como lista de
        # colunas (resultado sem colunas → KeyError 'potential' adiante); como bool, é sempre um filtro.
        df = df[df["uf_list"].apply(lambda lst: any(u in lst for u in sel_ufs)).astype(bool)]
    if fase != "Todas as fases":
        df = df[df["fase"] == fase]
    if executor != "Todas as situações":
        df = df[df["executor"] == executor]

    c5.download_button(
        "Baixar Excel organizado",
        data=lambda d=df: export.workbook_bytes(list(zip(d.to_dict("records"), d["ficha"])), load_accounts()),
        file_name=f"radar-cordeiro-{today_key}.xlsx",
        mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        key=f"{key}_xlsx", disabled=df.empty, width="stretch", on_click="ignore",
    )
    html('<hr class="rc-sep">')
    return df



@st.dialog("Fontes de dados", width="large")
def sources_dialog() -> None:
    """Lista dos portais de onde vieram as notícias do painel (sem detalhes de como foram buscadas)."""
    from urllib.parse import urlsplit

    if not len(news):
        st.caption("Nenhuma notícia no painel ainda.")
        return
    sites = (news.assign(site=news["url"].map(lambda u: "{0.scheme}://{0.netloc}".format(urlsplit(u or ""))))
             .groupby("source").agg(n=("id", "count"), site=("site", "first"))
             .sort_values(["n"], ascending=False).reset_index())
    st.caption(f"{len(sites)} portais com notícias no painel ({len(news)} notícias).")
    rows = "".join(
        f'<a class="rc-src" href="{ui.h(r.site)}" target="_blank" rel="noopener">'
        f'<span>{ui.h(r.source)}</span><small>{r.n} notícia{"s" if r.n > 1 else ""}</small></a>'
        for r in sites.itertuples())
    html('<style>.rc-src{display:flex;justify-content:space-between;align-items:center;gap:12px;'
         'background:#e3e8e6;border-radius:8px;padding:8px 12px;margin:0 0 6px;color:#1f5c52!important;'
         'font-weight:600;text-decoration:none!important}.rc-src:hover{background:#d3dcd9}'
         '.rc-src small{color:#6b7a76;font-weight:400;white-space:nowrap;text-decoration:none!important}</style>' + rows)


# ------------------------------------------------------------------ cabeçalho
all_news = load_news()
# Notícias sem relação com a Cordeiro (demanda "Não") ficam fora das telas; o Histórico do admin pode mostrá-las.
# Exceção: as já enviadas na newsletter aparecem todas em "Mais antigas", mesmo com demanda "Não".
news = all_news[(all_news["relevante"] | all_news["antiga"]) & ~all_news["repetida"]]
n_sem_relacao = int((~all_news["relevante"]).sum()) if len(all_news) else 0
n_repetidas = int((all_news["relevante"] & all_news["repetida"]).sum()) if len(all_news) else 0
runs = load_runs()
today_key = config.today().isoformat()
cfg = config.load_config()
exa_limit = cfg["exa"]["limite_diario"]
exa_today = db.exa_used(today_key)
fc_limit = int(cfg["firecrawl"].get("limite_diario", 10))
fc_today = db.api_used("firecrawl", today_key)
finished = runs[runs["finished_at"].notna()]
last_update = ui.fmt_date(finished.iloc[0]["finished_at"], with_time=True) if len(finished) else "—"

is_admin = auth.is_admin()
stats = [
    (f"{len(news)}", "Monitorados", False),
    (f"{int(news['potential'].isin(['Muito Alto', 'Alto']).sum())}", "Alta prioridade", False),
    (f"{int((news['collected_day'] == today_key).sum())}", "Novos hoje", False),
]
if is_admin:  # uso da cota do Exa: só na visão de administrador
    stats.append((f"{exa_today}/{exa_limit}", "Buscas Exa hoje", True))
    stats.append((f"{fc_today['used']}/{fc_limit}", "Buscas Firecrawl hoje", True))
stats.append((last_update, "Última atualização", False))
html(ui.header(stats))
c_tv, c_src, c_wind, c_admin = st.columns([3, 2, 3, 2], vertical_alignment="center")
c_tv.page_link("pages/tv.py", label="Abrir Modo TV (carrossel: notícias Quente e Morna)", icon="📺")
c_wind.page_link("pages/wind.py", label="Painel TV Wind Nordeste (oportunidades 2027)", icon="🌬️")
c_wind.page_link("pages/mineracao.py", label="Painel TV Mineração Norte e Sudeste (2027)", icon="⛏️")
if c_src.button("🔍 Fontes de dados", key="open_sources", width="stretch"):
    sources_dialog()
with c_admin:
    auth.login_widget()
html(ui.about(news["source"].value_counts().head(12).index.tolist() if len(news) else []))
st.write("")

# Executivos veem a Visão do dia e o Resumo semanal; Histórico, Coleta e logs e Configuração são da visão de administrador.
# A aba Minas Gerais aparece para todos; o link ?aba=minas abre o painel direto nela.
MG_TAB, PA_TAB, SEM_TAB = "Minas Gerais", "Carajás", "Resumo semanal"
_aba = str(st.query_params.get("aba", "")).lower()
_mg_default = {"minas": MG_TAB, "carajas": PA_TAB, "semanal": SEM_TAB}.get(_aba)
if is_admin:
    tab_day, tab_hist, tab_leads, tab_sem, tab_run, tab_cfg, tab_mg, tab_pa = st.tabs(
        ["Visão do dia", "Histórico", "Leads enviados", SEM_TAB, "Coleta e logs", "Configuração", MG_TAB, PA_TAB],
        default=_mg_default)
else:
    tab_day, tab_sem, tab_mg, tab_pa = st.tabs(["Visão do dia", SEM_TAB, MG_TAB, PA_TAB], default=_mg_default)

with tab_pa:
    import streamlit.components.v1 as components

    _pa_ops = carajas.load()
    components.html(carajas.page(_pa_ops), height=carajas.HEIGHT, scrolling=False)
    _pa_feed = news[news["signal_type"].fillna("").str.startswith(carajas.FEED_TAG)].sort_values(
        "collected_at", ascending=False)
    render_pa_ops(_pa_ops, _pa_feed)
    st.html(carajas.footer())

with tab_mg:
    import streamlit.components.v1 as components

    components.html(minas.page("topo"), height=minas.HEIGHT["topo"], scrolling=False)
    render_mg_ops(minas.load_ops())
    components.html(minas.page("base"), height=minas.HEIGHT["base"], scrolling=False)

# ------------------------------------------------------------------ visão do dia
with tab_day:
    if news.empty:
        html(ui.empty("Nenhuma notícia na base ainda. Execute a primeira coleta na aba “Coleta e logs”."))
    else:
        # "Mais recentes" = tudo o que ainda não foi enviado; "Maior potencial" = última coleta;
        # "Mais antigas" = já enviadas em newsletter; "Todas" = painel inteiro.
        current = news[~news["antiga"]]
        days = sorted(current["collected_day"].unique(), reverse=True) or [today_key]
        day = today_key if today_key in days else days[0]
        label = "hoje" if day == today_key else "última coleta com resultados"
        c_cap, c_ord = st.columns([3, 1], vertical_alignment="center")
        n_day = int((current["collected_day"] == day).sum())
        totals = {"Mais recentes": len(current), "Maior nota": len(current), "Maior potencial": n_day, "Mais antigas": int(news["antiga"].sum()),
                  "Todas": len(news)}
        order = c_ord.selectbox("Ordenar", list(totals), format_func=lambda o: f"{o} ({totals[o]})",
                                key="day_order", label_visibility="collapsed")
        if order == "Mais antigas":
            c_cap.caption(f"Notícias já enviadas na newsletter ({int(news['antiga'].sum())}), agrupadas por tema, "
                          "das mais antigas para as mais novas.")
            base = news[news["antiga"]]
        elif order == "Todas":
            c_cap.caption(f"Todas as notícias do painel ({len(news)}), agrupadas por tema, das mais novas para as "
                          "mais antigas.")
            base = news
        elif order == "Maior nota":
            c_cap.caption(f"Notícias ainda não enviadas na newsletter ({len(current)}), agrupadas por tema, da maior "
                          "para a menor nota (chance de virar relacionamento e demanda).")
            base = current
        elif order == "Mais recentes":
            c_cap.caption(f"Notícias coletadas pelo Radar e ainda não enviadas na newsletter ({len(current)}), "
                          "agrupadas por tema, das mais novas para as mais antigas.")
            base = current
        else:
            c_cap.caption(f"Notícias coletadas em **{ui.fmt_date(day)}** ({label}), agrupadas por tema e ordenadas por "
                          "potencial.")
            base = current[current["collected_day"] == day]
        df_day = newsletter_filters(base, "day")
        n_low = int((df_day["potential"] == "Baixo").sum())
        if n_low and st.toggle(f"Ocultar potencial Baixo ({n_low})", value=True, key="day_hide_low"):
            df_day = df_day[df_day["potential"] != "Baixo"]
        if order == "Maior potencial":
            df_day = df_day.sort_values(["pot_rank", "sort_date"], ascending=[True, False])
        elif order == "Maior nota":
            df_day = df_day.sort_values(["nota", "sort_date"], ascending=[False, False])
        else:
            df_day = df_day.sort_values("sort_date", ascending=order == "Mais antigas")
        if df_day.empty:
            html(ui.empty("Nenhuma notícia para os filtros escolhidos."))
        ordered = CATEGORIES + sorted(set(df_day["category"].dropna()) - set(CATEGORIES))
        for cat in ordered:
            group = df_day[df_day["category"] == cat]
            if group.empty:
                continue
            html(ui.section_title(cat, len(group), ui.CAT_COLORS.get(cat)))
            # Página leve: as principais de cada tema (já ordenadas por potencial) e o resto sob demanda.
            show_all = st.session_state.get(f"day_all_{cat}", False)
            render_cards(group if show_all else group.head(DAY_LIMIT), new_day=day, key="day")
            if len(group) > DAY_LIMIT:
                label = "Mostrar menos" if show_all else f"Mostrar todas as {len(group)} notícias de {cat}"
                st.button(label, key=f"day_more_{cat}", type="tertiary",
                          on_click=lambda k=f"day_all_{cat}": st.session_state.update({k: not st.session_state.get(k, False)}))

# ------------------------------------------------------------------ resumo semanal
def _barras_semana(dados: pd.DataFrame, cor, titulo_y: str, empilhar: bool):
    """Barras por semana (mais antiga à esquerda), com dica ao passar o mouse; um único eixo."""
    import altair as alt

    base = alt.Chart(dados).encode(
        x=alt.X("rotulo:N", sort=None, title=None, axis=alt.Axis(labelAngle=0, labelColor="#51615c", tickColor="#d5dcd8",
                                                                  domainColor="#d5dcd8")),
        y=alt.Y("valor:Q", title=titulo_y, stack="zero" if empilhar else None,
                axis=alt.Axis(gridColor="#e6ebe9", domain=False, ticks=False, labelColor="#51615c",
                              titleColor="#51615c", tickMinStep=1)),
        tooltip=[alt.Tooltip("semana:N", title="Semana"), alt.Tooltip("serie:N", title="Série"),
                 alt.Tooltip("valor:Q", title="Quantidade")],
    )
    marca = base.mark_bar(cornerRadiusTopLeft=4, cornerRadiusTopRight=4, stroke="#ffffff", strokeWidth=2)
    if cor is None:
        return marca.encode(color=alt.value("#1f5f5a")).properties(height=260)
    return marca.encode(color=alt.Color("serie:N", title=None, sort=list(cor),
                                        scale=alt.Scale(domain=list(cor), range=list(cor.values())),
                                        legend=alt.Legend(orient="top", labelColor="#16211f")),
                        order=alt.Order("ordem:Q")).properties(height=260)


with tab_sem:
    _nws = semanal.noticias(all_news)
    _lds = semanal.leads(load_leads(), all_news)
    _sem = semanal.por_semana(_nws, _lds)
    st.markdown("#### Resumo semanal: notícias por vertical e oportunidades no Bitrix")
    st.caption("Semana de segunda a domingo. Conta só as notícias que aparecem no painel (com relação com a Cordeiro, "
               "sem repetidas). **Leads enviados na semana** mostra a atividade dos executivos; **notícias que viraram "
               "lead** mostra quantas notícias daquela semana foram enviadas ao Bitrix, em qualquer data depois.")
    _opcoes = list(range(len(_sem)))
    _i = st.selectbox("Semana", _opcoes, format_func=lambda k: _sem.iloc[k]["Semana"], key="sem_semana",
                      index=1 if len(_sem) > 1 else 0)  # padrão: a última semana fechada
    _w = _sem.iloc[_i]
    _p = _sem.iloc[_i + 1] if _i + 1 < len(_sem) else None

    def _delta(col):
        return None if _p is None else int(_w[col] - _p[col])

    _m = st.columns(6)
    _m[0].metric("Notícias", int(_w["Notícias"]), _delta("Notícias"), border=True)
    for _c, _v in zip(_m[1:4], semanal.VERTICAIS):
        _c.metric(_v, int(_w[_v]), _delta(_v), border=True)
    _m[4].metric("Leads enviados", int(_w["Leads enviados na semana"]), _delta("Leads enviados na semana"), border=True)
    _m[5].metric("Notícias que viraram lead", f"{int(_w['Notícias da semana que viraram lead'])} "
                 f"({_w['Conversão'] * 100:.1f}%)".replace(".", ","), border=True)
    st.caption(f"Variação em relação à semana anterior. Das {int(_w['Notícias'])} notícias, "
               f"{int(_w['Eólicas (em Energia)'])} são de eólica (dentro de Energia) e {int(_w['Quente ou Morna'])} "
               f"têm nota Quente ou Morna. {int(_w['Executivos que enviaram'])} executivo(s) enviaram leads na semana.")

    _hist = _sem.iloc[::-1].head(52).copy()  # mais antiga à esquerda
    _hist["rotulo"] = _hist["inicio"].map(lambda d: f"{d:%d/%m}")
    _g1, _g2 = st.columns(2)
    with _g1:
        st.markdown("**Notícias por semana e vertical**")
        _d1 = _hist.melt(id_vars=["rotulo", "Semana"], value_vars=semanal.VERTICAIS, var_name="serie", value_name="valor")
        _d1["ordem"] = _d1["serie"].map({v: k for k, v in enumerate(semanal.VERTICAIS)})
        st.altair_chart(_barras_semana(_d1.rename(columns={"Semana": "semana"}), semanal.CORES, "Notícias", True),
                        width="stretch")
    with _g2:
        st.markdown("**Leads enviados ao Bitrix por semana**")
        import altair as alt
        _d2 = pd.DataFrame({"rotulo": _hist["rotulo"], "semana": _hist["Semana"], "serie": "Leads enviados",
                            "valor": _hist["Leads enviados na semana"], "noticias": _hist["Notícias"],
                            "pct": _hist["% de envio"].map(semanal.fmt_pct)})
        _d2["qtd"] = [str(v) if v else "" for v in _d2["valor"]]
        _d2["pct_rot"] = [p if v else "" for v, p in zip(_d2["valor"], _d2["pct"])]
        _b2 = _barras_semana(_d2, None, "Leads", False).encode(
            tooltip=[alt.Tooltip("semana:N", title="Semana"), alt.Tooltip("valor:Q", title="Enviados ao Bitrix"),
                     alt.Tooltip("noticias:Q", title="Notícias da semana"), alt.Tooltip("pct:N", title="% de envio")])
        _t2 = alt.Chart(_d2).encode(
            x=alt.X("rotulo:N", sort=None),
            y=alt.Y("valor:Q", scale=alt.Scale(domainMax=max(1, int(_d2["valor"].max())) * 1.35, nice=False)))
        _q2 = _t2.mark_text(baseline="bottom", dy=-16, fontSize=12, fontWeight=700, color="#16211f").encode(text="qtd:N")
        _p2 = _t2.mark_text(baseline="bottom", dy=-3, fontSize=10, color="#51615c").encode(text="pct_rot:N")
        st.altair_chart(_b2 + _q2 + _p2, width="stretch")
        st.caption("Rótulo: quantidade enviada ao Bitrix (% de envio = enviados na semana ÷ notícias da semana).")

    st.markdown("**Notícias e envios ao Bitrix por vertical**")
    _vt = semanal.por_vertical(_nws, _lds, _w["inicio"])
    _pc = {c: st.column_config.NumberColumn(c, format="percent") for c in _vt.columns if c.startswith("% ")}
    st.dataframe(_vt, hide_index=True, width="stretch", column_config=_pc)
    st.caption(f"Semana {_w['Semana']} e todo o período. % de envio = enviados ao Bitrix ÷ notícias da vertical.")

    st.markdown("**Comparação semana a semana**")
    st.dataframe(_sem.drop(columns=["inicio"]), hide_index=True, width="stretch",
                 column_config={"Conversão": st.column_config.NumberColumn("Conversão", format="percent",
                                                                           help="Notícias da semana que viraram lead ÷ notícias da semana"),
                                "% de envio": st.column_config.NumberColumn("% de envio", format="percent",
                                                                            help="Leads enviados na semana ÷ notícias da semana")})
    st.markdown("**Leads enviados por executivo**")
    _exec = semanal.por_executivo(_lds, list(_sem["inicio"]))
    if _exec.empty:
        html(ui.empty("Nenhum lead enviado ao Bitrix ainda."))
    else:
        _exec = semanal.executivo_com_totais(_exec, _sem)
        _n = len(_exec)
        _n_exec = _n - 3  # as 3 últimas linhas são totais

        def _estilo(r):
            if r.name >= _n_exec:
                return ["font-weight:700;background-color:#eef3f1"] * len(r)
            return ["color:#1f5f8a;text-decoration:underline;cursor:pointer;font-weight:600"
                    if c == "Executivo" else "" for c in r.index]

        st.caption("👆 **Clique no nome do executivo** para abrir os leads que ele enviou ao Bitrix "
                   "(ou clique no número de uma semana para ver só os leads daquela semana).")
        _ev = st.dataframe(_exec.style.apply(_estilo, axis=1), hide_index=True, width="stretch",
                           key="sem_exec_tab", on_select="rerun", selection_mode="single-cell")
        st.caption("Últimas linhas: total enviado ao Bitrix, notícias geradas na semana e % de envio "
                   "(enviados ÷ notícias geradas).")
        _cel = _ev.selection.cells[0] if _ev and _ev.selection.cells else None
        if _cel and _cel[0] < _n_exec:
            _quem = _exec.iloc[_cel[0]]["Executivo"]
            _sem_map = {f"{d:%d/%m}": d for d in _sem["inicio"]}
            _so_sem = _sem_map.get(_cel[1])
            _ll = semanal.leads_do_executivo(_lds, all_news, _quem, _so_sem)
            _titulo = f"Leads enviados ao Bitrix por {_quem}" + (
                f" na semana {semanal.rotulo(_so_sem)}" if _so_sem else "")
            with st.container(border=True):
                st.markdown(f"**{_titulo}** ({len(_ll)})")
                if _ll.empty:
                    st.info("Nenhum lead enviado nesse período.")
                else:
                    _ll["Lead no Bitrix"] = _ll.pop("lead_id").map(crm.lead_url)
                    st.dataframe(_ll, hide_index=True, width="stretch", column_config={
                        "Nota": st.column_config.NumberColumn("Nota", format="%.1f"),
                        "Notícia (link)": st.column_config.LinkColumn("Notícia", display_text="Abrir notícia"),
                        "Lead no Bitrix": st.column_config.LinkColumn("Lead no Bitrix", display_text=r"/details/(\d+)"),
                    })
                st.caption("Para fechar, clique de novo na mesma célula ou em outra linha da tabela.")
    st.download_button("Baixar resumo semanal (Excel)",
                       data=lambda: semanal.excel(_sem, _exec, semanal.lista_leads(_lds, all_news), _vt),
                       file_name=f"radar-resumo-semanal-{today_key}.xlsx",
                       mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                       key="sem_xlsx", on_click="ignore")

if not is_admin:  # visão do executivo termina aqui
    html(ui.footer(f"Última atualização: {last_update} · Fuso {config.TZ.key}"))
    st.stop()

# ------------------------------------------------------------------ histórico
with tab_hist:
    if news.empty:
        html(ui.empty("O histórico aparece depois da primeira coleta."))
    else:
        c1, c2, c3 = st.columns([1.2, 2, 1])
        date_field = c1.radio("Filtrar por data de", ["Coleta", "Publicação"], horizontal=True)
        col = "collected_day" if date_field == "Coleta" else "published_at"
        min_day = date.fromisoformat(news["collected_day"].min())
        period = c2.date_input("Período", (max(min_day, config.today() - timedelta(days=30)), config.today()),
                               format="DD/MM/YYYY")
        view = c3.segmented_control("Exibir", ["Cards", "Tabela"], default="Cards")

        c4, c5, c6, c7 = st.columns(4)
        fontes = c4.multiselect("Fonte", sorted(news["source"].dropna().unique()))
        motores = c5.multiselect("Mecanismo", sorted(news["engine"].dropna().unique()),
                                 format_func=lambda e: ui.ENGINE_LABEL.get(e, e))
        entradas = c6.multiselect("Entrada da Cordeiro", ["Prospectar", "Ampliar conta", "Preparar", "Monitorar"])
        origens = c7.multiselect("Ficha do executivo", ["newsletter", "automatica"],
                                 format_func={"newsletter": "Pesquisada", "automatica": "Preliminar"}.get)

        mostrar_irrelevantes = st.toggle(
            f"Mostrar notícias sem relação com a Cordeiro ({n_sem_relacao})", value=False, key="hist_irrelevantes",
            help="Demanda de guindaste/área = Não. Ficam fora da Visão do dia e do Modo TV.")
        mostrar_repetidas = st.toggle(
            f"Mostrar notícias repetidas ({n_repetidas})", value=False, key="hist_repetidas",
            help="A mesma matéria publicada por outros sites. Aparece só uma vez na Visão do dia e no Modo TV.")
        base = all_news
        if not mostrar_irrelevantes:
            base = base[base["relevante"]]
        if not mostrar_repetidas:
            base = base[~base["repetida"]]
        if isinstance(period, (tuple, list)) and len(period) == 2:
            start, end = (d.isoformat() for d in period)
            dates = base[col].fillna("").str[:10]
            base = base[(dates >= start) & (dates <= end)]
        if fontes:
            base = base[base["source"].isin(fontes)]
        if motores:
            base = base[base["engine"].isin(motores)]
        if entradas:
            base = base[base["entrada"].isin(entradas)]
        if origens:
            base = base[base["ficha_origem"].isin(origens)]
        df = newsletter_filters(base, "hist")

        sort = st.selectbox("Ordenar", ["Mais recentes", "Maior nota", "Maior potencial", "Mais antigas"],
                            label_visibility="collapsed")
        if sort == "Maior potencial":
            df = df.sort_values(["pot_rank", "sort_date"], ascending=[True, False])
        elif sort == "Maior nota":
            df = df.sort_values(["nota", "sort_date"], ascending=[False, False])
        else:
            df = df.sort_values("sort_date", ascending=(sort == "Mais antigas"))

        html(ui.section_title("Todas as oportunidades", len(df)))
        table = df[["lead_im", "nota", "faixa", "motivos", "collected_at", "published_at", "category", "vertical", "ufs",
                     "potential", "demand", "prazo",
                     "title", "summary", "source", "url", "term", "engine", "signal_type", "impacto", "times_seen",
                     "entrada", "fase", "executor", "ficha_origem"]]
        d1, d2, _ = st.columns([1, 1, 3])
        # Arquivos gerados no clique (data=callable): um link pré-gerado some quando o app reinicia/reconecta
        # e o clique dava "Download Button source error - 404".
        sep = "\n\n" + "=" * 80 + "\n\n"
        d1.download_button("Baixar CSV filtrado", data=lambda t=table: t.to_csv(index=False).encode("utf-8-sig"),
                           file_name=f"radar-cordeiro-{today_key}.csv", mime="text/csv",
                           on_click="ignore", key="hist_csv")
        d2.download_button("Baixar fichas do executivo (TXT)",
                           data=lambda f=df["ficha_texto"]: sep.join(f).encode("utf-8-sig"),
                           file_name=f"radar-cordeiro-fichas-{today_key}.txt", mime="text/plain",
                           on_click="ignore", key="hist_txt")
        if df.empty:
            html(ui.empty("Nenhuma notícia para os filtros escolhidos."))
        elif view == "Tabela":
            st.dataframe(
                table, hide_index=True, width="stretch",
                column_config={
                    "url": st.column_config.LinkColumn("URL"), "lead_im": "Lead IM",
                    "nota": st.column_config.NumberColumn("Nota", format="%.1f"), "faixa": "Faixa",
                    "motivos": "Por que a nota",
                    "collected_at": "Coleta", "published_at": "Publicação", "category": "Tema",
                    "potential": "Potencial", "title": "Título", "source": "Fonte", "term": "Termo",
                    "engine": "Mecanismo", "times_seen": "Vezes vista", "entrada": "Entrada da Cordeiro",
                    "fase": "Fase", "executor": "Executor", "ficha_origem": "Ficha",
                },
            )
        else:
            page_size = 60
            pages = max(1, -(-len(df) // page_size))
            page = st.number_input(f"Página (de {pages})", 1, pages, 1) if pages > 1 else 1
            render_cards(df.iloc[(page - 1) * page_size: page * page_size], new_day=today_key, key="hist")

# ------------------------------------------------------------------ leads enviados
with tab_leads:
    leads = load_leads()
    if leads.empty:
        html(ui.empty("Nenhuma notícia enviada ao Bitrix ainda. Os envios aparecem aqui assim que um executivo "
                      "usa o botão “Enviar para o Bitrix” de um card."))
    else:
        leads = leads.assign(dia=leads["sent_at"].str[:10])
        monday = config.today() - timedelta(days=config.today().weekday())  # padrão: a semana atual
        c1, c2, c3 = st.columns([2, 3, 2], vertical_alignment="bottom")
        period = c1.date_input("Período", (monday, config.today()), format="DD/MM/YYYY", key="leads_period")
        start, end = (period[0], period[-1]) if isinstance(period, (tuple, list)) and period else (monday, config.today())
        people = c2.multiselect("Responsável", sorted(leads["assigned_name"].dropna().unique()), key="leads_people",
                                placeholder="Todos os executivos")
        with_errors = c3.toggle("Mostrar falhas de envio", key="leads_err")

        sel = leads[(leads["dia"] >= start.isoformat()) & (leads["dia"] <= end.isoformat())]
        if people:
            sel = sel[sel["assigned_name"].isin(people)]
        ok = sel[sel["status"] == "ok"]
        info = all_news.set_index("id")[["title", "lead_im", "nota", "faixa", "potential", "ufs", "source"]]
        ok = ok.join(info, on="news_id")
        cod = ok["obra_cod"].fillna("").astype(str)
        ok["title"] = ok["title"].fillna(cod.map(lambda c: ("Minas Gerais · " if c.startswith("IM-MG-")
                                                            else "Carajás · " if c.startswith("IM-PA-")
                                                            else "Mapa de Obras · ") + c))
        ok["lead_im"] = ok["lead_im"].fillna(ok["obra_cod"])
        ok["bitrix"] = ok["lead_id"].map(crm.lead_url)
        label = f"{start:%d/%m/%Y} a {end:%d/%m/%Y}"

        m1, m2, m3, m4 = st.columns(4)
        m1.metric("Leads criados", len(ok))
        m2.metric("Executivos", ok["assigned_name"].nunique())
        m3.metric("Notícias diferentes", ok["news_id"].nunique())
        m4.metric("Falhas no envio", int((sel["status"] != "ok").sum()))

        if ok.empty:
            html(ui.empty(f"Nenhum lead enviado de {label}."))
        else:
            g1, g2 = st.columns([3, 2])
            with g1:
                html(ui.section_title("Por executivo", ok["assigned_name"].nunique()))
                by_person = (ok.groupby("assigned_name").agg(Leads=("id", "count"), Último=("sent_at", "max"))
                             .sort_values("Leads", ascending=False).reset_index())
                by_person["Último"] = by_person["Último"].map(lambda v: ui.fmt_date(v, True))
                st.dataframe(by_person.rename(columns={"assigned_name": "Responsável"}), hide_index=True,
                             width="stretch", column_config={"Leads": st.column_config.ProgressColumn(
                                 "Leads", format="%d", min_value=0, max_value=int(by_person["Leads"].max()))})
            with g2:
                html(ui.section_title("Por dia", ok["dia"].nunique()))
                by_day = ok.groupby("dia").size().rename("Leads").reset_index()
                by_day["Dia"] = by_day["dia"].map(ui.fmt_date)
                st.dataframe(by_day[["Dia", "Leads"]], hide_index=True, width="stretch")

            html(ui.section_title(f"Leads enviados de {label}", len(ok)))
            table = pd.DataFrame({
                "Enviado em": ok["sent_at"].map(lambda v: ui.fmt_date(v, True)), "Lead IM": ok["lead_im"],
                "Notícia": ok["title"], "Nota": ok["nota"], "Faixa": ok["faixa"], "Potencial": ok["potential"],
                "UF": ok["ufs"].fillna("").str.replace(",", ", "), "Responsável": ok["assigned_name"],
                "Lead": ok["lead_id"], "Abrir no Bitrix": ok["bitrix"], "Fonte": ok["source"],
            })
            st.dataframe(table, hide_index=True, width="stretch", column_config={
                "Nota": st.column_config.NumberColumn("Nota", format="%.1f"),
                "Lead": st.column_config.NumberColumn("Lead #", format="%d"),
                "Abrir no Bitrix": st.column_config.LinkColumn("Abrir no Bitrix", display_text="abrir lead")})
            st.download_button(
                "Baixar Excel dos leads", key="leads_xlsx", on_click="ignore",
                data=lambda t=table, p=label: export.leads_workbook_bytes(t.astype(object).where(t.notna(), "").values.tolist(), p),
                file_name=f"radar-leads-enviados-{start:%Y%m%d}-{end:%Y%m%d}.xlsx",
                mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")

        if with_errors:
            errs = sel[sel["status"] != "ok"]
            html(ui.section_title("Falhas de envio", len(errs)))
            if errs.empty:
                st.caption("Nenhuma falha no período.")
            else:
                st.dataframe(pd.DataFrame({"Tentativa": errs["sent_at"].map(lambda v: ui.fmt_date(v, True)),
                                           "Responsável": errs["assigned_name"], "Motivo": errs["message"]}),
                             hide_index=True, width="stretch")

# ------------------------------------------------------------------ coleta e logs
with tab_run:
    c1, c2 = st.columns([1, 2])
    with c1:
        html(ui.exa_meter(exa_today, exa_limit))
        st.write("")
        html(ui.exa_meter(fc_today["used"], fc_limit, "Buscas Firecrawl hoje",
                          f"{fc_today['credits']} créditos usados hoje."))
    with c2:
        running = db.active_run()
        st.markdown("**Coleta manual**")
        st.caption("Executa Exa e Firecrawl (até o limite diário de cada um) e DuckDuckGo para todos os termos ativos. "
                   "Pode levar alguns minutos.")
        if not config.exa_api_key():
            st.warning("EXA_API_KEY não encontrada (.env ou Secrets do Streamlit Cloud) — buscas Exa ignoradas.")
        if not config.firecrawl_api_key():
            st.warning("FIRECRAWL_API_KEY não encontrada (.env ou Secrets do Streamlit Cloud) — buscas Firecrawl ignoradas.")
        if running:
            st.info(f"Coleta #{running['id']} em andamento desde {ui.fmt_date(running['started_at'], True)}.")
        if st.button("Executar coleta agora", type="primary", disabled=bool(running)):
            bar = st.progress(0.0, text="Iniciando…")
            result = run_collection(
                "manual", progress=lambda frac, msg: bar.progress(min(frac, 1.0), text=msg))
            st.session_state["last_result"] = result
            refresh()
            st.rerun()
        if res := st.session_state.pop("last_result", None):
            kind = {"ok": st.success, "com_erros": st.warning, "ignorada": st.info}.get(res["status"], st.error)
            kind(f"Coleta {res['status']}: {res['message']} Exa usado nesta execução: {res.get('exa_used', 0)}.")

        st.markdown("**Incluir notícia por link**")
        st.caption("Cole o link de uma matéria (ex.: recebida por WhatsApp). O painel lê título, resumo e data "
                   "da página, classifica e baixa as imagens.")
        with st.form("add_link", clear_on_submit=True, border=False):
            c_url, c_btn = st.columns([5, 1], vertical_alignment="bottom")
            link = c_url.text_input("Link da notícia", placeholder="https://…", label_visibility="collapsed")
            enviar = c_btn.form_submit_button("Incluir", type="primary", width="stretch")
        if enviar and link.strip():
            with st.spinner("Lendo a página e classificando…"):
                res = add_from_url(link.strip())
            if not res["ok"]:
                st.error(res["message"])
            elif not res["nova"]:
                st.info(res["message"])
            else:
                refresh()
                visivel = "" if res["demand"] != "Não" else " Ela ficou como sem relação com a Cordeiro (oculta)."
                st.success(f"{res['message']} — potencial {res['potential']}, demanda {res['demand']}, "
                           f"{res['images']} imagem(ns).{visivel}")

        n_sem_img = int((news["images"].str.len() == 0).sum()) if len(news) else 0
        if st.button(f"Buscar imagens que faltam ({n_sem_img} notícias sem imagem)", disabled=not n_sem_img):
            with st.spinner("Baixando imagens (até 2 por notícia)…"):
                images.backfill()
            refresh()
            st.rerun()

    st.markdown("#### Execuções")
    if runs.empty:
        st.caption("Nenhuma execução registrada.")
    else:
        st.dataframe(
            runs[["id", "trigger", "status", "started_at", "finished_at", "n_searches", "n_results", "n_new",
                  "exa_used", "firecrawl_used", "n_errors", "message"]],
            hide_index=True, width="stretch",
            column_config={"id": "#", "trigger": "Origem", "status": "Status", "started_at": "Início", "finished_at": "Fim",
                           "n_searches": "Buscas", "n_results": "Resultados", "n_new": "Novas",
                           "exa_used": "Exa", "firecrawl_used": "Firecrawl", "n_errors": "Erros", "message": "Resumo"},
        )
        run_id = st.selectbox("Detalhar buscas da execução", runs["id"].tolist())
        searches = db.read_sql(
            "SELECT engine, theme, term, n_results, n_new, status, error, executed_at FROM searches "
            "WHERE run_id=? ORDER BY id", (int(run_id),))
        st.dataframe(searches, hide_index=True, width="stretch",
                     column_config={"engine": "Mecanismo", "theme": "Tema", "term": "Termo", "n_results": "Resultados",
                                    "n_new": "Novas", "status": "Status", "error": "Erro", "executed_at": "Quando"})

    st.markdown("#### Log de erros")
    errors = db.read_sql("SELECT id, run_id, occurred_at, engine, term, message, details FROM errors "
                         "ORDER BY id DESC LIMIT 200")
    if errors.empty:
        st.caption("Nenhum erro registrado. 🎉")
    else:
        st.dataframe(errors.drop(columns=["details"]), hide_index=True, width="stretch",
                     column_config={"run_id": "Execução", "occurred_at": "Quando", "engine": "Mecanismo",
                                    "term": "Termo", "message": "Erro"})
        with st.expander("Detalhes técnicos (traceback) do erro mais recente"):
            st.code(errors.iloc[0]["details"] or "—", language="text")

# ------------------------------------------------------------------ configuração
with tab_cfg:
    st.caption(f"Arquivo: `{config.TERMS_PATH}`. Alterações aqui sobrescrevem o arquivo (comentários são perdidos).")
    terms_df = pd.DataFrame(list(config.iter_terms(cfg, only_active=False)),
                            columns=["tema", "texto", "exa", "firecrawl", "prioridade", "ativo"])
    theme_opts = list(dict.fromkeys(CATEGORIES + terms_df["tema"].tolist()))
    edited = st.data_editor(
        terms_df, num_rows="dynamic", hide_index=True, width="stretch",
        column_config={
            "tema": st.column_config.SelectboxColumn("Tema", options=theme_opts, required=True),
            "texto": st.column_config.TextColumn("Termo de busca", required=True, width="large"),
            "exa": st.column_config.CheckboxColumn("Usar no Exa", default=False),
            "firecrawl": st.column_config.CheckboxColumn("Usar no Firecrawl", default=False,
                                                         help="Sem nenhum marcado, usa todos por prioridade (rodízio)"),
            "prioridade": st.column_config.NumberColumn("Prioridade", min_value=1, max_value=5, step=1, default=3),
            "ativo": st.column_config.CheckboxColumn("Ativo", default=True),
        },
        key="terms_editor",
    )
    n_exa = int(edited[edited["ativo"].fillna(True)]["exa"].fillna(False).sum())
    if n_exa > exa_limit:
        st.info(f"{n_exa} termos marcados para o Exa e limite de {exa_limit}/dia: haverá rodízio diário pela prioridade.")

    c1, c2, c3 = st.columns(3)
    periodo = c1.selectbox("Período DuckDuckGo", ["d", "w", "m"], index=["d", "w", "m"].index(cfg["ddg"].get("periodo", "w")),
                           format_func={"d": "Último dia", "w": "Última semana", "m": "Último mês"}.get)
    ddg_n = c1.number_input("Resultados por busca (DuckDuckGo)", 5, 50, int(cfg["ddg"].get("resultados_por_busca", 15)))
    exa_lim = c2.number_input("Limite diário Exa (máx. 5)", 0, config.EXA_HARD_LIMIT, int(exa_limit))
    exa_n = c2.number_input("Resultados por busca (Exa)", 1, 25, int(cfg["exa"].get("resultados_por_busca", 10)))
    exa_days = c3.number_input("Exa: publicado nos últimos N dias", 1, 60, int(cfg["exa"].get("dias_retroativos", 7)))
    excl = c3.text_area("Excluir notícias que contenham (uma por linha)", "\n".join(cfg.get("excluir_se_contiver", [])))

    f1, f2, f3, f4 = st.columns(4)
    fc_on = f1.toggle("Firecrawl ativo", value=bool(cfg["firecrawl"].get("ativo", True)))
    fc_lim = f2.number_input("Limite diário Firecrawl (buscas)", 0, 200, fc_limit,
                             help="Cada busca consome créditos (~2 por 10 notícias).")
    fc_n = f3.number_input("Resultados por busca (Firecrawl)", 1, 50, int(cfg["firecrawl"].get("resultados_por_busca", 10)))
    fc_per = f4.selectbox("Período Firecrawl", ["d", "w", "m"],
                          index=["d", "w", "m"].index(cfg["firecrawl"].get("periodo", "w")),
                          format_func={"d": "Último dia", "w": "Última semana", "m": "Último mês"}.get)

    if st.button("Salvar configuração", type="primary"):
        rows = edited.dropna(subset=["texto"])
        rows = rows[rows["texto"].astype(str).str.strip() != ""]
        temas = []
        for tema in dict.fromkeys(rows["tema"].fillna("Geral")):
            termos = [{"texto": str(r.texto).strip(), "exa": bool(r.exa),
                       "firecrawl": bool(r.firecrawl) if pd.notna(r.firecrawl) else False, "prioridade": int(r.prioridade) if pd.notna(r.prioridade) else 3,
                       "ativo": bool(r.ativo if pd.notna(r.ativo) else True)}
                      for r in rows[rows["tema"].fillna("Geral") == tema].itertuples()]
            temas.append({"nome": tema, "termos": termos})
        cfg["temas"] = temas
        cfg["ddg"].update({"periodo": periodo, "resultados_por_busca": int(ddg_n)})
        cfg["exa"].update({"limite_diario": int(exa_lim), "resultados_por_busca": int(exa_n),
                           "dias_retroativos": int(exa_days)})
        cfg["firecrawl"].update({"ativo": bool(fc_on), "limite_diario": int(fc_lim),
                                 "resultados_por_busca": int(fc_n), "periodo": fc_per})
        cfg["excluir_se_contiver"] = [w.strip() for w in excl.splitlines() if w.strip()]
        config.save_config(cfg)
        st.success(f"Configuração salva: {len(rows)} termos em {len(temas)} temas.")

    st.markdown("#### Nota da notícia (0 a 10)")
    st.caption("Chance de a notícia virar relacionamento e demanda para a Cordeiro. Cada critério vale até o seu "
               "peso; os pesos são reescalados para somar 10. Notícias com mais de 60 dias perdem 0,5 ponto e com "
               "mais de 120 dias, 1 ponto. Faixas: Quente ≥ 8 · Morna ≥ 6 · Fria ≥ 4 · Baixa < 4.")
    with st.form("nota_pesos"):
        saved = (config.load_config().get("nota") or {}).get("pesos") or {}
        cols = st.columns(len(score.CRITERIA))
        new_w = {k: col.number_input(label, 0.0, 10.0, float(saved.get(k, default)), 0.5, key=f"peso_{k}")
                 for col, (k, (label, default)) in zip(cols, score.CRITERIA.items())}
        if st.form_submit_button("Salvar pesos da nota"):
            cfg_w = config.load_config()
            cfg_w["nota"] = {"pesos": new_w}
            config.save_config(cfg_w)
            refresh()
            st.success(f"Pesos salvos (soma {sum(new_w.values()):g}, reescalada para 10).")

    st.markdown("#### Fichas do executivo pesquisadas")
    st.caption("Importe o HTML da newsletter (versão integrada) para trazer as notícias com a Ficha do executivo "
               "pesquisada, os contatos e os canais de cadastro. A classificação do analista prevalece sobre a "
               "automática. Notícias sem ficha pesquisada exibem uma ficha preliminar com o roteiro padrão.")
    n_fichas = int((news["ficha_origem"] == "newsletter").sum()) if len(news) else 0
    st.caption(f"Na base hoje: **{n_fichas}** fichas pesquisadas e **{len(load_accounts())}** contas com canal oficial.")
    upload = st.file_uploader("HTML da newsletter", type=["html", "htm"])
    as_old = st.checkbox("Newsletter já enviada: colocar as notícias em “Mais antigas”", value=True)
    if upload is not None and st.button("Importar fichas"):
        try:
            result = dossier.import_newsletter(upload.getvalue().decode("utf-8"), antigas=as_old)
        except ValueError as exc:
            st.error(str(exc))
        else:
            # As notícias importadas não passam pela coleta: busca as imagens delas agora.
            with st.spinner("Buscando imagens das notícias importadas…"):
                n_img = images.backfill()
            refresh()
            st.success(f"Importado: {result['fichas']} fichas, {result['noticias_novas']} notícias novas, "
                       f"{result['noticias_atualizadas']} já existentes atualizadas, {result['contas']} contas; "
                       f"{n_img} imagens.")

html(ui.footer(f"Última atualização: {last_update} · Fuso {config.TZ.key}"))
