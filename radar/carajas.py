"""Aba "Carajás" do Radar: watchlist de mineração do Sudeste do Pará.

Os dados ficam em static/carajas.json (atualizado toda segunda pela tarefa agendada "watchlist-carajas").
Esta parte monta:
  * header()    — resumo do Novo Carajás e o capex de cobre da Vale ano a ano (barras em SVG);
  * timeline()  — linha do tempo 2026–2030 dos 11 projetos (SVG), com o marco de cada um;
  * load()      — os projetos, com código de lead IM-PA-… para o botão "Enviar para o Bitrix";
  * footer()    — gatilhos monitorados.
As novidades da watchlist entram no feed como notícias com signal_type começando por FEED_TAG.
"""
from __future__ import annotations

import base64
import json
from html import escape
from pathlib import Path

from radar.minas import _slug

DATA = Path(__file__).resolve().parent.parent / "static" / "carajas.json"
FEED_TAG = "Watchlist Carajás"  # prefixo do signal_type das notícias que a tarefa semanal inclui no feed
PRIORIDADE = {1: "Prioridade muito alta", 2: "Prioridade alta", 3: "Prioridade média", 4: "Longo prazo"}
PR_CORES = {1: ("#f3ddd2", "#a1441f"), 2: ("#f7e6cf", "#9a5a12"), 3: ("#e0ecea", "#1f5f5a"), 4: ("#e2e8e5", "#51615c")}
ANO0, ANO1 = 2026, 2031  # eixo da linha do tempo (início de 2026 ao fim de 2030)


def _img(svg: str, style: str, alt: str) -> str:
    """SVG como imagem (o st.html remove <svg> embutido)."""
    svg = svg.replace("<svg ", '<svg xmlns="http://www.w3.org/2000/svg" font-family="IBM Plex Sans,Segoe UI,Arial,sans-serif" ', 1)
    b64 = base64.b64encode(svg.encode("utf-8")).decode()
    return f'<img src="data:image/svg+xml;base64,{b64}" alt="{escape(alt)}" style="{style}">'


def data() -> dict:
    return json.loads(DATA.read_text(encoding="utf-8"))


def load() -> list[dict]:
    """Projetos da watchlist, com código de lead e rótulos prontos."""
    ops = data()["projetos"]
    for o in ops:
        o["im"] = f"IM-PA-{_slug(o['projeto'])}"
        o["prioridade_txt"] = PRIORIDADE.get(o.get("prioridade"), "Acompanhar")
        o["janela"] = _janela(o)
    return ops


def _tri(x: float) -> str:
    ano = int(x)
    return f"{(int((x - ano) * 4 + 1e-6) + 1)}T{str(ano)[2:]}"


def _janela(o: dict) -> str:
    if o.get("estudo"):
        return "em estudos (sem data)"
    if o.get("recorrente"):
        return f"paradas recorrentes {int(o['inicio'])}–{int(o['fim'])}"
    if o.get("inicio") is None:
        return ""
    txt = f"{_tri(o['inicio'])} a {_tri(min(o['fim'], 2030.99))}"
    return txt + (" (estimada)" if o.get("estimada") else "")


def header() -> str:
    d = data()
    capex = d["capex_cobre"]
    top = max(c["usd_mi"] for c in capex)
    w, h, bw = 420, 190, 52
    bars = []
    for i, c in enumerate(capex):
        bh = round(130 * c["usd_mi"] / top)
        x, y = 30 + i * 78, 160 - bh
        valor = f"US$ {c['usd_mi'] / 1000:.1f} bi".replace(".", ",") if c["usd_mi"] >= 1000 else f"US$ {c['usd_mi']} mi"
        bars.append(f'<rect x="{x}" y="{y}" width="{bw}" height="{bh}" rx="4" fill="{"#c9761a" if c["ano"] >= 2028 else "#1f5f5a"}"/>'
                    f'<text x="{x + bw / 2}" y="{y - 6}" text-anchor="middle" font-size="12" font-weight="600" fill="#16211f">{valor}</text>'
                    f'<text x="{x + bw / 2}" y="178" text-anchor="middle" font-size="12" fill="#51615c">{c["ano"]}</text>')
    svg = _img(f'<svg viewBox="0 0 {w} {h}" width="{w}" height="{h}">{"".join(bars)}'
               '<line x1="20" y1="160" x2="410" y2="160" stroke="#d5dcd8"/></svg>',
               f"width:100%;max-width:{w}px;display:block", "Capex de cobre da Vale em Carajás por ano")
    return (
        '<div style="display:flex;flex-wrap:wrap;gap:18px;align-items:stretch;margin:4px 0 8px">'
        '<div style="flex:1 1 340px;background:#0d2b2a;color:#fff;border-radius:12px;padding:18px 20px">'
        '<div style="font-size:12px;letter-spacing:.08em;text-transform:uppercase;color:#f0b93a;font-weight:700">'
        'Watchlist · Sudeste do Pará</div>'
        '<h2 style="margin:6px 0 8px;font-size:clamp(22px,2.8vw,30px);color:#fff">Carajás: a onda do cobre</h2>'
        f'<p style="margin:0;font-size:15px;line-height:1.5;color:#e0ecea">{escape(d["resumo"])}</p>'
        f'<p style="margin:10px 0 0;font-size:12.5px;color:#b9cfcb">Atualizado em {escape(d["atualizado"])} · '
        'revisão automática toda segunda</p></div>'
        '<div style="flex:1 1 340px;background:#fff;border:1px solid #d5dcd8;border-radius:12px;padding:14px 16px">'
        '<div style="font-weight:700;font-size:15px">Capex de cobre da Vale em Carajás</div>'
        f'<div style="font-size:12.5px;color:#51615c;margin-bottom:4px">{escape(d["capex_fonte"])} '
        'O salto de 2028 (laranja) é quando a montagem pesada deve se concentrar.</div>'
        f'{svg}</div></div>'
    )


def timeline(ops: list[dict]) -> str:
    """Linha do tempo 2026–2030: barra = janela de obra/demanda; losango = marco; tracejado = estimada."""
    left, right, row = 200, 960, 30
    span = right - left
    xs = lambda v: left + (min(max(v, ANO0), ANO1) - ANO0) / (ANO1 - ANO0) * span
    h = 40 + row * len(ops) + 10
    parts = []
    for a in range(ANO0, ANO1 + 1):
        x = xs(a)
        parts.append(f'<line x1="{x}" y1="22" x2="{x}" y2="{h - 6}" stroke="#e2e8e5"/>')
        if a < ANO1:
            parts.append(f'<text x="{x + span / (ANO1 - ANO0) / 2}" y="15" text-anchor="middle" font-size="13" '
                         f'font-weight="600" fill="#51615c">{a}</text>')
    hoje = 2026 + (11 + 3 / 31) / 12  # 04/12/2026, referência da linha de base
    parts.append(f'<line x1="{xs(hoje)}" y1="22" x2="{xs(hoje)}" y2="{h - 6}" stroke="#a1441f" stroke-dasharray="3 3"/>')
    for i, o in enumerate(ops):
        y = 40 + i * row
        bg, fg = PR_CORES.get(o.get("prioridade"), PR_CORES[4])
        parts.append(f'<text x="{left - 10}" y="{y + 5}" text-anchor="end" font-size="13" fill="#16211f">'
                     f'{escape(o["projeto"][:26])}</text>')
        if o.get("inicio") is None:
            continue
        x0, x1 = xs(o["inicio"]), xs(ANO1 if (o.get("recorrente") or o.get("estudo")) else o["fim"])
        dash = ' stroke-dasharray="5 4"' if (o.get("estimada") or o.get("estudo") or o.get("recorrente")) else ""
        fill = "none" if o.get("estudo") else bg
        parts.append(f'<rect x="{x0}" y="{y - 8}" width="{max(x1 - x0, 4)}" height="16" rx="8" fill="{fill}" '
                     f'stroke="{fg}"{dash}><title>{escape(o["projeto"])}: {escape(o["janela"])}</title></rect>')
        if o.get("marco") is not None:
            mx = xs(o["marco"])
            parts.append(f'<path d="M{mx} {y - 8} L{mx + 7} {y} L{mx} {y + 8} L{mx - 7} {y} Z" fill="{fg}"/>'
                         f'<text x="{mx + 10}" y="{y - 10}" font-size="11" fill="{fg}">{escape(o.get("marco_rotulo", ""))}</text>')
    legenda = ('<div style="display:flex;flex-wrap:wrap;gap:14px;font-size:12.5px;color:#51615c;margin-top:4px">'
               + "".join(f'<span><span style="display:inline-block;width:12px;height:12px;border-radius:3px;'
                         f'background:{b};border:1px solid {f};vertical-align:-1px"></span> {escape(t)}</span>'
                         for p, t in PRIORIDADE.items() for b, f in [PR_CORES[p]])
               + '<span>◆ marco (start-up, FID, operação)</span><span>- - - janela estimada, recorrente ou em estudo</span>'
               '<span style="color:#a1441f">┆ hoje</span></div>')
    return (f'<div style="background:#fff;border:1px solid #d5dcd8;border-radius:12px;padding:14px 16px;overflow-x:auto">'
            '<div style="font-weight:700;font-size:15px;margin-bottom:6px">Linha do tempo 2026–2030</div>'
            + _img(f'<svg viewBox="0 0 980 {h}" width="980" height="{h}">{"".join(parts)}</svg>',
                   "width:100%;min-width:720px;display:block", "Linha do tempo dos projetos de Carajás")
            + f'{legenda}</div>')


def footer() -> str:
    itens = "".join(f"<li>{escape(g)}</li>" for g in data()["gatilhos"])
    return ('<div style="background:#fff;border:1px solid #d5dcd8;border-radius:12px;padding:14px 18px;margin-top:10px">'
            '<div style="font-weight:700;font-size:15px">Gatilhos que geram alerta ao executivo de mineração</div>'
            f'<ul style="margin:6px 0 0;padding-left:20px;font-size:14px;line-height:1.6">{itens}</ul>'
            '<p style="margin:8px 0 0;font-size:12.5px;color:#51615c">Toda segunda a revisão automática busca '
            'novidades dos últimos 7 dias nesses projetos (Exa e busca na web). O que tem gatilho entra no feed '
            'como notícia, com a marca “Watchlist Carajás”, e aparece também aqui em cima.</p></div>')


PAGE = """<!doctype html><html lang="pt-BR"><head><meta charset="utf-8">
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=IBM+Plex+Sans:wght@400;600;700&display=swap">
<style>html,body{margin:0;background:#eef1f0;color:#16211f;font-family:"IBM Plex Sans",system-ui,sans-serif}
body{padding:2px 2px 6px}h2{font-weight:700}</style></head><body>
__BODY__
<script>
/* o iframe do Streamlit tem altura fixa: acompanha a altura real do conteúdo (muda com a largura) */
(function(){var fe;try{fe=window.frameElement}catch(e){}if(!fe)return;
 var fit=function(){var h=Math.ceil(document.body.getBoundingClientRect().height);if(h>50&&Math.abs(fe.offsetHeight-h)>4){fe.style.height=h+"px";fe.setAttribute("height",h)}};
 new ResizeObserver(fit).observe(document.body);window.addEventListener("load",fit);fit();})();
</script></body></html>"""
HEIGHT = 760  # altura inicial do iframe; o script ajusta ao conteúdo


def page(ops: list[dict]) -> str:
    """Topo da aba (resumo, capex e linha do tempo) num iframe, porque o st.html remove SVG e imagens data:."""
    return PAGE.replace("__BODY__", header() + '<div style="height:14px"></div>' + timeline(ops))
