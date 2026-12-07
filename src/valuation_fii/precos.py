"""Fechamentos diários dos fundos (API brapi) e selo de situação do painel.

O retrato da planilha continua sendo a base dos testes. Quando o arquivo de
fechamentos existe, o pipeline troca o preço da B3 pelo último fechamento
e grava a data de cada cotação.
"""
from __future__ import annotations

import json
import urllib.error
import urllib.request
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import pandas as pd

BRT = ZoneInfo("America/Sao_Paulo")
URL = "https://brapi.dev/api/quote/{tickers}?token={token}"
LOTE = 1  # plano gratuito da brapi aceita 1 ticker por chamada
LIQUIDEZ_MINIMA = 1_000_000  # R$ por dia: fundos abaixo disso saem do painel


def ultimo_pregao(agora: datetime | None = None) -> date:
    """Último dia útil já encerrado, em Brasília. Feriados não são descontados."""
    agora = (agora or datetime.now(BRT)).astimezone(BRT)
    d = agora.date() if agora.hour >= 18 else agora.date() - timedelta(days=1)
    while d.weekday() >= 5:
        d -= timedelta(days=1)
    return d


def _ler_lote(tickers: list[str], token: str) -> list[dict]:
    url = URL.format(tickers=",".join(tickers), token=token)
    with urllib.request.urlopen(url, timeout=30) as r:
        return json.loads(r.read().decode("utf-8")).get("results", [])


def erro_brapi(erro: Exception) -> str:
    """Código e mensagem de uma falha da brapi, para o log e o status."""
    if isinstance(erro, urllib.error.HTTPError):
        try:
            corpo = erro.read().decode("utf-8", "ignore")[:200]
        except Exception:
            corpo = ""
        return f"HTTP {erro.code} {corpo}".strip()
    return f"{type(erro).__name__}: {erro}"[:200]


class LimiteBrapi(RuntimeError):
    """Token inválido ou cota do plano esgotada: não adianta seguir consultando."""


def buscar_fechamentos(tickers: list[str], token: str, ler=_ler_lote) -> pd.DataFrame:
    """Uma linha por ticker: preço e data do último negócio informado pela API.

    Código inexistente (404) ou falha pontual não derrubam os demais. Token recusado (401/403)
    ou cota esgotada (402/429) param a busca na hora com ``LimiteBrapi``.
    """
    linhas = []
    for i in range(0, len(tickers), LOTE):
        lote = tickers[i:i + LOTE]
        try:
            resultados = ler(lote, token)
        except urllib.error.HTTPError as erro:
            if erro.code in (401, 402, 403, 429):
                raise LimiteBrapi(erro_brapi(erro)) from erro
            continue
        except (urllib.error.URLError, ValueError):
            continue
        for r in resultados:
            preco = r.get("regularMarketPrice")
            quando = r.get("regularMarketTime")
            if preco is None or not quando:
                continue
            data = datetime.fromisoformat(quando.replace("Z", "+00:00")).astimezone(BRT).date()
            linhas.append({"ticker": r["symbol"].upper(), "data": data.isoformat(), "preco": float(preco)})
    return pd.DataFrame(linhas, columns=["ticker", "data", "preco"]).drop_duplicates("ticker", keep="last")


def aplicar_fechamentos(df: pd.DataFrame, fech: pd.DataFrame) -> pd.DataFrame:
    """Substitui preco_b3 pelo fechamento onde ele existe. Mantém o preço da planilha nos demais."""
    out = df.copy()
    out["preco_fonte"] = "planilha"
    out["data_preco"] = None
    if fech is None or not len(fech):
        return out
    fech = fech.dropna(subset=["preco"]).drop_duplicates("ticker", keep="last")
    mapa = fech.set_index("ticker")
    tem = out.index.isin(mapa.index)
    out["preco_fonte"] = "planilha"
    out.loc[tem, "preco_b3"] = mapa.loc[out.index[tem], "preco"].astype(float).to_numpy()
    out.loc[tem, "preco_fonte"] = "fechamento"
    out["data_preco"] = None
    out.loc[tem, "data_preco"] = mapa.loc[out.index[tem], "data"].to_numpy()
    return out


def selo(fechamentos: pd.DataFrame | None, pregao: date, testes_ok: bool, falhas: int = 0) -> dict:
    """Verde: fechamentos do último pregão e testes passando.
    Amarelo: dado defasado (ou parte dos tickers sem cotação). Vermelho: atualização ou testes falharam."""
    if fechamentos is None or fechamentos.empty or not testes_ok:
        cor, motivo = "vermelho", "atualização ou testes falharam"
    else:
        datas = pd.to_datetime(fechamentos.data).dt.date
        # cotação de outro dia (antiga ou parcial de hoje, em execução durante o pregão) não é o fechamento esperado
        atrasado = (datas != pregao).sum()
        if atrasado or falhas:
            cor, motivo = "amarelo", f"{atrasado} cotações antigas e {falhas} sem cotação"
        else:
            cor, motivo = "verde", "fechamentos do último pregão e testes passando"
    return {
        "cor": cor,
        "motivo": motivo,
        "pregao_esperado": pregao.isoformat(),
        "atualizado_em": datetime.now(BRT).strftime("%Y-%m-%d %H:%M"),
        "testes": "ok" if testes_ok else "falha",
    }


def so_liquidos(df: pd.DataFrame) -> pd.DataFrame:
    """Mantém só os fundos com liquidez média de pelo menos LIQUIDEZ_MINIMA por dia."""
    return df[df.liquidez_diaria >= LIQUIDEZ_MINIMA]


def cotacoes_para_busca(fech: pd.DataFrame) -> dict:
    """Mapa ticker -> preço e data, para o campo de consulta do painel (inclui fundos fora do painel)."""
    return {r.ticker: {"preco": r.preco, "data": r.data} for r in fech.itertuples()}



def carregar_ajustes() -> dict:
    """Mudanças de código e fundos fora do painel (data/raw/ajustes_tickers.json)."""
    from .carga import RAW
    dados = json.loads((RAW / "ajustes_tickers.json").read_text(encoding="utf-8"))
    excluir = {t for lista in dados["excluir"].values() for t in lista}
    return {"renomear": dados["renomear"], "excluir": excluir}


def aplicar_ajustes(df: pd.DataFrame, ajustes: dict | None = None) -> pd.DataFrame:
    """Troca os códigos antigos pelos novos e tira os fundos excluídos do painel."""
    a = ajustes or carregar_ajustes()
    out = df.drop(index=[t for t in df.index if t in a["excluir"]], errors="ignore")
    # a planilha às vezes já traz o código novo: nesse caso fica a linha nova e some a antiga
    antigos = [t for t in a["renomear"] if t in out.index and a["renomear"][t] in out.index]
    out = out.drop(index=antigos)
    return out.rename(index=a["renomear"])


def _baixar_yahoo(simbolos: list[str]) -> pd.DataFrame:
    import yfinance as yf  # só no workflow; os testes injetam um leitor falso
    return yf.download(simbolos, period="10d", auto_adjust=False, progress=False, threads=True, group_by="column")


def buscar_fechamentos_yahoo(tickers: list[str], baixar=_baixar_yahoo, lote: int = 100, ate: date | None = None) -> pd.DataFrame:
    """Fonte reserva: último fechamento de cada fundo no Yahoo Finance (código + ".SA"), sem cota mensal.

    Só vale barra de dia útil até o último pregão encerrado: durante o pregão o Yahoo já traz
    a barra parcial de hoje, que não é fechamento.
    """
    ate = ate or ultimo_pregao()
    linhas = []
    for i in range(0, len(tickers), lote):
        parte = tickers[i:i + lote]
        try:
            dados = baixar([t + ".SA" for t in parte])
        except Exception:
            continue
        if dados is None or dados.empty or "Close" not in dados:
            continue
        fech = dados["Close"]
        if isinstance(fech, pd.Series):
            fech = fech.to_frame(parte[0] + ".SA")
        for col in fech.columns:
            serie = pd.to_numeric(fech[col], errors="coerce").dropna()
            serie = serie[serie > 0]
            dias = pd.DatetimeIndex(serie.index).tz_localize(None).normalize()
            serie = serie[(dias.date <= ate) & (dias.dayofweek < 5)]
            if serie.empty:
                continue
            linhas.append({"ticker": str(col).removesuffix(".SA").upper(),
                           "data": pd.Timestamp(serie.index[-1]).date().isoformat(),
                           "preco": round(float(serie.iloc[-1]), 2)})
    return pd.DataFrame(linhas, columns=["ticker", "data", "preco"]).drop_duplicates("ticker", keep="last")
