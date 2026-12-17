"""Atualiza os dados do Painel TV Wind (rota /wind) a partir do relatório Wind Nordeste.

    .venv\\Scripts\\python.exe scripts\\atualizar_wind_tv.py "<caminho>\\Relatorio_Wind_Nordeste-V4.html"

Lê os dados embutidos no relatório (const D e const SV) e grava radar/wind_dados.json SEM o que é
sensível, porque o repositório é público: faturamento do Protheus (valores em R$ por grupo e por
fabricante), CNPJs e razões sociais das SPEs. Ficam torres, % já atendido pela Cordeiro, frota e
idade dos parques (dados da ANEEL/SIGEL).
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

DESTINO = Path(__file__).resolve().parent.parent / "radar" / "wind_dados.json"


def _ler(relatorio: Path) -> tuple[dict, dict]:
    texto = relatorio.read_text(encoding="utf-8")
    dec = json.JSONDecoder()
    out = []
    for nome in ("const D=", "const SV="):
        i = texto.index(nome) + len(nome)
        out.append(dec.raw_decode(texto[i:])[0])
    return out[0], out[1]


def _sem_reais(s):
    if not isinstance(s, str) or "R$" not in s:
        return s
    s = re.sub(r"\s*\([^)]*R\$[^)]*\)", "", s)
    s = re.sub(r"R\$\s*[\d.,]+\s*(mi|mil)\b[^,;.]*[,;]?\s*", "", s)
    return s.strip()


def limpar(D: dict, SV: dict) -> dict:
    for o in D["opps"]:
        o.pop("fat", None)
        for k, v in list(o.items()):
            o[k] = _sem_reais(v)
        for p in o["parks"]:
            p[1] = None  # razão social da SPE
            p[2] = None  # CNPJ
    D["oems"] = []  # faturamento por fabricante e filial
    for p in SV["parks"]:
        p[16] = None  # faturamento do grupo
    dados = {"D": D, "SV": {"parks": SV["parks"], "bases": SV["bases"]}}
    sobra = json.dumps(dados, ensure_ascii=False)
    for marca in ("R$", "f12", "f13"):
        if marca in sobra:
            raise SystemExit(f"Ainda há '{marca}' nos dados: revise a limpeza antes de publicar.")
    if re.search(r"\d{2}\.\d{3}\.\d{3}/\d{4}-\d{2}", sobra):
        raise SystemExit("Ainda há CNPJ nos dados: revise a limpeza antes de publicar.")
    return dados


def main() -> None:
    if len(sys.argv) != 2:
        raise SystemExit(__doc__)
    D, SV = _ler(Path(sys.argv[1]))
    dados = limpar(D, SV)
    DESTINO.write_text(json.dumps(dados, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"{DESTINO}: {len(D['opps'])} oportunidades, {len(SV['parks'])} parques em operação.")


if __name__ == "__main__":
    main()
