"""Monta os dados que as páginas públicas (home e cardápio) precisam.

Fica separado das views para as duas páginas usarem exatamente a mesma
lógica (menu, produtos, combos, configuração) sem duplicar código.
"""

from django.middleware.csrf import get_token
from django.urls import reverse

from .models import Combo, ConfiguracaoLoja, Produto

CATEGORIAS_VALIDAS = {c.value for c in Produto.Categoria}
EMOJI_COMBOS = "🔥"


def _produto_para_json(p):
    return {
        "id": p.id,
        "name": p.nome,
        "category": p.categoria,
        "description": p.descricao,
        "price": float(p.preco),
        "image": p.imagem.url if p.imagem else "",
        "images": p.todas_as_imagens(),
        "longDescription": p.descricao_para_modal,
        "categoryLabel": p.get_categoria_display(),
        "featured": p.destaque,
        "pairing": p.acompanhamento,
        "available": p.disponivel,
    }


def _combo_para_json(c):
    # O id leva o prefixo "combo-" para nunca colidir com o id de um produto
    # dentro do carrinho (que guarda produtos e combos na mesma lista).
    return {
        "id": f"combo-{c.id}",
        "name": c.nome,
        "composition": c.composicao,
        "description": c.descricao,
        "price": float(c.preco),
        "available": c.disponivel,
    }


def _menu_categorias(produtos, combos):
    """Itens do dropdown "Cardápio": uma entrada por categoria com produtos
    ativos, com miniatura (foto de um produto da categoria, se houver)."""
    itens = []
    for categoria in Produto.Categoria:
        da_categoria = [p for p in produtos if p.categoria == categoria.value]
        if not da_categoria:
            continue
        # prefere a foto de um produto em destaque
        com_foto = sorted((p for p in da_categoria if p.imagem), key=lambda p: not p.destaque)
        itens.append(
            {
                "slug": categoria.value,
                "label": categoria.label,
                "emoji": da_categoria[0].emoji_categoria,
                "quantidade": len(da_categoria),
                "miniatura": com_foto[0].imagem.url if com_foto else "",
            }
        )
    if combos:
        itens.append(
            {"slug": "combos", "label": "Combos", "emoji": EMOJI_COMBOS,
             "quantidade": len(combos), "miniatura": ""}
        )
    return itens


def contexto_publico(request):
    config = ConfiguracaoLoja.obter()
    # prefetch_related: busca as fotos extras de todos os produtos de uma só vez
    produtos = list(Produto.objects.filter(ativo=True).prefetch_related("imagens_extras"))
    combos = list(Combo.objects.filter(ativo=True))

    return {
        "config": config,
        "produtos": produtos,
        "destaques": [p for p in produtos if p.destaque][:4],
        "acompanhamentos": [p for p in produtos if p.acompanhamento],
        "combos": combos,
        "menu_categorias": _menu_categorias(produtos, combos),
        # Tudo abaixo vira <script type="application/json"> (json_script),
        # que escapa </script> e afins — seguro mesmo com nomes "estranhos".
        "produtos_data": [_produto_para_json(p) for p in produtos],
        "combos_data": [_combo_para_json(c) for c in combos],
        "config_data": {
            "whatsappNumber": config.whatsapp_numero,
            "address": config.endereco,
            "city": config.cidade,
            "mapsUrl": config.maps_url,
            "instagram": config.instagram_url,
            "criarPedidoUrl": reverse("criar_pedido"),
            "iniciarPagamentoUrlBase": "/pagamentos/iniciar/",
            "csrfToken": get_token(request),
        },
    }
