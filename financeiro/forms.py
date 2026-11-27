from decimal import Decimal

from django import forms
from django.core.exceptions import ValidationError
from django.utils import timezone

from loja.valores import parse_valor_brl

from .models import Despesa, FechamentoCaixa, Venda

LIMITE_COMPROVANTE_MB = 12


def _data_nao_futura(valor):
    if valor and valor > timezone.localdate():
        raise ValidationError("A data não pode ser no futuro.")
    return valor


def _campo_data():
    return forms.DateInput(format="%Y-%m-%d", attrs={"type": "date"})


def _campo_valor():
    return forms.TextInput(attrs={"inputmode": "decimal", "placeholder": "0,00", "autocomplete": "off"})


class ValorBRLField(forms.DecimalField):
    """Valor em reais digitado do jeito brasileiro ("1.200,00", "12,5").

    O DecimalField padrão do Django só entende a vírgula quando a "separação de
    milhar" está ligada no projeto — o que bagunçaria números em todo o site.
    Aqui o parser é nosso (loja/valores.py) e recusa o ambíguo ("1.200").
    `localize=True` só faz o valor aparecer com vírgula ao editar.
    """

    default_error_messages = {
        "invalid": "Digite um valor válido, como 12,50 (use vírgula para os centavos).",
    }

    def __init__(self, **kwargs):
        kwargs.setdefault("localize", True)
        kwargs.setdefault("widget", _campo_valor())
        super().__init__(**kwargs)

    def to_python(self, value):
        if value in self.empty_values:
            return None
        try:
            return parse_valor_brl(str(value))
        except ValueError:
            raise ValidationError(self.error_messages["invalid"], code="invalid")


class VendaForm(forms.ModelForm):
    valor = ValorBRLField(max_digits=10, decimal_places=2, min_value=Decimal("0.01"), label="Valor (R$)")

    class Meta:
        model = Venda
        fields = ["data", "origem", "forma_pagamento", "valor", "observacao"]
        widgets = {"data": _campo_data(), "observacao": forms.TextInput(attrs={"maxlength": 200})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Venda que veio de um pedido do site: valor/data/origem são do pedido
        # e não se mexe. O dono só acerta a forma de pagamento e a observação.
        if self.instance.pk and self.instance.pedido_id:
            for nome in ("data", "origem", "valor"):
                self.fields[nome].disabled = True

    def clean_data(self):
        return _data_nao_futura(self.cleaned_data.get("data"))


class DespesaForm(forms.ModelForm):
    valor = ValorBRLField(max_digits=10, decimal_places=2, min_value=Decimal("0.01"), label="Valor (R$)")

    class Meta:
        model = Despesa
        fields = ["data", "tipo", "categoria", "descricao", "valor", "fornecedor", "pago_com", "motivo", "comprovante"]
        widgets = {
            "data": _campo_data(),
            "categoria": forms.TextInput(attrs={"list": "categorias-sugeridas", "maxlength": 60}),
            "descricao": forms.TextInput(attrs={"maxlength": 200}),
            "fornecedor": forms.TextInput(attrs={"maxlength": 100}),
            "comprovante": forms.FileInput(attrs={"accept": "image/*"}),
        }

    def clean_data(self):
        return _data_nao_futura(self.cleaned_data.get("data"))

    def clean_comprovante(self):
        arquivo = self.cleaned_data.get("comprovante")
        if arquivo and hasattr(arquivo, "size") and arquivo.size > LIMITE_COMPROVANTE_MB * 1024 * 1024:
            raise ValidationError(f"A foto tem mais de {LIMITE_COMPROVANTE_MB} MB. Escolha uma menor.")
        return arquivo


class FechamentoForm(forms.ModelForm):
    troco_inicial = ValorBRLField(
        max_digits=10, decimal_places=2, min_value=Decimal("0"), label="Troco inicial (R$)",
        help_text="Dinheiro que já estava na gaveta ao abrir.",
    )
    dinheiro_contado = ValorBRLField(
        max_digits=10, decimal_places=2, min_value=Decimal("0"), required=False, label="Dinheiro contado (R$)",
        help_text="Quanto você contou na gaveta ao fechar. Pode deixar em branco e preencher depois.",
    )

    class Meta:
        model = FechamentoCaixa
        fields = ["troco_inicial", "dinheiro_contado", "observacao"]
        widgets = {"observacao": forms.TextInput(attrs={"maxlength": 300})}
