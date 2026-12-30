"""Leitura das taxas do Tesouro e faixa que acompanha a taxa básica."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from atualizar_tesouro import ler_taxas  # noqa: E402

from valuation_fii.carga import carregar_config  # noqa: E402
from valuation_fii.pipeline import avaliar, taxa_basica, taxas_sensibilidade  # noqa: E402

ATUAL = {"ipca": {"nome": "Tesouro IPCA+ 2032"}, "pre": {"nome": "Tesouro Prefixado 2029"}}
CAB = "Tipo Titulo;Data Vencimento;Data Base;Taxa Compra Manha;Taxa Venda Manha;PU Compra Manha;PU Venda Manha;PU Base Manha\n"


def test_usa_o_ultimo_dia_e_a_venda_quando_nao_ha_compra():
    t = ler_taxas(CAB + "Tesouro IPCA+;15/08/2032;04/11/2026;7,93;8,05;1;1;1\n"
                  "Tesouro IPCA+;15/08/2032;28/12/2026;7,36;7,48;1;1;1\n"
                  "Tesouro Prefixado;01/01/2029;28/12/2026;0,00;13,43;1;1;1\n", ATUAL)
    assert t["atualizadoEm"] == "28/12/2026"
    assert (t["ipca"]["taxa"], t["pre"]["taxa"]) == (0.0736, 0.1343)


def test_titulo_ausente_nao_gera_taxa():
    with pytest.raises(ValueError):
        ler_taxas(CAB + "Tesouro IPCA+;15/08/2032;28/12/2026;7,36;7,48;1;1;1\n", ATUAL)


def test_faixa_acompanha_a_taxa_basica():
    cfg = carregar_config()
    base = taxa_basica(cfg["tesouro"])
    assert taxas_sensibilidade(base)[1] == base
    padrao, fixa = avaliar(cfg=cfg), avaliar(cfg=cfg, taxa_sens=base)
    assert padrao.faixa_min.dropna().equals(fixa.faixa_min.dropna())
