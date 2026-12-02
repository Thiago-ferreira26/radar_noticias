"""Aba "Minas Gerais" do Radar, a partir do painel autossuficiente static/minas.js.

O minas.js cria a própria barra "Notícias | Minas Gerais" e alterna o conteúdo da página. No Streamlit
a alternância é feita por st.tabs, então aqui a barra do script fica escondida e o painel aparece direto.

A aba é montada em três partes, para as oportunidades ganharem o botão "Enviar para o Bitrix" (que só
existe do lado do Streamlit):
  * page("topo")  — resumo, radar de distância e linha do tempo 2027 (iframe);
  * load_ops()    — as oportunidades, lidas da lista OPS do próprio minas.js, viram cards do Streamlit;
  * page("base")  — calculadora, sinais de atenção, próximos passos e monitoramento (iframe).
Trocar o minas.js por uma versão nova atualiza as três partes.
"""
from __future__ import annotations

import json
import re
import unicodedata
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent.parent / "static" / "minas.js"
HEIGHT = {"topo": 1100, "base": 1500}  # altura inicial; o script da página ajusta ao conteúdo
PRIORIDADE = {1: "Prioridade alta", 2: "Prioridade média", 3: "Acompanhar"}
MESES = ["jan", "fev", "mar", "abr", "mai", "jun", "jul", "ago", "set", "out", "nov", "dez"]

# Filhos de #tabMinas: 1 hero · 2 linha do tempo · 3 oportunidades · 4 calculadora · 5 colunas · p rodapé
HIDE = {
    "topo": "#tabMinas>div:nth-of-type(n+3),#tabMinas>.mg-foot{display:none!important}",
    "base": "#tabMinas>div:nth-of-type(-n+3){display:none!important}#tabMinas>div:nth-of-type(4){margin-top:0}",
}

PAGE = """<!doctype html><html lang="pt-BR"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=IBM+Plex+Sans:wght@400;600;700&family=IBM+Plex+Sans+Condensed:wght@600;700&display=swap">
<style>
:root{--bg:#eef1f0;--surface:#fff;--surface-alt:#e2e8e5;--border:#d5dcd8;--ink:#16211f;--ink-soft:#51615c;
 --teal:#1f5f5a;--teal-deep:#0d2b2a;--teal-tint:#e0ecea;--amber:#c9761a;--amber-tint:#f7e6cf;
 --terracotta:#a1441f;--terracotta-tint:#f3ddd2}
html,body{margin:0;background:var(--bg);color:var(--ink);font-family:"IBM Plex Sans",system-ui,sans-serif}
body{padding:4px 2px 8px}
/* a troca de abas é do Streamlit: esconde a barra do script e mostra o painel de Minas */
#mgTabs{display:none!important}
#tabMinas.mg-off{display:block!important}
__HIDE__
</style></head><body>
<div id="mgMount"></div>
<script>__SCRIPT__</script>
<script>
/* o iframe do Streamlit tem altura fixa: acompanha a altura real do conteúdo (muda com a largura) */
(function(){var fe;try{fe=window.frameElement}catch(e){}if(!fe)return;
 var fit=function(){var h=Math.ceil(document.body.getBoundingClientRect().height);if(h>50&&Math.abs(fe.offsetHeight-h)>4){fe.style.height=h+"px";fe.setAttribute("height",h)}};
 new ResizeObserver(fit).observe(document.body);window.addEventListener("load",fit);fit();})();
</script>
</body></html>"""


VIDEO = Path(__file__).resolve().parent / "minas_3d.html"  # animação 3D didática da demanda (Three.js)
VIDEO_HEIGHT = 540


def video_page() -> str:
    return VIDEO.read_text(encoding="utf-8")


def page(part: str) -> str:
    code = SCRIPT.read_text(encoding="utf-8").replace("</script", "<\\/script")
    return PAGE.replace("__HIDE__", HIDE[part]).replace("__SCRIPT__", code)


def _js_to_json(src: str) -> str:
    """Literal de objeto JS (chaves sem aspas) → JSON. Percorre o texto para não mexer no que está entre aspas."""
    out, i, n = [], 0, len(src)
    while i < n:
        ch = src[i]
        if ch == '"':  # string: copia inteira, respeitando escapes
            j = i + 1
            while src[j] != '"':
                j += 2 if src[j] == "\\" else 1
            out.append(src[i:j + 1])
            i = j + 1
            continue
        m = re.match(r"([A-Za-z_]\w*)(\s*):", src[i:])
        if m and (not out or re.search(r"[{,]\s*$", "".join(out[-3:]))):
            out.append(f'"{m.group(1)}"{m.group(2)}:')
            i += m.end()
            continue
        out.append(ch)
        i += 1
    return re.sub(r",(\s*[\]}])", r"\1", "".join(out))  # vírgula sobrando no fim de lista/objeto


def _slug(text: str) -> str:
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    return re.sub(r"[^A-Z0-9]+", "-", text.upper()).strip("-")[:24].strip("-")


def load_ops() -> list[dict]:
    """Oportunidades da lista OPS do minas.js, com código de lead (im) e janela 2027 em texto."""
    m = re.search(r"const OPS=(\[.*?\n\]);", SCRIPT.read_text(encoding="utf-8"), re.S)
    if not m:
        return []
    ops = json.loads(_js_to_json(m.group(1)))
    for o in ops:
        o["im"] = f"IM-MG-{_slug(o['e'])}"
        o["prioridade"] = PRIORIDADE.get(o.get("pr"), "Acompanhar")
        o["janela"] = (f"{MESES[o['s'] - 1]}–{MESES[o['f'] - 1]}/2027" + (" (estimada)" if o.get("est") else "")
                       if o.get("s") and o.get("f") else "")
        o["distancia"] = f"~{o['km']} km de Ouro Branco" if o.get("km") else "âncora (Ouro Branco)"
    return ops
