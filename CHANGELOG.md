# Changelog

## 2026-12-29

- A faixa de preço justo deixa de usar 11% fixo na coluna central e passa a usar a **taxa básica** (média do Tesouro IPCA+ e do Prefixado), com 0,5 p.p. para baixo e para cima.
- As taxas do Tesouro passam a ser atualizadas todo dia útil pelos dados abertos do Tesouro Transparente (`scripts/atualizar_tesouro.py`). Se a fonte falhar, ficam as últimas taxas.

## 2026-11-19

- Fundos de shopping passam a ter dois prêmios de risco: **premium** (alto padrão, classes A e B) com 3% e **geral** com 10%. Fundos com carteira mista recebem a média ponderada pela fatia premium do NOI, registrada em `data/raw/shopping_premium.json`.
- Com isso, a taxa de desconto e a faixa de preço justo dos fundos de shopping foram recalculadas, e a metodologia do painel passou a descrever a divisão.
- Os fechamentos e o selo de situação seguem com a atualização automática dos dias úteis.
