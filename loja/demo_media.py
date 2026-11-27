"""Imagens de EXEMPLO para testar a galeria do modal de produto.

Geradas na hora com Pillow (nada é guardado no projeto). Servem só para
você ver a galeria funcionando; troque pelas fotos reais pelo admin
(Produtos -> editar -> "Fotos extras"). Por isso o comando só gera isso
quando recebe --demo — nunca no build do Render.
"""

import io

from django.core.files.base import ContentFile
from PIL import Image, ImageDraw, ImageFont

CORES = {
    "acai": ((74, 25, 66), (130, 55, 120)),
    "sucos": ((254, 158, 19), (228, 97, 31)),
    "salgados": ((107, 165, 68), (62, 112, 38)),
}

DESCRICAO_EXEMPLO = (
    "{nome}.\n\n"
    "Texto de exemplo para você ver como a janela de detalhes fica. "
    "Substitua por uma descrição de verdade em Produtos → editar → "
    "\"Descrição detalhada\" (dá para escrever em várias linhas)."
)


def _fonte(tamanho):
    try:
        return ImageFont.load_default(size=tamanho)  # Pillow >= 10.1
    except TypeError:  # versões antigas: fonte fixa e pequena
        return ImageFont.load_default()


def gerar_png(produto, numero, total, largura=900, altura=675):
    cor1, cor2 = CORES.get(produto.categoria, CORES["acai"])
    img = Image.new("RGB", (largura, altura), cor1)
    draw = ImageDraw.Draw(img)

    # degradê vertical simples
    for y in range(altura):
        t = y / altura
        draw.line(
            [(0, y), (largura, y)],
            fill=tuple(int(cor1[i] + (cor2[i] - cor1[i]) * t) for i in range(3)),
        )

    # um círculo grande, em posição diferente a cada foto (pra variar)
    posicoes = [(0.75, 0.3), (0.25, 0.7), (0.65, 0.75)]
    px, py = posicoes[(numero - 1) % len(posicoes)]
    r = int(altura * 0.34)
    cx, cy = int(largura * px), int(altura * py)
    overlay = Image.new("RGBA", img.size, (0, 0, 0, 0))
    ImageDraw.Draw(overlay).ellipse([cx - r, cy - r, cx + r, cy + r], fill=(255, 255, 255, 50))
    img = Image.alpha_composite(img.convert("RGBA"), overlay).convert("RGB")
    draw = ImageDraw.Draw(img)

    fonte_nome, fonte_tag = _fonte(54), _fonte(26)
    nome = produto.nome
    draw.text((52, altura // 2 - 40), nome, font=fonte_nome, fill=(255, 255, 255))
    draw.text(
        (52, altura // 2 + 36),
        f"FOTO {numero} DE {total}  ·  IMAGEM DE EXEMPLO",
        font=fonte_tag,
        fill=(255, 255, 255),
    )

    buffer = io.BytesIO()
    img.save(buffer, "PNG", optimize=True)
    return ContentFile(buffer.getvalue())


def preencher_galeria_demo(produto, quantidade_extra=2):
    """Cria `quantidade_extra` fotos de exemplo (se o produto ainda não
    tem fotos extras) e uma descrição detalhada de exemplo (se vazia).
    Devolve (fotos_criadas, descricao_preenchida)."""
    from .models import ImagemProduto

    criadas = 0
    if not produto.imagens_extras.exists():
        total = quantidade_extra + 1
        for i in range(quantidade_extra):
            numero = i + 2
            extra = ImagemProduto(
                produto=produto,
                ordem=i,
                legenda=f"Foto de exemplo {numero} de {produto.nome}",
            )
            slug = f"demo-{produto.pk}-{numero}.png"
            extra.imagem.save(slug, gerar_png(produto, numero, total), save=True)
            criadas += 1

    descricao = False
    if not produto.descricao_longa.strip():
        produto.descricao_longa = DESCRICAO_EXEMPLO.format(nome=produto.nome)
        produto.save(update_fields=["descricao_longa"])
        descricao = True
    return criadas, descricao
