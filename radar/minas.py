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
 var box=fe.closest?fe.closest('[data-testid="stElementContainer"]'):null;
 var fit=function(){var h=Math.ceil(document.body.getBoundingClientRect().height);if(h<=50)return;if(Math.abs(fe.offsetHeight-h)>4){fe.style.height=h+"px";fe.setAttribute("height",h)}/* o contêiner do Streamlit guarda a altura inicial: acompanha o iframe para não sobrepor o que vem depois */if(box&&Math.abs(box.offsetHeight-h)>4){box.style.height=h+"px";box.style.minHeight=h+"px"}};
 new ResizeObserver(fit).observe(document.body);window.addEventListener("load",fit);fit();})();
</script>
</body></html>"""


VIDEO = Path(__file__).resolve().parent / "minas_3d.html"  # animação 3D didática da demanda (Three.js)
VIDEO_HEIGHT = 540


# Cenário de cada oportunidade na animação: tipo de planta, carga do guindaste principal e do apoio.
# cenario: usina (parada em planta em operação) · planta (montagem) · gasometro · mina
CENARIOS = {
    "Metso @ Gerdau": dict(cenario="usina", carga="moinho", carga_apoio="placa",
                           peca="as peças do moinho para a manutenção da Metso"),
    "CSN Mineração": dict(cenario="planta", carga="tanque", carga_apoio="viga",
                          peca="filtros e tanques da nova planta de beneficiamento"),
    "Gerdau": dict(cenario="usina", carga="porta", carga_apoio="placa",
                   peca="portas e equipamentos dos fornos e coquerias"),
    "Vallourec": dict(cenario="usina", carga="rolo", carga_apoio="placa", tubos=True, chamines=2,
                      cores={"galpao": "#7d8a94", "telhado": "#4f5c66"},
                      peca="cilindros e equipamentos da laminação de tubos"),
    "Samarco": dict(cenario="planta", carga="tanque", carga_apoio="viga",
                    peca="equipamentos do concentrador e da nova filtragem"),
    "Vale": dict(cenario="planta", carga="tanque", carga_apoio="viga",
                 peca="filtros de rejeito da nova usina"),
    "Usiminas": dict(cenario="gasometro", carga="anel", carga_apoio="placa",
                     peca="os anéis de chapa do novo gasômetro, em altura"),
    "Bemisa": dict(cenario="mina", carga="modulo", carga_apoio="placa",
                   peca="equipamentos da britagem e do beneficiamento na parada"),
    "Anglo American": dict(cenario="planta", carga="coluna", carga_apoio="viga",
                           peca="colunas de flotação e equipamentos da filtragem"),
    "CBMM": dict(cenario="planta", carga="modulo", carga_apoio="viga",
                 cores={"estrutura": "#5a6f7f", "galpao": "#2f6f8f"},
                 peca="módulos e equipamentos da expansão da planta"),
    "St George Mining": dict(cenario="mina", carga="modulo", carga_apoio="placa",
                             peca="módulos da planta de beneficiamento na mina"),
    "EuroChem": dict(cenario="usina", carga="modulo", carga_apoio="placa", silos=True, chamines=1,
                     cores={"galpao": "#b7a98c", "telhado": "#7d705a"},
                     peca="equipamentos da planta de fertilizantes na parada"),
    "Sigma Lithium": dict(cenario="planta", carga="modulo", carga_apoio="viga",
                          cores={"estrutura": "#8aa1ad", "galpao": "#e4e1d8"},
                          peca="módulos da segunda planta de lítio"),
}
TIPO_INFO = {"Parada": "<b>Parada:</b> manutenção programada de uma planta em operação. Serviço curto e intenso, com data marcada.",
             "Obra": "<b>Obra:</b> implantação ou expansão de planta. O guindaste fica meses na montagem."}


def _guindastes(gs: str) -> tuple[dict, dict, list[str]]:
    """Principal e apoio a partir da frota sugerida ("GT272 Manitowoc M250 ou GT300 GMK6300 (…) · GT130 …")."""
    itens = [i.strip() for i in (gs or "").split("·") if i.strip()]
    nomes = [re.sub(r"\s*\(.*", "", i).split(" ou ")[0].strip() for i in itens]
    gts = [n for n in nomes if re.match(r"GT\d+", n)]
    gds = [n for n in nomes if re.match(r"GD\d+", n)]

    def crane(nome: str | None, apoio: bool) -> dict:
        if not nome:  # sem segundo GT: o munck faz o apoio
            nome = gds[0] if gds else "GD48 munck"
            return {"rotulo": f"{nome.split()[0]} munck", "t": 30, "lanca": 7, "crawler": False, "cor": "#2f8f84"}
        t = int(re.match(r"G[TD](\d+)", nome).group(1))
        crawler = bool(re.search(r"Manitowoc M250|Kobelco", nome))
        return {"rotulo": f"{nome.split()[0]} · Cordeiro", "t": t, "lanca": round(9 + t / 22 if not crawler else 24 + t / 25, 1),
                "crawler": crawler, "cor": "#e8a91f" if not apoio else "#f0b93a"}
    return crane(gts[0] if gts else "GT100", False), crane(gts[1] if len(gts) > 1 else None, True), nomes


def _curto(texto: str, n: int = 150) -> str:
    texto = re.sub(r"\s+", " ", texto or "").strip()
    return texto if len(texto) <= n else texto[: n - 1].rsplit(" ", 1)[0] + "…"


def story(o: dict) -> dict:
    """Roteiro da animação 3D de uma oportunidade (o)."""
    from html import escape
    cfg = CENARIOS.get(o["e"]) or dict(cenario="usina" if o.get("t") == "Parada" else "planta",
                                       carga="modulo", carga_apoio="viga", peca="equipamentos da planta")
    principal, apoio, nomes = _guindastes(o.get("gs") or "")
    p_nome, a_nome = principal["rotulo"].split(" · ")[0], apoio["rotulo"].split(" · ")[0]
    dist = f"~2.500 km até Ouro Branco + ~{o['km']} km" if o.get("km") else "~2.500 km de estrada"
    janela = o.get("janela") or "janela 2027 a definir"
    cenas = [
        {"legenda": f"{p_nome} da Cordeiro sai do Pecém (CE) para {o['c']} (MG): {dist}",
         "info": "<b>Mobilização:</b> " + escape(", ".join(nomes) or "guindaste e munck")
                 + ". O frete de ida e volta é o maior custo da operação."},
        {"legenda": _curto(f"O {p_nome} iça {cfg['peca']}"),
         "info": f"<b>{escape(o['e'])}:</b> {escape(_curto(o['p'], 90))}<br>" + TIPO_INFO.get(o.get("t"), "")
                 + "<br><b>Demanda:</b> " + escape(_curto(o.get("eq"), 140))},
        {"legenda": f"O {a_nome} dá apoio: peças menores, estruturas e materiais, enquanto o principal segue na frente pesada",
         "info": "<b>Frota sugerida (Pecém):</b> " + escape(_curto(o.get("gs"), 220))
                 + "<br><i>Estimativa a confirmar com o plano de içamento.</i>"},
        {"legenda": f"Janela: {janela}", "info": "<b>Situação:</b> " + escape(_curto(o.get("st"), 230))},
        {"legenda": _curto(f"Quem acionar: {o.get('q')}", 140),
         "info": f"<b>Lead {escape(o['im'])}</b>: use “Enviar para o Bitrix” no card da oportunidade."},
    ]
    return {**{k: v for k, v in cfg.items() if k != "peca"}, "empresa": o["e"], "principal": principal, "apoio": apoio,
            "placa": [o["e"].upper()[:26], _curto(f"{o['c']} · {o['p']}", 34)], "cenas": cenas}


def video_page(o: dict) -> str:
    data = json.dumps(story(o), ensure_ascii=False).replace("</", "<\\/")
    return VIDEO.read_text(encoding="utf-8").replace("__STORY__", data)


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
