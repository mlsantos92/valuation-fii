"""Busca as taxas do Tesouro IPCA+ e do Prefixado e grava data/raw/tesouro.json.

Fonte: dados abertos do Tesouro Transparente (taxa de compra da manhã do último dia disponível).
Os títulos são os que já estão no arquivo. Se a fonte falhar ou vier fora do padrão, o arquivo atual fica.

Uso:  python scripts/atualizar_tesouro.py
"""
import csv
import io
import json
import re
import sys
from datetime import datetime
from pathlib import Path
from urllib.request import Request, urlopen

RAIZ = Path(__file__).resolve().parents[1]
ARQUIVO = RAIZ / "data" / "raw" / "tesouro.json"
URL = ("https://www.tesourotransparente.gov.br/ckan/dataset/df56aa42-484a-4a59-8184-7676580c81e3"
       "/resource/796d2059-14e9-44e3-80c9-2d9e30b405c1/download/precotaxatesourodireto.csv")


def numero(t: str) -> float:
    return float(t.strip().replace(".", "").replace(",", ".") or 0)


def ler_taxas(texto: str, atual: dict) -> dict:
    """Taxas do último dia para os títulos de ``atual``. Título fora de oferta (compra zerada) usa a taxa de venda."""
    linhas = [{k.strip(): v for k, v in r.items() if k} for r in csv.DictReader(io.StringIO(texto), delimiter=";")]
    dia = max(datetime.strptime(r["Data Base"], "%d/%m/%Y") for r in linhas)
    hoje = [r for r in linhas if datetime.strptime(r["Data Base"], "%d/%m/%Y") == dia]
    novo = {"atualizadoEm": dia.strftime("%d/%m/%Y"), "fonte": "Tesouro Transparente"}
    for k in ("ipca", "pre"):
        nome, ano = re.fullmatch(r"(.+) (\d{4})", atual[k]["nome"]).groups()
        r = next((x for x in hoje if x["Tipo Titulo"].strip() == nome and x["Data Vencimento"].strip().endswith(ano)), None)
        if r is None:
            raise ValueError(f"{atual[k]['nome']} não está na lista de {novo['atualizadoEm']}")
        taxa = numero(r["Taxa Compra Manha"]) or numero(r["Taxa Venda Manha"])
        if not 0 < taxa < 40:
            raise ValueError(f"taxa fora do padrão para {atual[k]['nome']}: {taxa}")
        novo[k] = {"nome": atual[k]["nome"], "taxa": round(taxa / 100, 4)}
    return novo


def main() -> int:
    atual = json.loads(ARQUIVO.read_text(encoding="utf-8"))
    try:
        with urlopen(Request(URL, headers={"User-Agent": "valuation-fii"}), timeout=120) as r:
            novo = ler_taxas(r.read().decode("latin-1"), atual)
    except Exception as erro:  # rede ou formato: mantém as taxas atuais
        print(f"Tesouro indisponível, mantidas as taxas de {atual['atualizadoEm']}: {type(erro).__name__}: {erro}", file=sys.stderr)
        return 1
    ARQUIVO.write_text(json.dumps(novo, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Tesouro de {novo['atualizadoEm']}: IPCA+ {novo['ipca']['taxa']:.2%}, Prefixado {novo['pre']['taxa']:.2%}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
