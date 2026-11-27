from django import forms
from django.forms import inlineformset_factory

from loja.models import Combo, ImagemProduto, Produto

LIMITE_FOTO_MB = 12


def _validar_tamanho_foto(arquivo):
    if arquivo and hasattr(arquivo, "size") and arquivo.size > LIMITE_FOTO_MB * 1024 * 1024:
        raise forms.ValidationError(
            f"A foto tem mais de {LIMITE_FOTO_MB} MB. Escolha uma menor."
        )
    return arquivo


class ProdutoForm(forms.ModelForm):
    class Meta:
        model = Produto
        fields = [
            "nome", "categoria", "descricao", "descricao_longa", "preco", "imagem",
            "disponivel", "destaque", "acompanhamento", "ativo", "ordem",
        ]
        # aceita "13,90" (vírgula) como o brasileiro digita
        localized_fields = ["preco"]
        widgets = {
            "nome": forms.TextInput(attrs={"autofocus": True, "maxlength": 100}),
            "descricao": forms.TextInput(attrs={"maxlength": 200}),
            "descricao_longa": forms.Textarea(attrs={"rows": 5}),
            "preco": forms.TextInput(attrs={"inputmode": "decimal", "placeholder": "0,00"}),
            "imagem": forms.FileInput(attrs={"accept": "image/*"}),
        }

    def clean_imagem(self):
        return _validar_tamanho_foto(self.cleaned_data.get("imagem"))


class ImagemProdutoForm(forms.ModelForm):
    class Meta:
        model = ImagemProduto
        fields = ["imagem", "legenda", "ordem"]
        widgets = {
            "imagem": forms.FileInput(attrs={"accept": "image/*"}),
            "legenda": forms.TextInput(attrs={"placeholder": "Opcional"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["ordem"].required = False

    def has_changed(self):
        # Linhas em branco do formulário (as "extras") só contam se uma foto
        # foi realmente enviada. Sem isso, um campo "Ordem" vazio fazia a
        # linha virar "alterada" e gerava um erro de "imagem obrigatória".
        if self.instance.pk is None:
            return bool(self.files.get(self.add_prefix("imagem")))
        return super().has_changed()

    def clean_ordem(self):
        return self.cleaned_data.get("ordem") or 0

    def clean_imagem(self):
        return _validar_tamanho_foto(self.cleaned_data.get("imagem"))


ImagemProdutoFormSet = inlineformset_factory(
    Produto,
    ImagemProduto,
    form=ImagemProdutoForm,
    extra=2,
    can_delete=True,
)


class ComboForm(forms.ModelForm):
    class Meta:
        model = Combo
        fields = ["nome", "composicao", "descricao", "preco", "disponivel", "ativo", "ordem"]
        localized_fields = ["preco"]
        widgets = {
            "nome": forms.TextInput(attrs={"autofocus": True, "maxlength": 100}),
            "composicao": forms.TextInput(attrs={"placeholder": "Ex: 1 Açaí 300ml + 1 salgado"}),
            "descricao": forms.TextInput(attrs={"maxlength": 200}),
            "preco": forms.TextInput(attrs={"inputmode": "decimal", "placeholder": "0,00"}),
        }
