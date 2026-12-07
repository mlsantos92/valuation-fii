"""Busca os fechamentos dos fundos na brapi e grava data/raw/precos_fechamento.csv.

Uso:  BRAPI_TOKEN=... python scripts/atualizar_precos.py
Grava data/raw/precos_fechamento.csv, data/raw/precos_status.json e docs/cotacoes.json (todos os fundos).
Sem token ou com falha total, o arquivo anterior fica como está e o status vai como "falha".
"""
import json
import os
import sys
from datetime import datetime
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "src"))

from valuation_fii.carga import RAW, carregar_fundos  # noqa: E402
from valuation_fii.precos import BRT, aplicar_ajustes, buscar_fechamentos, buscar_fechamentos_yahoo, carregar_ajustes, cotacoes_para_busca, so_liquidos  # noqa: E402
import pandas as pd  # noqa: E402

SAIDA = RAW / "precos_fechamento.csv"
STATUS = RAW / "precos_status.json"
COTACOES = RAIZ / "docs" / "cotacoes.json"  # lido pelo campo de consulta do painel


def main() -> int:
    token = os.environ.get("BRAPI_TOKEN", "").strip()
    # todos os fundos negociados: o painel mostra só os líquidos, mas a consulta aceita qualquer código
    ajustes = carregar_ajustes()
    fundos = aplicar_ajustes(carregar_fundos(), ajustes)
    liquidos = set(so_liquidos(fundos).index)
    # a cota gratuita da brapi (15 mil consultas por mês) não cobre todos os fundos duas vezes por dia:
    # de manhã só os do painel; à noite (ou com TODOS=1) todos, para o campo de consulta
    todos = os.environ.get("TODOS") == "1" or datetime.now(BRT).hour >= 15
    tickers = sorted(fundos.index) if todos else sorted(liquidos)
    anterior = pd.read_csv(SAIDA, dtype={"data": str}) if SAIDA.exists() else pd.DataFrame(columns=["ticker", "data", "preco"])

    def falha(msg: str) -> int:
        # o arquivo de preços anterior fica como está; o selo mostra que a atualização falhou
        print(f"falha na busca: {msg}", file=sys.stderr)
        STATUS.write_text(json.dumps({"status": "falha", "erro": msg, "gerado_em": datetime.now(BRT).strftime("%Y-%m-%d %H:%M")},
                                     ensure_ascii=False, indent=2))
        return 1

    # brapi primeiro; se a cota acabou ou nada voltou, Yahoo Finance como reserva
    fonte, aviso = "brapi", None
    try:
        fech = buscar_fechamentos(tickers, token) if token else buscar_fechamentos([], "")
    except Exception as e:  # rede, limite de uso ou token inválido
        aviso, fech = str(e)[:200], pd.DataFrame(columns=["ticker", "data", "preco"])
    if fech.empty:
        if aviso:
            print(f"brapi indisponível: {aviso}", file=sys.stderr)
        fonte, fech = "yahoo", buscar_fechamentos_yahoo(tickers)
    if fech.empty:
        return falha(aviso or "nenhuma cotação retornada")
    if not todos and len(anterior):   # os demais fundos ficam com o último preço consultado
        fech = pd.concat([anterior[~anterior.ticker.isin(fech.ticker)], fech], ignore_index=True)
    fech.to_csv(SAIDA, index=False)
    cot = cotacoes_para_busca(fech)
    for antigo, novo in ajustes["renomear"].items():  # o código antigo também consulta o novo
        if novo in cot:
            cot[antigo] = cot[novo]
    COTACOES.write_text(json.dumps(cot, ensure_ascii=False), encoding="utf-8")
    hoje = fech[fech.ticker.isin(tickers)]
    com_liquidos = set(hoje.ticker) & liquidos
    STATUS.write_text(json.dumps({
        "status": "ok",
        "fonte": fonte,
        "aviso_brapi": aviso,
        "consultados": len(tickers),
        "todos": todos,
        "com_cotacao": len(fech),
        "liquidos": len(liquidos),
        "sem_cotacao_liquidos": len(liquidos - com_liquidos),
        "data_mais_recente": fech.data.max() if len(fech) else None,
        "gerado_em": datetime.now(BRT).strftime("%Y-%m-%d %H:%M"),
    }, ensure_ascii=False, indent=2))
    print(f"[{fonte}] {len(hoje)} de {len(tickers)} tickers com cotação · data mais recente {fech.data.max()}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
