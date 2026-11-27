"""Leitura de valores em reais digitados por pessoas.

Um único parser para o painel e o controle da loja, para as regras não
divergirem. Aceita o jeito brasileiro ("1.234,50", "12,5", "R$ 8") e o
simples ("12.5"). **Recusa o ambíguo**: "1.200" pode ser mil e duzentos ou um
real e vinte; em vez de adivinhar errado, pede a vírgula dos centavos.
"""

import re
from decimal import Decimal, InvalidOperation

CENTAVO = Decimal("0.01")
_MILHAR_SEM_VIRGULA = re.compile(r"\d{1,3}(\.\d{3})+")
_NUMERO = re.compile(r"\d+(\.\d+)?")


def parse_valor_brl(texto, maximo=Decimal("9999999.99")):
    """Texto -> Decimal com 2 casas. Levanta ValueError se não der para ler com segurança."""
    texto = (texto or "").replace("R$", "").replace(" ", "").strip()
    if not texto:
        raise ValueError("vazio")
    if "," in texto:  # formato brasileiro: ponto = milhar, vírgula = decimal
        texto = texto.replace(".", "").replace(",", ".")
    elif _MILHAR_SEM_VIRGULA.fullmatch(texto):
        raise ValueError("ambíguo: use a vírgula para os centavos (ex: 1200,00)")
    if not _NUMERO.fullmatch(texto):  # recusa "1e3", "-1", "NaN"...
        raise ValueError("formato inválido")
    try:
        valor = Decimal(texto)
    except InvalidOperation as exc:
        raise ValueError("inválido") from exc
    if not valor.is_finite() or valor < 0 or valor > maximo:
        raise ValueError("fora da faixa")
    return valor.quantize(CENTAVO)
