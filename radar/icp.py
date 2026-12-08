"""Perfil de Cliente Ideal (ICP) da Cordeiro aplicado às notícias do Radar.

O ICP não filtra o Radar: ele vira uma etiqueta no card, um ajuste pequeno na nota e um filtro opcional.
Notícia fora do perfil continua aparecendo, porque obra nova, SPE nova ou vertical nova costumam virar
cliente ICP (quem contrata o guindaste é o EPC, a montadora ou o fabricante, não o dono da obra).

Perfis (só os critérios; os números do estudo comercial são confidenciais e ficam fora do repositório):
  * ICP A: projetos pesados de energia e mineração (OEMs de turbinas, SPEs eólicas e solares, transmissão,
    mineração metálica, termelétricas, óleo e gás);
  * ICP B: indústria pesada e infraestrutura portuária (siderurgia, metalmecânica, portos e terminais,
    cimenteiras grandes, pedreiras, estruturas metálicas e pré-moldados, data centers, montagem industrial);
  * Perfil C: clientes avulsos (construção civil, transportadoras, pequenas obras): atendimento por inside sales;
  * Potencial ICP: fora dos segmentos, mas com gatilho de obra nova (planta, fábrica, investimento aprovado);
  * Anti-ICP: setores que quase não fecham (agronegócio, agência de cargas) ou fora da região de atuação.
"""
from __future__ import annotations

import re

from . import config
from .classify import norm

PERFIS = ["ICP A", "ICP B", "Potencial ICP", "Perfil C", "Anti-ICP"]
CORES = {"ICP A": "#0d5c4f", "ICP B": "#2f6f8f", "Potencial ICP": "#c9761a", "Perfil C": "#7c8b86",
         "Anti-ICP": "#a1441f"}
DESCRICAO = {
    "ICP A": "Projetos pesados de energia e mineração: prioridade máxima, executivo de campo",
    "ICP B": "Indústria pesada e portos: contratos recorrentes e paradas",
    "Potencial ICP": "Fora dos segmentos, mas com obra nova: pode virar cliente ICP pelo EPC ou montadora",
    "Perfil C": "Cliente avulso: atender por inside sales, sem visita de campo",
    "Anti-ICP": "Setor que quase não fecha ou fora da região de atuação: não priorizar",
}
# Ajuste na nota 0–10 (não vale quando o administrador definiu a nota à mão).
AJUSTE = {"ICP A": 0.5, "ICP B": 0.3, "Potencial ICP": 0.0, "Perfil C": -0.3, "Anti-ICP": -1.0}


def _re(*termos: str) -> re.Pattern:
    return re.compile(r"\b(" + "|".join(termos) + r")")


# (segmento, regex sobre o texto normalizado, quem acionar). A primeira regra que casa define o segmento.
SEG_A = [
    ("Eólico", _re(r"eolic", r"aerogerador", r"vestas", r"siemens gamesa", r"nordex", r"goldwind", r"envision",
                   r"turbinas? eolica", r"pas eolicas", r"parque eolico", r"offshore"),
     "fabricante da turbina (OEM), EPC do parque ou controlador"),
    ("Transmissão", _re(r"linhas? de transmiss", r"subestac", r"transmissora", r"hvdc", r"bipolo", r"leilao de transmiss",
                        r"transformador"),
     "concessionária e EPC da linha/subestação"),
    ("Solar", _re(r"fotovoltaic", r"usinas? solar", r"parques? solar", r"complexos? solar", r"energia solar", r"solares"),
     "EPC do parque solar ou controlador"),
    ("Mineração", _re(r"minerac", r"mineradora", r"minerio", r"\bmina\b", r"cobre", r"niquel", r"bauxita", r"manganes",
                      r"litio", r"ouro\b", r"terras raras", r"vale base metals", r"salobo", r"carajas", r"metso", r"copper", r"mining",
                      r"iron ore", r"\blavra", r"jazida", r"beneficiamento de minerio"),
     "mineradora (implantação ou manutenção) e EPC/montadora"),
    ("Termelétrica / óleo e gás", _re(r"termeletric", r"\bute\b", r"eneva", r"petrobras", r"refinaria", r"petroleo",
                                      r"gas natural", r"gasoduto", r"\bgnl\b", r"\bglp\b", r"margem equatorial", r"lubnor"),
     "dona da planta e montadora/EPC (paradas e obras)"),
    ("Geração de energia", _re(r"usina hidreletric", r"\bpch\b", r"hidrogenio verde", r"hydrogen", r"amonia verde", r"\bspe\b",
                                r"geracao de energia", r"usina de gas", r"usina termica", r"casa dos ventos",
                                r"armazenamento de energia", r"baterias"),
     "controlador, EPC ou fabricante dos equipamentos"),
]
SEG_B = [
    ("Siderurgia", _re(r"siderurg", r"aciaria", r"alto-?forno", r"arcelormittal", r"posco", r"\bcsp\b", r"usiminas",
                       r"gerdau", r"metalurg", r"laminac"),
     "usina (manutenção, paradas) e montadoras"),
    ("Data center", _re(r"data ?centers?", r"datacenter", r"centro de dados"),
     "dono do data center e construtora/montadora"),
    ("Cimento e pedreiras", _re(r"cimenteira", r"fabrica de cimento", r"cimento apodi", r"votorantim cimentos",
                                r"pedreira", r"britagem", r"calcario"),
     "planta (paradas) e montadora"),
    ("Estruturas e montagem", _re(r"estrutura metalica", r"estruturas metalicas", r"pre-?moldad", r"montagem industrial",
                                  r"montagem eletromecanica", r"metalmecanic", r"caldeiraria"),
     "montadora/fabricante e o dono da obra"),
    ("Indústria pesada", _re(r"parada de manutenc", r"parada programada", r"fabrica de fertilizantes", r"celulose",
                             r"planta industrial", r"\bzpe\b", r"polo industrial"),
     "indústria (manutenção, paradas) e montadora"),
    ("Portos e terminais", _re(r"\bporto\b", r"portuari", r"terminal (portuario|de conteineres|de graneis|maritimo)",
                               r"\bberco", r"pecem", r"mucuripe", r"itaqui", r"vila do conde", r"\bvli\b",
                               r"transnordestina", r"retroporto", r"arrendamento portuario"),
     "operador portuário/arrendatário e EPC da obra"),
]
SEG_C = _re(r"construcao civil", r"condominio", r"edificio", r"residencial", r"habitac", r"minha casa", r"shopping",
            r"pavimentac", r"recapeamento", r"duplicacao de rodovia", r"\brodovia", r"viaduto", r"saneamento", r"esgoto",
            r"adutora", r"cagece", r"compesa", r"embasa", r"anel viario", r"hospital", r"escola", r"transportadora", r"empreiteira")
ANTI = _re(r"agronegocio", r"safra", r"colheita", r"soja", r"\bmilho\b", r"pecuaria", r"rebanho", r"agencia de cargas",
           r"despachante", r"frete maritimo", r"agricultor")
# Gatilho de obra nova: notícia fora dos segmentos que ainda pode virar oportunidade ICP.
GATILHO = _re(r"nova fabrica", r"nova planta", r"nova unidade", r"implantac", r"construcao de", r"inicio das obras",
              r"inicia obras", r"ordem de servico", r"licenca de instalac", r"investimento de r\$", r"vai investir",
              r"expansao", r"ampliacao", r"fabrica")


# Nomes de lugar que confundem as regras ("Porto Alegre" não é porto; "Ouro Branco" não é ouro).
LUGARES = re.compile(r"\b(porto (alegre|seguro|velho|nacional|de galinhas|feliz|real)|ouro (branco|preto|fino|velho)|"
                     r"rio grande do norte)\b")


def _area(cfg: dict) -> set[str]:
    rules = cfg["classificacao"]
    return set(rules.get("ufs_atuacao", [])) | set(rules.get("ufs_prioritarias", [])) | {"NE", "BR"}


def classify(row: dict, cfg: dict | None = None) -> dict:
    """{"perfil", "segmento", "acionar", "motivo"} da notícia (perfil None = sem leitura de ICP)."""
    cfg = cfg or config.load_config()
    # só título e resumo: o impacto automático do Radar repete termos genéricos ("montagem", "estruturas metálicas")
    text = LUGARES.sub(" ", norm(" ".join(str(row.get(k) or "") for k in ("title", "summary"))))
    ufs = [u for u in str(row.get("ufs") or "").split(",") if u]
    fora = bool(ufs) and not any(u in _area(cfg) for u in ufs)

    def hit(regras):
        return next(((seg, quem) for seg, pat, quem in regras if pat.search(text)), None)

    a, b = hit(SEG_A), hit(SEG_B)
    if fora and not (a or b):
        return {"perfil": "Anti-ICP", "segmento": "Fora da região", "acionar": "",
                "motivo": "Fora da região de atuação: mobilização longa"}
    if fora:  # segmento certo, região errada: só vale com contrato longo ou carga muito pesada
        seg, quem = a or b
        return {"perfil": "Potencial ICP", "segmento": seg, "acionar": quem,
                "motivo": f"{seg}, mas fora da região: vale só com contrato longo ou carga muito pesada"}
    if a:
        return {"perfil": "ICP A", "segmento": a[0], "acionar": a[1], "motivo": f"ICP A · {a[0]}"}
    if b:
        return {"perfil": "ICP B", "segmento": b[0], "acionar": b[1], "motivo": f"ICP B · {b[0]}"}
    if ANTI.search(text):
        return {"perfil": "Anti-ICP", "segmento": "Setor que quase não fecha", "acionar": "",
                "motivo": "Agronegócio ou agência de cargas: não priorizar"}
    if GATILHO.search(text) and (row.get("demand") in ("Sim", "Possível")):
        return {"perfil": "Potencial ICP", "segmento": "Obra nova", "acionar": "dono da obra → EPC/montadora",
                "motivo": "Obra nova fora dos segmentos: pode virar ICP pelo EPC ou montadora"}
    if SEG_C.search(text):
        return {"perfil": "Perfil C", "segmento": "Avulso", "acionar": "inside sales (orçamento rápido)",
                "motivo": "Cliente avulso: inside sales"}
    return {"perfil": None, "segmento": "", "acionar": "", "motivo": ""}
