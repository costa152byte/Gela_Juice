"""Quadro de pedidos: colunas por etapa, "há quanto tempo", atraso e mensagens
de WhatsApp. Lógica separada das views para ser testada sozinha."""

from datetime import timedelta
from urllib.parse import quote

from django.db.models import Q
from django.urls import reverse
from django.utils import timezone

from loja.models import Pedido

S = Pedido.Status

# etapa atual -> (texto do botão, próxima etapa)
ACOES = {
    S.PENDENTE: ("Confirmar", S.CONFIRMADO),
    S.CONFIRMADO: ("Iniciar preparo", S.PREPARANDO),
    S.PREPARANDO: ("Concluir", S.CONCLUIDO),
}

# Passou desse tempo parado numa etapa: o cartão fica destacado ("⚠ aguardando").
LIMITE_DE_ESPERA = {
    S.PENDENTE: timedelta(minutes=5),
    S.CONFIRMADO: timedelta(minutes=15),
    S.PREPARANDO: timedelta(minutes=30),
}

COLUNAS = [
    (S.PENDENTE, "Novos"),
    (S.CONFIRMADO, "Confirmados"),
    (S.PREPARANDO, "Em preparo"),
    (S.CONCLUIDO, "Concluídos hoje"),
]

STATUS_ABERTOS = [S.PENDENTE, S.CONFIRMADO, S.PREPARANDO]


def momento_do_status(pedido):
    """Quando o pedido entrou na etapa em que está agora (último evento desse status)."""
    eventos = [e for e in pedido.historico.all() if e.status == pedido.status]
    return eventos[-1].em if eventos else pedido.criado_em


def primeiro_nome(pedido):
    partes = pedido.nome_cliente.split()
    return partes[0] if partes else ""


def mensagem_whatsapp(pedido, link):
    """Texto pronto para o dono mandar ao cliente, conforme a etapa do pedido."""
    nome = primeiro_nome(pedido)
    saudacao = f"Olá, {nome}!" if nome and nome != "Cliente" else "Olá!"
    numero = f"#{pedido.pk}"
    if pedido.status == S.PENDENTE:
        corpo = f"Recebemos seu pedido {numero} na Gela Juice 😊 Já vamos confirmar."
    elif pedido.status == S.CONFIRMADO:
        corpo = f"Seu pedido {numero} foi confirmado ✅ Já já começamos a preparar."
    elif pedido.status == S.PREPARANDO:
        corpo = f"Seu pedido {numero} está sendo preparado agora 🍹"
    elif pedido.forma_entrega == Pedido.FormaEntrega.RETIRADA:
        corpo = f"Seu pedido {numero} está pronto para retirada! 🥳 Pode vir buscar."
    else:
        corpo = f"Seu pedido {numero} foi concluído. Bom apetite! 😋"
    return f"{saudacao} {corpo}\nAcompanhe por aqui: {link}"


def link_whatsapp(pedido, request):
    """wa.me do cliente com a mensagem da etapa; None se ele não deixou telefone."""
    if not pedido.telefone_cliente:
        return None
    link = request.build_absolute_uri(reverse("acompanhar", args=[pedido.codigo]))
    return f"https://wa.me/55{pedido.telefone_cliente}?text={quote(mensagem_whatsapp(pedido, link))}"


def preparar_cartao(pedido, request, agora):
    """Anexa ao pedido o que o cartão do quadro precisa mostrar."""
    pedido.desde = momento_do_status(pedido)
    limite = LIMITE_DE_ESPERA.get(pedido.status)
    pedido.agora_mesmo = agora - pedido.desde < timedelta(minutes=1)
    pedido.atrasado = bool(limite and agora - pedido.desde > limite)
    pedido.acao_rotulo, pedido.acao_proximo = ACOES.get(pedido.status, (None, None))
    pedido.pode_cancelar = pedido.status in STATUS_ABERTOS
    pedido.whatsapp_url = link_whatsapp(pedido, request)
    pedido.pago_online = any(p.status == "aprovado" for p in pedido.pagamentos.all())
    return pedido


def colunas_do_quadro(request, agora=None):
    agora = agora or timezone.now()
    hoje = timezone.localdate(agora)
    pedidos = (
        Pedido.objects.filter(Q(status__in=STATUS_ABERTOS) | Q(status=S.CONCLUIDO, atualizado_em__date=hoje))
        .prefetch_related("itens", "historico", "pagamentos")
    )
    por_status = {status: [] for status, _ in COLUNAS}
    for pedido in pedidos:
        por_status[pedido.status].append(preparar_cartao(pedido, request, agora))

    colunas = []
    for status, titulo in COLUNAS:
        lista = por_status[status]
        # fila: o mais antigo primeiro (quem espera há mais tempo); concluídos: o mais recente em cima
        lista.sort(key=lambda p: p.desde, reverse=(status == S.CONCLUIDO))
        colunas.append({"chave": status, "titulo": titulo, "pedidos": lista, "quantidade": len(lista)})
    return colunas
