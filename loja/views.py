import json
import re
from decimal import Decimal

from django.db import IntegrityError, transaction
from django.http import Http404, JsonResponse
from django.shortcuts import get_object_or_404, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_POST

from .catalogo import CATEGORIAS_VALIDAS, contexto_publico
from .models import Combo, ItemPedido, Pedido, Produto, TAMANHO_CODIGO

# ============================================
# SITE (parte pública)
# ============================================


def home(request):
    """Página inicial: apresentação da loja, queridinhos, combos e contato."""
    return render(request, "loja/home.html", contexto_publico(request))


def cardapio(request):
    """Página do cardápio completo: busca, filtros por categoria e combos."""
    contexto = contexto_publico(request)
    categoria = request.GET.get("categoria", "todos")
    validas = CATEGORIAS_VALIDAS | {"todos", "combos"}
    contexto["categoria_inicial"] = categoria if categoria in validas else "todos"
    return render(request, "loja/cardapio.html", contexto)


CODIGO_VALIDO = re.compile(rf"[a-z0-9]{{{TAMANHO_CODIGO}}}")


def normalizar_telefone(texto):
    """Só dígitos com DDD (10 ou 11). Aceita "(61) 99876-5432" e "+55 61 99876-5432".
    Telefone que não dá para entender vira "" — nunca derruba uma venda por isso."""
    digitos = re.sub(r"\D", "", str(texto or ""))
    if digitos.startswith("55") and len(digitos) in (12, 13):
        digitos = digitos[2:]
    return digitos if len(digitos) in (10, 11) else ""


def _resposta_do_pedido(pedido, repetido=False):
    return {
        "pedido_id": pedido.id,
        "total": float(pedido.total),
        "codigo": pedido.codigo,
        "acompanhar_url": reverse("acompanhar", args=[pedido.codigo]),
        "repetido": repetido,
    }


@require_POST
def criar_pedido(request):
    """Recebe o carrinho (JSON) do JavaScript e grava o pedido no banco
    ANTES de redirecionar para o WhatsApp ou para o pagamento online —
    assim o pedido fica no histórico/dashboard mesmo sendo fechado por
    fora do site.

    Segurança:
    - A proteção CSRF do Django está ATIVA: o main.js envia o token no
      header X-CSRFToken.
    - Preço e nome de cada item vêm SEMPRE do banco (Produto/Combo), nunca
      do navegador. O front-end só informa "qual item" e "quantas unidades".
    - Item inativo é ignorado; item esgotado (disponível=False) faz o pedido
      ser recusado com 409, dizendo quais acabaram.

    Idempotência: o navegador envia um `codigo` (12 letras/dígitos) que ele
    mesmo gerou e colocou no link de acompanhamento da mensagem do WhatsApp.
    Se esse código já existe (cliente tocou duas vezes), devolvemos o pedido
    que já existe em vez de criar um duplicado.
    """
    try:
        dados = json.loads(request.body)
    except (json.JSONDecodeError, TypeError):
        return JsonResponse({"erro": "JSON inválido"}, status=400)
    if not isinstance(dados, dict):
        return JsonResponse({"erro": "JSON inválido"}, status=400)

    codigo = str(dados.get("codigo", "")).strip().lower()
    codigo = codigo if CODIGO_VALIDO.fullmatch(codigo) else ""
    if codigo:
        existente = Pedido.objects.filter(codigo=codigo).first()
        if existente:
            return JsonResponse(_resposta_do_pedido(existente, repetido=True))

    itens_enviados = dados.get("itens", [])
    if not isinstance(itens_enviados, list) or not itens_enviados:
        return JsonResponse({"erro": "Carrinho vazio"}, status=400)

    # Separa o que veio em ids de produto (int) e de combo ("combo-3")
    ids_produto, ids_combo = set(), set()
    for item in itens_enviados:
        if not isinstance(item, dict):
            continue
        item_id = item.get("id")
        if isinstance(item_id, int) and not isinstance(item_id, bool):
            ids_produto.add(item_id)
        elif isinstance(item_id, str) and item_id.startswith("combo-") and item_id[6:].isdigit():
            ids_combo.add(int(item_id[6:]))

    produtos = {p.id: p for p in Produto.objects.filter(ativo=True, id__in=ids_produto)}
    combos = {c.id: c for c in Combo.objects.filter(ativo=True, id__in=ids_combo)}

    linhas, esgotados = [], []
    for item in itens_enviados:
        if not isinstance(item, dict):
            continue
        item_id = item.get("id")
        alvo, eh_combo = None, False
        if isinstance(item_id, int) and not isinstance(item_id, bool):
            alvo = produtos.get(item_id)
        elif isinstance(item_id, str) and item_id.startswith("combo-") and item_id[6:].isdigit():
            alvo, eh_combo = combos.get(int(item_id[6:])), True
        if alvo is None:
            continue  # inexistente ou inativo: ignora a linha

        if not alvo.disponivel:
            esgotados.append(alvo.nome)
            continue

        try:
            quantidade = int(item.get("quantity", 1))
        except (TypeError, ValueError):
            quantidade = 1
        quantidade = min(max(quantidade, 1), 50)  # entre 1 e 50 por item
        linhas.append((alvo, eh_combo, quantidade))

    if esgotados:
        nomes = ", ".join(dict.fromkeys(esgotados))
        return JsonResponse(
            {"erro": f"Acabou: {nomes}. Remova do pedido para continuar.", "esgotados": esgotados},
            status=409,
        )

    if not linhas:
        return JsonResponse({"erro": "Nenhum produto válido no carrinho"}, status=400)

    forma_entrega = dados.get("forma_entrega")
    if forma_entrega not in Pedido.FormaEntrega.values:
        forma_entrega = Pedido.FormaEntrega.RETIRADA
    endereco = ""
    if forma_entrega == Pedido.FormaEntrega.ENTREGA:
        endereco = str(dados.get("endereco", "")).strip()[:200]

    try:
        with transaction.atomic():  # pedido + itens + total: tudo ou nada
            pedido = Pedido.objects.create(
                codigo=codigo,  # vazio -> o model gera um
                nome_cliente=str(dados.get("nome", "")).strip()[:100] or "Cliente do site",
                telefone_cliente=normalizar_telefone(dados.get("telefone")),
                forma_entrega=forma_entrega,
                endereco_entrega=endereco,
                observacoes=str(dados.get("observacoes", "")).strip()[:500],
            )
            for alvo, eh_combo, quantidade in linhas:
                ItemPedido.objects.create(
                    pedido=pedido,
                    produto=None if eh_combo else alvo,
                    combo=alvo if eh_combo else None,
                    nome_produto=alvo.nome,
                    preco_unitario=alvo.preco,
                    quantidade=quantidade,
                )
            pedido.recalcular_total()
    except IntegrityError:
        # duas requisições com o mesmo código ao mesmo tempo: vale a que chegou primeiro
        existente = Pedido.objects.filter(codigo=codigo).first() if codigo else None
        if existente:
            return JsonResponse(_resposta_do_pedido(existente, repetido=True))
        raise

    return JsonResponse(_resposta_do_pedido(pedido))


# ============================================
# ACOMPANHAMENTO DO PEDIDO (página pública, acessada só por quem tem o código)
# ============================================

ETAPAS = [
    (Pedido.Status.PENDENTE, "Pedido recebido"),
    (Pedido.Status.CONFIRMADO, "Pedido confirmado"),
    (Pedido.Status.PREPARANDO, "Em preparo"),
    (Pedido.Status.CONCLUIDO, None),  # o texto depende de retirada x entrega
]


def _rotulo_etapa(status, pedido):
    if status == Pedido.Status.CONCLUIDO:
        return "Pronto para retirada" if pedido.forma_entrega == Pedido.FormaEntrega.RETIRADA else "Pedido entregue"
    return dict(ETAPAS)[status]


def dados_de_acompanhamento(pedido):
    """O que a página do cliente (e o JSON de atualização) mostram."""
    quando = {}
    for evento in pedido.historico.all():  # já vem ordenado por data
        quando.setdefault(evento.status, evento.em)

    cancelado = pedido.status == Pedido.Status.CANCELADO
    ordem = [status for status, _ in ETAPAS]
    atual = -1 if cancelado else ordem.index(pedido.status)
    etapas = []
    for indice, (status, _) in enumerate(ETAPAS):
        momento = quando.get(status)
        etapas.append({
            "chave": status,
            "rotulo": _rotulo_etapa(status, pedido),
            "feita": indice <= atual,
            "atual": indice == atual,
            "hora": timezone.localtime(momento).strftime("%H:%M") if momento and indice <= atual else "",
        })
    return {
        "status": pedido.status,
        "rotulo": "Pedido cancelado" if cancelado else _rotulo_etapa(pedido.status, pedido),
        "cancelado": cancelado,
        "final": pedido.status in (Pedido.Status.CONCLUIDO, Pedido.Status.CANCELADO),
        "etapas": etapas,
    }


def _pedido_pelo_codigo(codigo):
    if not CODIGO_VALIDO.fullmatch(codigo or ""):
        raise Http404
    return get_object_or_404(Pedido.objects.prefetch_related("itens", "historico"), codigo=codigo)


@never_cache  # status muda o tempo todo e a página é pessoal: nada de cache
@require_GET
def acompanhar(request, codigo):
    pedido = _pedido_pelo_codigo(codigo)
    contexto = contexto_publico(request)
    contexto.update({
        "pedido": pedido,
        "acompanhamento": dados_de_acompanhamento(pedido),
        "itens": list(pedido.itens.all()),
        "primeiro_nome": pedido.nome_cliente.split()[0] if pedido.nome_cliente.strip() else "",
        "status_url": reverse("acompanhar_status", args=[pedido.codigo]),
    })
    return render(request, "loja/acompanhar.html", contexto)


@never_cache
@require_GET
def acompanhar_status(request, codigo):
    pedido = _pedido_pelo_codigo(codigo)
    return JsonResponse(dados_de_acompanhamento(pedido))
