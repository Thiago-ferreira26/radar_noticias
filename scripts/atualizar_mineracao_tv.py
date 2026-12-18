"""Atualiza os dados do Painel TV Mineração (rota /mineracao) a partir do relatório de mineração.

    .venv\\Scripts\\python.exe scripts\\atualizar_mineracao_tv.py "<caminho>\\Relatorio_Mineracao_Norte_Sudeste-V5.html"

Lê os dados embutidos no relatório (const D) e grava radar/mineracao_dados.json SEM o faturamento
do Protheus, porque o repositório é público: sai o bloco "fat" de cada oportunidade e o texto de
relação que cita valores faturados. Investimentos dos projetos (notícias e Mapa da Mina) são
públicos e ficam.

Com --completo <arquivo.html>, grava também uma cópia local do painel com os textos originais
(para abrir no computador da TV), sem enviar nada ao repositório.
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent / "radar"
DESTINO = RAIZ / "mineracao_dados.json"


def ler(relatorio: Path) -> dict:
    texto = relatorio.read_text(encoding="utf-8")
    i = texto.index("const D=") + len("const D=")
    return json.JSONDecoder().raw_decode(texto[i:])[0]


def limpar(D: dict) -> dict:
    D = json.loads(json.dumps(D))
    for o in D["opps"]:
        o.pop("fat", None)
        if "R$" in (o.get("rel") or "") or "fatur" in (o.get("rel") or "").lower():
            o["rel"] = "Cliente Cordeiro (faturou nos últimos 24 meses)" if o.get("cli") else "Ainda não é cliente Cordeiro"
    D.pop("vale", None)
    sobra = json.dumps(D, ensure_ascii=False)
    if re.search(r'"(fat|f12|f13)"', sobra) or any("R$" in (o.get("rel") or "") for o in D["opps"]):
        raise SystemExit("Ainda há faturamento nos dados: revise a limpeza antes de publicar.")
    if re.search(r"\d{2}\.\d{3}\.\d{3}/\d{4}-\d{2}", sobra):
        raise SystemExit("Há CNPJ nos dados: revise a limpeza antes de publicar.")
    return D


def montar(D: dict) -> str:
    js = json.dumps(D, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    return ((RAIZ / "mineracao_tv.html").read_text(encoding="utf-8")
            .replace("__NO_TRANSLATE__", "").replace("__D__", js))


def main() -> None:
    args = sys.argv[1:]
    completo = None
    if "--completo" in args:
        k = args.index("--completo")
        completo = Path(args[k + 1])
        del args[k:k + 2]
    if len(args) != 1:
        raise SystemExit(__doc__)
    D = ler(Path(args[0]))
    DESTINO.write_text(json.dumps(limpar(D), ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"{DESTINO}: {len(D['opps'])} oportunidades, {len(D['pipe'])} projetos no pipeline.")
    if completo:
        completo.write_text(montar(D), encoding="utf-8")
        print(f"Cópia local completa: {completo}")


if __name__ == "__main__":
    main()
