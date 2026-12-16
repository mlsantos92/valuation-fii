"""Baixa o informe mensal dos FIIs na CVM (dados abertos) e grava data/raw/cvm_fii.json.

Uso:  python scripts/atualizar_cvm.py
Usa o ano corrente e o anterior (para ter 6 meses de rendimentos em janeiro).
Com falha na busca, o arquivo anterior fica como está.
"""
import json
import math
import sys
from datetime import date
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "src"))

from valuation_fii import cvm  # noqa: E402
from valuation_fii.carga import RAW  # noqa: E402

SAIDA = RAW / "cvm_fii.json"


def limpo(v):
    if isinstance(v, float) and not math.isfinite(v):
        return None
    if hasattr(v, "item"):
        v = v.item()
        return None if isinstance(v, float) and not math.isfinite(v) else v
    return v


def main() -> int:
    ano = date.today().year
    tabelas = []
    for a in (ano - 1, ano):
        try:
            tabelas.append(cvm.baixar(a))
        except Exception as e:  # noqa: BLE001 - qualquer falha de rede mantém o arquivo anterior
            print(f"CVM {a}: {e}", file=sys.stderr)
    if not tabelas:
        print("sem dados da CVM; arquivo anterior mantido", file=sys.stderr)
        return 0
    fundos = cvm.resumir(tabelas)
    out = {"fonte": "CVM, dados abertos: informe mensal de FII", "gerado_em": date.today().isoformat(),
           "fundos": {tk: {k: ([limpo(x) for x in v] if isinstance(v, list) else limpo(v)) for k, v in r.items()}
                      for tk, r in sorted(fundos.items())}}
    SAIDA.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"{len(fundos)} fundos gravados em {SAIDA.name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
