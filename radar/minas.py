"""Aba "Minas Gerais" do Radar: renderiza o painel autossuficiente static/minas.js dentro de um iframe.

O minas.js cria a própria barra "Notícias | Minas Gerais" e alterna o conteúdo da página. No Streamlit
a alternância é feita por st.tabs, então aqui a barra do script fica escondida e o painel de Minas
aparece direto (o radar de distância desenha sozinho pelo ResizeObserver).
"""
from __future__ import annotations

from pathlib import Path

SCRIPT = Path(__file__).resolve().parent.parent / "static" / "minas.js"
HEIGHT = 3400  # altura inicial do iframe; o script abaixo ajusta ao conteúdo (sem rolagem interna)

PAGE = """<!doctype html><html lang="pt-BR"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=IBM+Plex+Sans:wght@400;600;700&family=IBM+Plex+Sans+Condensed:wght@600;700&display=swap">
<style>
:root{--bg:#eef1f0;--surface:#fff;--surface-alt:#e2e8e5;--border:#d5dcd8;--ink:#16211f;--ink-soft:#51615c;
 --teal:#1f5f5a;--teal-deep:#0d2b2a;--teal-tint:#e0ecea;--amber:#c9761a;--amber-tint:#f7e6cf;
 --terracotta:#a1441f;--terracotta-tint:#f3ddd2}
html,body{margin:0;background:var(--bg);color:var(--ink);font-family:"IBM Plex Sans",system-ui,sans-serif}
body{padding:4px 2px 24px}
/* a troca de abas é do Streamlit: esconde a barra do script e mostra o painel de Minas */
#mgTabs{display:none!important}
#tabMinas.mg-off{display:block!important}
</style></head><body>
<div id="mgMount"></div>
<script>__SCRIPT__</script>
<script>
/* o iframe do Streamlit tem altura fixa: acompanha a altura real do conteúdo (muda com a largura e a aba) */
(function(){var fe;try{fe=window.frameElement}catch(e){}if(!fe)return;
 var fit=function(){var h=Math.ceil(document.body.getBoundingClientRect().height);if(h>50&&Math.abs(fe.offsetHeight-h)>4){fe.style.height=h+"px";fe.setAttribute("height",h)}};
 new ResizeObserver(fit).observe(document.body);window.addEventListener("load",fit);fit();})();
</script>
</body></html>"""


def page() -> str:
    code = SCRIPT.read_text(encoding="utf-8").replace("</script", "<\\/script")
    return PAGE.replace("__SCRIPT__", code)
