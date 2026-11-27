"""Views do painel administrativo (/dashboard/).

Organização: acesso → visão geral/pedidos → cardápio → combos.
Toda view (menos o login) exige administrador (@staff_required).

Interatividade: as ações de linha (esgotar, ativar, destacar, preço, mover)
usam HTMX — o servidor devolve só o pedaço de HTML que mudou. Sem JavaScript
tudo continua funcionando (formulário normal + redirecionamento).
"""

import json
from decimal import Decimal

from django.contrib import messages
from django.contrib.auth import authenticate, login, logout
from django.db import transaction
from django.http import Http404, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from financeiro.services import resumo_periodo
from loja.models import Combo, Pedido, Produto
from loja.valores import parse_valor_brl

from .decorators import staff_required
from .forms import ComboForm, ImagemProdutoFormSet, ProdutoForm

CAMPOS_PRODUTO = {"disponivel", "ativo", "destaque"}
CAMPOS_COMBO = {"disponivel", "ativo"}
ROTULOS_CAMPO = {
    "disponivel": ("disponível hoje", "marcado como ESGOTADO"),
    "ativo": ("visível no site", "escondido do site"),
    "destaque": ("em destaque", "tirado dos destaques"),
}


# ======================================================================
# Utilidades
# ======================================================================

def _htmx(request):
    return request.headers.get("HX-Request") == "true"


def _parse_preco(texto):
    """Preço de produto/combo digitado no painel. Levanta ValueError se inválido."""
    return parse_valor_brl(texto, maximo=Decimal("9999.99"))


def _normalizar_ordem(lista):
    """Deixa a coluna `ordem` como 0,1,2... na sequência atual da lista.
    Necessário porque vários itens podem ter o mesmo número (ex: tudo 0)."""
    for posicao, obj in enumerate(lista):
        if obj.ordem != posicao:
            obj.ordem = posicao
            obj.save(update_fields=["ordem"])


def _bloco_categoria(categoria, produtos):
    return {
        "slug": categoria.value,
        "label": categoria.label,
        "emoji": Produto(categoria=categoria.value).emoji_categoria,
        "produtos": produtos,
    }


def _blocos_cardapio():
    todos = list(Produto.objects.all())
    return [
        _bloco_categoria(categoria, [p for p in todos if p.categoria == categoria.value])
        for categoria in Produto.Categoria
    ]


# ======================================================================
# Acesso
# ======================================================================

def dashboard_login(request):
    if request.user.is_authenticated and request.user.is_staff:
        return redirect("dashboard")

    proximo = request.POST.get("next") or request.GET.get("next") or ""

    if request.method == "POST":
        usuario = authenticate(
            request,
            username=request.POST.get("username", "").strip(),
            password=request.POST.get("password", ""),
        )
        if usuario is None:
            messages.error(request, "Usuário ou senha inválidos.")
        elif not usuario.is_staff:
            messages.error(request, "Este usuário não tem permissão para acessar o painel.")
        else:
            login(request, usuario)
            messages.success(request, f"Bem-vindo, {usuario.get_full_name() or usuario.username}!")
            # "next" só vale se apontar para ESTE site (evita redirecionar o
            # usuário para um endereço externo malicioso depois do login)
            if proximo and url_has_allowed_host_and_scheme(
                proximo, allowed_hosts={request.get_host()}, require_https=request.is_secure()
            ):
                return redirect(proximo)
            return redirect("dashboard")

    return render(request, "painel/login.html", {"next": proximo})


def dashboard_logout(request):
    logout(request)
    messages.success(request, "Sessão administrativa encerrada.")
    return redirect("dashboard_login")


# ======================================================================
# Visão geral e pedidos
# ======================================================================

@staff_required
def dashboard(request):
    hoje = timezone.localdate()
    inicio_mes = hoje.replace(day=1)

    pedidos_hoje = Pedido.objects.filter(criado_em__date=hoje).exclude(status=Pedido.Status.CANCELADO)
    # Vendas e saldo vêm do controle da loja (todas as origens: balcão, WhatsApp e site),
    # não só dos pedidos do site.
    resumo_hoje = resumo_periodo(hoje, hoje)
    resumo_mes = resumo_periodo(inicio_mes, hoje)
    pedidos_pendentes = (
        Pedido.objects.filter(status__in=[Pedido.Status.PENDENTE, Pedido.Status.CONFIRMADO])
        .prefetch_related("itens")
        .order_by("criado_em")[:10]
    )
    pedidos_recentes = Pedido.objects.prefetch_related("itens").order_by("-criado_em")[:10]

    return render(
        request,
        "painel/index.html",
        {
            "pedidos_hoje_count": pedidos_hoje.count(),
            "resumo_hoje": resumo_hoje,
            "resumo_mes": resumo_mes,
            "pedidos_pendentes": pedidos_pendentes,
            "pedidos_recentes": pedidos_recentes,
            "total_produtos": Produto.objects.filter(ativo=True).count(),
            "esgotados": list(Produto.objects.filter(ativo=True, disponivel=False))
            + list(Combo.objects.filter(ativo=True, disponivel=False)),
        },
    )


def _alterar_status(request, pk, novo_status, permitidos, mensagem):
    pedido = get_object_or_404(Pedido, pk=pk)
    if pedido.status not in permitidos:
        messages.warning(request, "Esse pedido não pode mudar para esse status agora.")
        return redirect("dashboard")
    pedido.status = novo_status
    pedido.save(update_fields=["status"])
    messages.success(request, mensagem)
    return redirect("dashboard")


@staff_required
@require_POST
def dashboard_confirmar_pedido(request, pk):
    return _alterar_status(request, pk, Pedido.Status.CONFIRMADO, [Pedido.Status.PENDENTE], "Pedido confirmado.")


@staff_required
@require_POST
def dashboard_preparar_pedido(request, pk):
    return _alterar_status(request, pk, Pedido.Status.PREPARANDO, [Pedido.Status.CONFIRMADO], "Pedido em preparo.")


@staff_required
@require_POST
def dashboard_concluir_pedido(request, pk):
    return _alterar_status(request, pk, Pedido.Status.CONCLUIDO, [Pedido.Status.PREPARANDO], "Pedido concluído.")


@staff_required
@require_POST
def dashboard_cancelar_pedido(request, pk):
    return _alterar_status(
        request, pk, Pedido.Status.CANCELADO,
        [Pedido.Status.PENDENTE, Pedido.Status.CONFIRMADO, Pedido.Status.PREPARANDO],
        "Pedido cancelado.",
    )


# ======================================================================
# Ações genéricas de linha (servem para Produto e Combo)
# ======================================================================

def _alternar(request, objeto, campo, permitidos, template_linha, nome_contexto, destino):
    if campo not in permitidos:
        raise Http404
    novo_valor = not getattr(objeto, campo)
    setattr(objeto, campo, novo_valor)
    objeto.save(update_fields=[campo])

    if _htmx(request):
        return render(request, template_linha, {nome_contexto: objeto})
    rotulo_ligado, rotulo_desligado = ROTULOS_CAMPO[campo]
    estado = f"agora {rotulo_ligado}" if novo_valor else rotulo_desligado
    messages.success(request, f"{objeto.nome}: {estado}.")
    return redirect(destino)


def _atualizar_preco(request, objeto, template_linha, nome_contexto, destino):
    digitado = request.POST.get("preco", "")
    erro = False
    try:
        objeto.preco = _parse_preco(digitado)
        objeto.save(update_fields=["preco"])
    except ValueError:
        erro = True

    if _htmx(request):
        contexto = {nome_contexto: objeto, "erro_preco": erro}
        if erro:
            contexto["preco_digitado"] = digitado
        return render(request, template_linha, contexto)

    if erro:
        messages.error(request, "Preço inválido. Use números, ex: 13,90.")
    else:
        messages.success(request, f"{objeto.nome}: preço atualizado.")
    return redirect(destino)


def _validar_direcao(direcao):
    if direcao not in ("up", "down"):
        raise Http404


def _trocar_posicao(lista, objeto, direcao):
    """Move `objeto` uma posição para cima/baixo dentro de `lista`."""
    _normalizar_ordem(lista)
    i = next(idx for idx, item in enumerate(lista) if item.pk == objeto.pk)
    j = i - 1 if direcao == "up" else i + 1
    if 0 <= j < len(lista):
        lista[i].ordem, lista[j].ordem = lista[j].ordem, lista[i].ordem
        lista[i].save(update_fields=["ordem"])
        lista[j].save(update_fields=["ordem"])
        lista[i], lista[j] = lista[j], lista[i]
    return lista


def _reordenar(request, queryset_base, grupo_de):
    """Recebe {"ids": [3,1,2]} e grava essa sequência. `grupo_de(obj)` separa
    quem pode ser reordenado junto (categoria do produto; combos = tudo)."""
    try:
        ids = json.loads(request.body).get("ids", [])
    except (json.JSONDecodeError, AttributeError, TypeError):
        return JsonResponse({"erro": "JSON inválido"}, status=400)

    if not isinstance(ids, list) or not all(isinstance(i, int) and not isinstance(i, bool) for i in ids):
        return JsonResponse({"erro": "Lista de ids inválida"}, status=400)

    itens = {obj.pk: obj for obj in queryset_base.filter(pk__in=ids)}
    if not ids or len(ids) != len(set(ids)) or len(itens) != len(ids):
        return JsonResponse({"erro": "Itens não encontrados"}, status=400)

    grupos = {grupo_de(obj) for obj in itens.values()}
    if len(grupos) != 1:
        return JsonResponse({"erro": "Só dá para reordenar itens do mesmo grupo"}, status=400)

    grupo = grupos.pop()
    todos_do_grupo = {obj.pk for obj in queryset_base if grupo_de(obj) == grupo}
    if todos_do_grupo != set(ids):
        return JsonResponse({"erro": "A lista está desatualizada. Recarregue a página."}, status=409)

    with transaction.atomic():
        for posicao, pk in enumerate(ids):
            if itens[pk].ordem != posicao:
                itens[pk].ordem = posicao
                itens[pk].save(update_fields=["ordem"])
    return JsonResponse({"ok": True})


# ======================================================================
# Cardápio — produtos
# ======================================================================

@staff_required
def cardapio_lista(request):
    return render(request, "painel/cardapio/lista.html", {"blocos": _blocos_cardapio()})


@staff_required
@require_POST
def produto_alternar(request, pk, campo):
    produto = get_object_or_404(Produto, pk=pk)
    return _alternar(request, produto, campo, CAMPOS_PRODUTO,
                     "painel/cardapio/_linha_produto.html", "produto", "painel_cardapio")


@staff_required
@require_POST
def produto_preco(request, pk):
    produto = get_object_or_404(Produto, pk=pk)
    return _atualizar_preco(request, produto, "painel/cardapio/_linha_produto.html",
                            "produto", "painel_cardapio")


@staff_required
@require_POST
def produto_mover(request, pk, direcao):
    _validar_direcao(direcao)
    produto = get_object_or_404(Produto, pk=pk)
    irmaos = _trocar_posicao(list(Produto.objects.filter(categoria=produto.categoria)), produto, direcao)

    if _htmx(request):
        categoria = Produto.Categoria(produto.categoria)
        return render(request, "painel/cardapio/_bloco_categoria.html",
                      {"bloco": _bloco_categoria(categoria, irmaos)})
    return redirect("painel_cardapio")


@staff_required
@require_POST
def produto_reordenar(request):
    return _reordenar(request, Produto.objects.all(), grupo_de=lambda p: p.categoria)


@staff_required
def produto_form(request, pk=None):
    produto = get_object_or_404(Produto, pk=pk) if pk else None

    if request.method == "POST":
        form = ProdutoForm(request.POST, request.FILES, instance=produto)
        formset = ImagemProdutoFormSet(request.POST, request.FILES, instance=form.instance, prefix="fotos")
        if form.is_valid() and formset.is_valid():
            with transaction.atomic():
                salvo = form.save()
                formset.instance = salvo
                formset.save()
            messages.success(request, f"“{salvo.nome}” salvo.")
            return redirect("painel_cardapio")
        messages.error(request, "Confira os campos destacados em vermelho.")
    else:
        inicial = {}
        categoria = request.GET.get("categoria")
        if not produto and categoria in Produto.Categoria.values:
            inicial["categoria"] = categoria
        form = ProdutoForm(instance=produto, initial=inicial)
        formset = ImagemProdutoFormSet(instance=form.instance, prefix="fotos")

    return render(request, "painel/cardapio/produto_form.html",
                  {"form": form, "formset": formset, "produto": produto})


@staff_required
def produto_excluir(request, pk):
    produto = get_object_or_404(Produto, pk=pk)
    if request.method == "POST":
        nome = produto.nome
        produto.delete()  # pedidos antigos continuam: o nome/preço ficam gravados neles
        messages.success(request, f"“{nome}” excluído.")
        return redirect("painel_cardapio")
    return render(request, "painel/confirmar_exclusao.html", {
        "titulo": f"Excluir “{produto.nome}”?",
        "aviso": "Os pedidos antigos que tinham este produto continuam no histórico. "
                 "Se você só quer tirar do site por um tempo, prefira desativar.",
        "voltar_url": "painel_cardapio",
    })


# ======================================================================
# Combos
# ======================================================================

@staff_required
def combos_lista(request):
    return render(request, "painel/combos/lista.html", {"combos": list(Combo.objects.all())})


@staff_required
@require_POST
def combo_alternar(request, pk, campo):
    combo = get_object_or_404(Combo, pk=pk)
    return _alternar(request, combo, campo, CAMPOS_COMBO,
                     "painel/combos/_linha_combo.html", "combo", "painel_combos")


@staff_required
@require_POST
def combo_preco(request, pk):
    combo = get_object_or_404(Combo, pk=pk)
    return _atualizar_preco(request, combo, "painel/combos/_linha_combo.html", "combo", "painel_combos")


@staff_required
@require_POST
def combo_mover(request, pk, direcao):
    _validar_direcao(direcao)
    combo = get_object_or_404(Combo, pk=pk)
    lista = _trocar_posicao(list(Combo.objects.all()), combo, direcao)
    if _htmx(request):
        return render(request, "painel/combos/_tabela_combos.html", {"combos": lista})
    return redirect("painel_combos")


@staff_required
@require_POST
def combo_reordenar(request):
    return _reordenar(request, Combo.objects.all(), grupo_de=lambda c: "todos")


@staff_required
def combo_form(request, pk=None):
    combo = get_object_or_404(Combo, pk=pk) if pk else None
    if request.method == "POST":
        form = ComboForm(request.POST, instance=combo)
        if form.is_valid():
            salvo = form.save()
            messages.success(request, f"“{salvo.nome}” salvo.")
            return redirect("painel_combos")
        messages.error(request, "Confira os campos destacados em vermelho.")
    else:
        form = ComboForm(instance=combo)
    return render(request, "painel/combos/combo_form.html", {"form": form, "combo": combo})


@staff_required
def combo_excluir(request, pk):
    combo = get_object_or_404(Combo, pk=pk)
    if request.method == "POST":
        nome = combo.nome
        combo.delete()
        messages.success(request, f"“{nome}” excluído.")
        return redirect("painel_combos")
    return render(request, "painel/confirmar_exclusao.html", {
        "titulo": f"Excluir o combo “{combo.nome}”?",
        "aviso": "Pedidos antigos com este combo continuam no histórico.",
        "voltar_url": "painel_combos",
    })
