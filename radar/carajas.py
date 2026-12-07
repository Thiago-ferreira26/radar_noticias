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


MESES = ["jan", "fev", "mar", "abr", "mai", "jun", "jul", "ago", "set", "out", "nov", "dez"]


def _mes(x: float, fim: bool = False) -> str:
    """Ano decimal → "mês/aa". No fim, 2028.0 é o fim de dez/2027 (a janela termina antes do ponto)."""
    if fim:
        x = min(x, 2030.999) - 1e-6
    ano = int(x)
    return f"{MESES[min(int((x - ano) * 12), 11)]}/{str(ano)[2:]}"


def _janela(o: dict) -> str:
    if o.get("estudo"):
        return "em estudos (sem data)"
    if o.get("inicio") is None:
        return ""
    ini, fim = _mes(o["inicio"]), _mes(ANO1 if o.get("recorrente") else o["fim"], fim=True)
    if o.get("recorrente"):
        return f"paradas recorrentes de {ini} a {fim}"
    return f"{ini} a {fim}" + (" (estimada)" if o.get("estimada") else "")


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
        bars.append(f'<rect x="{x}" y="{y}" width="{bw}" height="{bh}" rx="4" fill="{"url(#hach)" if c["ano"] >= 2028 else "#0b3d5c"}" stroke="#0b3d5c" stroke-width="1.5"/>'
                    f'<text x="{x + bw / 2}" y="{y - 6}" text-anchor="middle" font-size="12" font-weight="600" fill="#16211f">{valor}</text>'
                    f'<text x="{x + bw / 2}" y="178" text-anchor="middle" font-size="12" fill="#51615c">{c["ano"]}</text>')
    svg = _img(f'<svg viewBox="0 0 {w} {h}" width="{w}" height="{h}">{DEFS}{"".join(bars)}'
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
        'As barras hachuradas (2028 em diante) mostram o salto, quando a montagem pesada deve se concentrar.</div>'
        f'{svg}</div></div>'
    )


def _swatch(pr: int, x: float, y: float, w: float, h: float, dash: bool = False, title: str = "") -> str:
    """Barra de prioridade que não depende de cor: sólida escura, hachurada, pontilhada ou só contorno."""
    fill = {1: "#0b3d5c", 2: "url(#hach)", 3: "url(#pont)", 4: "#ffffff"}[pr]
    d = ' stroke-dasharray="6 4"' if dash else ""
    t = f"<title>{escape(title)}</title>" if title else ""
    return (f'<rect x="{x}" y="{y}" width="{max(w, 4)}" height="{h}" rx="5" fill="{fill}" '
            f'stroke="#16211f" stroke-width="1.3"{d}>{t}</rect>')


PR_CURTO = {1: "MUITO ALTA", 2: "ALTA", 3: "MÉDIA", 4: "LONGO PRAZO"}
DEFS = ('<defs><pattern id="hach" width="7" height="7" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">'
        '<rect width="7" height="7" fill="#ffffff"/><line x1="0" y1="0" x2="0" y2="7" stroke="#0b3d5c" stroke-width="3"/>'
        '</pattern><pattern id="pont" width="6" height="6" patternUnits="userSpaceOnUse">'
        '<rect width="6" height="6" fill="#ffffff"/><circle cx="3" cy="3" r="1.2" fill="#51615c"/></pattern></defs>')


def timeline(ops: list[dict]) -> str:
    """Linha do tempo 2026–2030. A prioridade aparece em texto e em textura (sem depender de cor);
    dentro ou ao lado de cada barra, o mês de início e o de fim."""
    name_x, pr_x, left, right, row, bh = 196, 206, 300, 1090, 40, 22
    span = right - left
    xs = lambda v: left + (min(max(v, ANO0), ANO1) - ANO0) / (ANO1 - ANO0) * span
    h = 46 + row * len(ops) + 8
    parts = [DEFS]
    for a in range(ANO0, ANO1 + 1):
        x = xs(a)
        parts.append(f'<line x1="{x}" y1="26" x2="{x}" y2="{h - 6}" stroke="#d5dcd8"/>')
        if a < ANO1:
            parts.append(f'<text x="{x + span / (ANO1 - ANO0) / 2}" y="17" text-anchor="middle" font-size="15" '
                         f'font-weight="700" fill="#16211f">{a}</text>')
    parts.append(f'<text x="{right + 14}" y="17" font-size="13" font-weight="700" fill="#51615c">INÍCIO → FIM</text>')
    hoje =2026 + (11 + 3 / 31) / 12  # 04/12/2026, referência da linha de base
    parts.append(f'<line x1="{xs(hoje)}" y1="26" x2="{xs(hoje)}" y2="{h - 6}" stroke="#16211f" stroke-width="1.5" '
                 f'stroke-dasharray="2 3"/><text x="{xs(hoje) + 4}" y="36" font-size="11" font-weight="700" '
                 'fill="#16211f">hoje</text>')
    for i, o in enumerate(ops):
        y = 50 + i * row
        pr = o.get("prioridade") if o.get("prioridade") in PR_CURTO else 4
        parts.append(f'<text x="{name_x}" y="{y + 5}" text-anchor="end" font-size="14" font-weight="600" fill="#16211f">'
                     f'{escape(o["projeto"][:24])}</text>'
                     f'<text x="{pr_x}" y="{y + 5}" font-size="10.5" font-weight="700" letter-spacing=".04em" '
                     f'fill="#51615c">{PR_CURTO[pr]}</text>')
        if o.get("inicio") is None:
            continue
        fim = ANO1 if (o.get("recorrente") or o.get("estudo")) else o["fim"]
        x0, x1 = xs(o["inicio"]), xs(fim)
        dash = bool(o.get("estimada") or o.get("estudo") or o.get("recorrente"))
        parts.append(_swatch(pr, x0, y - bh / 2, x1 - x0, bh, dash, f'{o["projeto"]}: {o["janela"]}'))
        # período numa coluna própria à direita: não disputa espaço com a barra nem com o marco
        txt = "em estudos" if o.get("estudo") else (
            f'{_mes(o["inicio"])} → {_mes(fim, fim=True)}' + (" · recorrente" if o.get("recorrente") else ""))
        parts.append(f'<text x="{right + 14}" y="{y + 5}" font-size="13" font-weight="700" fill="#16211f">'
                     f'{escape(txt)}</text>')
        if o.get("marco") is not None:
            mx = xs(o["marco"])
            parts.append(f'<path d="M{mx} {y - 10} L{mx + 8} {y} L{mx} {y + 10} L{mx - 8} {y} Z" fill="#ffffff" '
                         f'stroke="#16211f" stroke-width="2"/><circle cx="{mx}" cy="{y}" r="2.2" fill="#16211f"/>'
                         f'<text x="{mx + 10}" y="{y - 12}" font-size="12" font-weight="700" fill="#16211f" stroke="#ffffff" '
                         f'stroke-width="3" paint-order="stroke">'
                         f'{escape(o.get("marco_rotulo", ""))}</text>')
    lg = [f'<svg viewBox="0 0 1300 30" width="1300" height="30">{DEFS}']
    x = 4
    for pr, txt in PR_CURTO.items():
        lg.append(_swatch(pr, x, 6, 34, 16) + f'<text x="{x + 40}" y="19" font-size="12.5" fill="#16211f">'
                  f'{txt.capitalize()}</text>')
        x += 50 + len(txt) * 7.5
    lg.append(f'<path d="M{x + 8} 4 L{x + 16} 14 L{x + 8} 24 L{x} 14 Z" fill="#fff" stroke="#16211f" stroke-width="2"/>'
              f'<text x="{x + 22}" y="19" font-size="12.5" fill="#16211f">marco (start-up, FID, operação)</text>')
    x += 230
    lg.append(f'<rect x="{x}" y="6" width="34" height="16" rx="4" fill="#fff" stroke="#16211f" stroke-dasharray="6 4"/>'
              f'<text x="{x + 40}" y="19" font-size="12.5" fill="#16211f">contorno tracejado = estimada, recorrente '
              'ou em estudo</text></svg>')
    return (f'<div style="background:#fff;border:1px solid #d5dcd8;border-radius:12px;padding:14px 16px;overflow-x:auto">'
            '<div style="font-weight:700;font-size:15px;margin-bottom:2px">Linha do tempo 2026–2030</div>'
            '<div style="font-size:12.5px;color:#51615c;margin-bottom:6px">Cada barra mostra o mês de início e o de fim '
            'da janela de demanda. A prioridade está escrita ao lado do nome e também na textura da barra.</div>'
            + _img(f'<svg viewBox="0 0 1300 {h}" width="1300" height="{h}">{"".join(parts)}</svg>',
                   "width:100%;min-width:760px;display:block", "Linha do tempo dos projetos de Carajás")
            + _img("".join(lg), "width:100%;min-width:760px;display:block;margin-top:6px", "Legenda da linha do tempo")
            + '</div>')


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
 var box=fe.closest?fe.closest('[data-testid="stElementContainer"]'):null;
 var fit=function(){var h=Math.ceil(document.body.getBoundingClientRect().height);if(h<=50)return;if(Math.abs(fe.offsetHeight-h)>4){fe.style.height=h+"px";fe.setAttribute("height",h)}/* o contêiner do Streamlit guarda a altura inicial: acompanha o iframe para não sobrepor o que vem depois */if(box&&Math.abs(box.offsetHeight-h)>4){box.style.height=h+"px";box.style.minHeight=h+"px"}};
 new ResizeObserver(fit).observe(document.body);window.addEventListener("load",fit);fit();})();
</script></body></html>"""
HEIGHT = 760  # altura inicial do iframe; o script ajusta ao conteúdo


def page(ops: list[dict]) -> str:
    """Topo da aba (resumo, capex e linha do tempo) num iframe, porque o st.html remove SVG e imagens data:."""
    return PAGE.replace("__BODY__", header() + '<div style="height:14px"></div>' + timeline(ops))
