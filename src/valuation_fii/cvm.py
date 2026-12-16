"""Informe mensal dos FIIs no portal de dados abertos da CVM (fonte oficial).

Cada FII entrega à CVM, todo mês, o valor patrimonial da cota, o patrimônio, o dividend
yield do mês sobre o valor patrimonial e a composição do ativo. É de onde Status Invest e
outros sites tiram esses números; aqui ela serve de segunda conferência, ao lado da Status Invest.

Arquivos: https://dados.cvm.gov.br/dados/FII/DOC/INF_MENSAL/DADOS/inf_mensal_fii_<ano>.zip
"""
from __future__ import annotations

import io
import math
import statistics
import urllib.request
import zipfile
from pathlib import Path

import pandas as pd

URL = "https://dados.cvm.gov.br/dados/FII/DOC/INF_MENSAL/DADOS/inf_mensal_fii_{ano}.zip"
PARTES = ("geral", "complemento", "ativo_passivo")
# títulos que perdem a isenção dentro do fundo a partir de 2027 (Lei 15.588/2026)
COLS_RF_ISENTA = ("CRI", "CRI_CRA", "LCI", "LCI_LCA", "LIG")


def baixar(ano: int, timeout: int = 120) -> dict[str, pd.DataFrame]:
    """Baixa o zip de um ano e devolve as três tabelas do informe mensal."""
    req = urllib.request.Request(URL.format(ano=ano), headers={"User-Agent": "valuation-fii (estudo didatico)"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        z = zipfile.ZipFile(io.BytesIO(r.read()))
    out = {}
    for parte in PARTES:
        nome = f"inf_mensal_fii_{parte}_{ano}.csv"
        with z.open(nome) as f:
            out[parte] = pd.read_csv(f, sep=";", encoding="latin-1", dtype=str)
    return out


def ler_pasta(pasta: Path, ano: int) -> dict[str, pd.DataFrame]:
    """Lê as três tabelas já extraídas numa pasta (usado nos testes)."""
    return {p: pd.read_csv(pasta / f"inf_mensal_fii_{p}_{ano}.csv", sep=";", encoding="latin-1", dtype=str) for p in PARTES}


def _num(s) -> float:
    try:
        v = float(str(s).strip())
        return v if math.isfinite(v) else math.nan
    except (TypeError, ValueError):
        return math.nan


def _ultima_versao(df: pd.DataFrame) -> pd.DataFrame:
    df = df.assign(_v=pd.to_numeric(df["Versao"], errors="coerce").fillna(0))
    return df.sort_values("_v").drop_duplicates(["CNPJ_Fundo_Classe", "Data_Referencia"], keep="last").drop(columns="_v")


def ticker_do_isin(isin: str) -> str:
    """BRXPMLCTF000 -> XPML11 (cotas negociadas em bolsa usam CTF no ISIN)."""
    s = str(isin or "").strip().upper()
    if len(s) == 12 and s.startswith("BR") and s[6:9] == "CTF" and s[2:6].isalpha():
        return s[2:6] + "11"
    return ""


def resumir(tabelas: list[dict[str, pd.DataFrame]], meses: int = 6) -> dict[str, dict]:
    """Um registro por ticker com o informe mais recente e os rendimentos dos últimos meses."""
    geral = _ultima_versao(pd.concat([t["geral"] for t in tabelas], ignore_index=True))
    comp = _ultima_versao(pd.concat([t["complemento"] for t in tabelas], ignore_index=True))
    ativo = _ultima_versao(pd.concat([t["ativo_passivo"] for t in tabelas], ignore_index=True))

    # ticker de cada CNPJ pelo ISIN do informe mais recente
    g = geral.sort_values("Data_Referencia").drop_duplicates("CNPJ_Fundo_Classe", keep="last")
    g = g.assign(ticker=g["Codigo_ISIN"].map(ticker_do_isin))
    g = g[g.ticker != ""]

    comp = comp.assign(vp=comp["Valor_Patrimonial_Cotas"].map(_num), pl=comp["Patrimonio_Liquido"].map(_num),
                       dy=comp["Percentual_Dividend_Yield_Mes"].map(_num))
    ativo = ativo.set_index(["CNPJ_Fundo_Classe", "Data_Referencia"])

    candidatos: dict[str, list[dict]] = {}
    for _, f in g.iterrows():
        cnpj = f["CNPJ_Fundo_Classe"]
        c = comp[comp.CNPJ_Fundo_Classe == cnpj].sort_values("Data_Referencia")
        if c.empty:
            continue
        u = c.iloc[-1]
        # rendimento do mês = DY do mês (sobre o VP) x VP da cota; meses sem dado ou negativos ficam de fora
        rend = [r.dy * r.vp for r in c.tail(meses).itertuples() if r.dy > 0 and r.vp > 0]
        rec = {"cnpj": cnpj, "nome": str(f["Nome_Fundo_Classe"]).strip(), "data_referencia": u["Data_Referencia"],
               "vp_cota": u.vp, "patrimonio": u.pl, "cotas": _num(u["Cotas_Emitidas"]),
               "rendimentos": [round(x, 6) for x in rend],
               "rendimento_mediana_3m": statistics.median(rend[-3:]) if rend else math.nan}
        try:
            a = ativo.loc[(cnpj, u["Data_Referencia"])]
            tot = _num(a.get("Total_Investido"))
            rf = sum(_num(a.get(col)) for col in COLS_RF_ISENTA if col in a.index and math.isfinite(_num(a.get(col))))
            rec["fatia_cri_cra_lci"] = rf / tot if tot and tot > 0 else math.nan
        except KeyError:
            rec["fatia_cri_cra_lci"] = math.nan
        candidatos.setdefault(f.ticker, []).append(rec)

    # o mesmo ISIN às vezes aparece em mais de um CNPJ (erro de cadastro): entre os que entregaram
    # informe nos últimos 4 meses, fica o de maior patrimônio
    out = {}
    for tk, recs in candidatos.items():
        recente = max(r["data_referencia"] for r in recs)
        corte = (pd.Timestamp(recente) - pd.DateOffset(months=4)).strftime("%Y-%m-%d")
        vivos = [r for r in recs if r["data_referencia"] >= corte]
        out[tk] = max(vivos, key=lambda r: r["patrimonio"] if math.isfinite(r["patrimonio"]) else -1)
    return out
