import json
import re
from datetime import timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.db import connection
from django.test import RequestFactory, TestCase
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from financeiro.models import Venda
from loja.models import HistoricoStatus, ItemPedido, Pedido
from pagamentos.models import Pagamento

from .pedidos import ACOES, colunas_do_quadro, link_whatsapp, mensagem_whatsapp, momento_do_status

S = Pedido.Status
HTMX = {"HTTP_HX_REQUEST": "true"}


def novo_pedido(nome="Ana", status=S.PENDENTE, itens=(("Suco de Manga", 2, "8.00"),), **extra):
    pedido = Pedido.objects.create(nome_cliente=nome, **extra)
    for nome_item, qtd, preco in itens:
        ItemPedido.objects.create(pedido=pedido, nome_produto=nome_item, quantidade=qtd, preco_unitario=Decimal(preco))
    pedido.recalcular_total()
    if status != S.PENDENTE:
        pedido.status = status
        pedido.save()
    return pedido


def envelhecer(pedido, minutos):
    """Faz o pedido (e seu último evento) parecerem criados há `minutos` minutos."""
    quando = timezone.now() - timedelta(minutes=minutos)
    Pedido.objects.filter(pk=pedido.pk).update(criado_em=quando)
    HistoricoStatus.objects.filter(pedido=pedido).update(em=quando)
    pedido.refresh_from_db()
    return pedido


class QuadroBase(TestCase):
    @classmethod
    def setUpTestData(cls):
        User = get_user_model()
        cls.staff = User.objects.create_user("gela", password="senha-forte-123", is_staff=True)
        cls.cliente = User.objects.create_user("cliente", password="senha-forte-123")

    def entrar(self):
        self.client.login(username="gela", password="senha-forte-123")


class AcessoAoQuadroTests(QuadroBase):
    def test_so_administrador_ve_e_mexe_nos_pedidos(self):
        pedido = novo_pedido()
        rotas_get = [reverse("painel_pedidos"), reverse("painel_pedidos_quadro"), reverse("painel_pedidos_novos"),
                     reverse("painel_pedido_comanda", args=[pedido.pk])]
        rotas_post = [reverse("painel_pedido_avancar", args=[pedido.pk]), reverse("painel_pedido_cancelar", args=[pedido.pk])]
        for logado in (False, True):
            if logado:
                self.client.login(username="cliente", password="senha-forte-123")
            for rota in rotas_get:
                resposta = self.client.get(rota)
                self.assertEqual(resposta.status_code, 302, rota)
                self.assertIn(reverse("dashboard_login"), resposta["Location"], rota)
            for rota in rotas_post:
                self.assertEqual(self.client.post(rota, {"de": "pendente"}).status_code, 302, rota)
        pedido.refresh_from_db()
        self.assertEqual(pedido.status, S.PENDENTE)  # ninguém sem permissão mexeu

    def test_acoes_so_aceitam_post_e_leituras_so_get(self):
        self.entrar()
        pedido = novo_pedido()
        for rota in (reverse("painel_pedido_avancar", args=[pedido.pk]), reverse("painel_pedido_cancelar", args=[pedido.pk])):
            self.assertEqual(self.client.get(rota).status_code, 405, rota)
        for rota in (reverse("painel_pedidos_quadro"), reverse("painel_pedidos_novos"), reverse("painel_pedido_comanda", args=[pedido.pk])):
            self.assertEqual(self.client.post(rota).status_code, 405, rota)

    def test_pedido_inexistente_da_404(self):
        self.entrar()
        self.assertEqual(self.client.post(reverse("painel_pedido_avancar", args=[9999]), {"de": "pendente"}).status_code, 404)
        self.assertEqual(self.client.get(reverse("painel_pedido_comanda", args=[9999])).status_code, 404)


class ColunasDoQuadroTests(QuadroBase):
    def setUp(self):
        self.entrar()

    def _colunas(self):
        return {c["chave"]: c["pedidos"] for c in self.client.get(reverse("painel_pedidos")).context["colunas"]}

    def test_cada_pedido_na_sua_coluna_e_cancelados_ficam_de_fora(self):
        p1, p2, p3, p4 = (novo_pedido(s, status=s) for s in (S.PENDENTE, S.CONFIRMADO, S.PREPARANDO, S.CONCLUIDO))
        cancelado = novo_pedido("Cancelado", status=S.CANCELADO)
        colunas = self._colunas()
        self.assertEqual([p.pk for p in colunas[S.PENDENTE]], [p1.pk])
        self.assertEqual([p.pk for p in colunas[S.CONFIRMADO]], [p2.pk])
        self.assertEqual([p.pk for p in colunas[S.PREPARANDO]], [p3.pk])
        self.assertEqual([p.pk for p in colunas[S.CONCLUIDO]], [p4.pk])
        self.assertNotIn(cancelado.pk, [p.pk for lista in colunas.values() for p in lista])

    def test_concluidos_so_de_hoje(self):
        hoje = novo_pedido("Hoje", status=S.CONCLUIDO)
        ontem = novo_pedido("Ontem", status=S.CONCLUIDO)
        Pedido.objects.filter(pk=ontem.pk).update(atualizado_em=timezone.now() - timedelta(days=1, hours=1))
        self.assertEqual([p.pk for p in self._colunas()[S.CONCLUIDO]], [hoje.pk])

    def test_fila_do_mais_antigo_para_o_mais_novo_e_concluidos_o_inverso(self):
        velho = envelhecer(novo_pedido("Velho"), 30)
        novo = novo_pedido("Novo")
        meio = envelhecer(novo_pedido("Meio"), 10)
        self.assertEqual([p.pk for p in self._colunas()[S.PENDENTE]], [velho.pk, meio.pk, novo.pk])
        c1 = novo_pedido("C1", status=S.CONCLUIDO)
        c2 = novo_pedido("C2", status=S.CONCLUIDO)
        HistoricoStatus.objects.filter(pedido=c1, status=S.CONCLUIDO).update(em=timezone.now() - timedelta(minutes=20))
        self.assertEqual([p.pk for p in self._colunas()[S.CONCLUIDO]], [c2.pk, c1.pk])

    def test_destaque_de_pedido_esperando_demais(self):
        atrasado = envelhecer(novo_pedido("Atrasado"), 10)   # novos: limite 5 min
        em_dia = envelhecer(novo_pedido("EmDia"), 2)
        preparando = envelhecer(novo_pedido("Preparando", status=S.PREPARANDO), 20)  # preparo: limite 30 min
        por_pk = {p.pk: p for lista in self._colunas().values() for p in lista}
        self.assertTrue(por_pk[atrasado.pk].atrasado)
        self.assertFalse(por_pk[em_dia.pk].atrasado)
        self.assertFalse(por_pk[preparando.pk].atrasado)
        self.assertContains(self.client.get(reverse("painel_pedidos")), "aguardando")

    def test_concluido_nunca_fica_atrasado(self):
        concluido = envelhecer(novo_pedido(status=S.CONCLUIDO), 600)
        self.assertFalse(self._colunas()[S.CONCLUIDO][0].atrasado)

    def test_tempo_conta_desde_que_entrou_na_etapa_atual_nao_desde_a_criacao(self):
        pedido = envelhecer(novo_pedido(), 120)             # criado há 2 horas...
        pedido.status = S.CONFIRMADO                         # ...confirmado agora
        pedido.save()
        self.assertLess(timezone.now() - momento_do_status(Pedido.objects.prefetch_related("historico").get(pk=pedido.pk)), timedelta(seconds=5))

    def test_sem_historico_cai_na_data_de_criacao(self):
        pedido = novo_pedido()
        pedido.historico.all().delete()
        self.assertEqual(momento_do_status(Pedido.objects.prefetch_related("historico").get(pk=pedido.pk)), pedido.criado_em)

    def test_cartao_mostra_dados_do_pedido(self):
        novo_pedido("Maria Souza", forma_entrega="entrega", endereco_entrega="Rua das Flores, 10", observacoes="sem granola",
                    telefone_cliente="61998765432", itens=(("Açaí na Garrafa", 2, "13.90"), ("Pão de Queijo", 3, "2.00")))
        resposta = self.client.get(reverse("painel_pedidos"))
        for trecho in ("Maria Souza", "Entrega — Rua das Flores, 10", "sem granola", "Açaí na Garrafa", "Pão de Queijo", "33,80"):
            self.assertContains(resposta, trecho)
        self.assertContains(resposta, "agora")  # acabou de chegar

    def test_tempo_aparece_como_agora_ou_ha_x_minutos(self):
        self.entrar()
        novo_pedido("Recente")
        antigo = envelhecer(novo_pedido("Antigo"), 12)
        html = self.client.get(reverse("painel_pedidos")).content.decode()
        self.assertRegex(html, r"há 1[12]\sminutos")  # \s: o Django usa espaço inquebrável (\xa0)
        self.assertNotIn("há 0 minuto", html)
        cartoes = {p.nome_cliente: p for c in colunas_do_quadro(RequestFactory().get("/")) for p in c["pedidos"]}
        self.assertTrue(cartoes["Recente"].agora_mesmo)
        self.assertFalse(cartoes["Antigo"].agora_mesmo)

    def test_retirada_e_pago_online(self):
        pedido = novo_pedido("Joana")
        Pagamento.objects.create(pedido=pedido, valor=pedido.total, status=Pagamento.Status.APROVADO)
        resposta = self.client.get(reverse("painel_pedidos"))
        self.assertContains(resposta, "Retirada na loja")
        self.assertContains(resposta, "Pago online")

    def test_nao_pago_nao_mostra_pago_online(self):
        novo_pedido("Joana")
        self.assertNotContains(self.client.get(reverse("painel_pedidos")), "Pago online")

    def test_texto_do_cliente_e_escapado(self):
        novo_pedido('"><script>alert(1)</script>', observacoes="<img src=x onerror=alert(2)>", forma_entrega="entrega",
                    endereco_entrega="<b>rua</b>")
        html = self.client.get(reverse("painel_pedidos")).content.decode()
        for perigoso in ("<script>alert(1)</script>", "<img src=x onerror", "<b>rua</b>"):
            self.assertNotIn(perigoso, html)
        # a confirmação de cancelar leva o nome dentro de um atributo: aspas precisam estar escapadas
        self.assertNotIn('hx-confirm="Cancelar o pedido #1 de "><script>', html)

    def test_paginas_nao_vazam_sintaxe_de_template(self):
        novo_pedido()
        for rota in (reverse("painel_pedidos"), reverse("painel_pedidos_quadro")):
            html = self.client.get(rota).content.decode()
            for sobra in ("{#", "#}", "{%", "%}", "{{", "}}"):
                self.assertNotIn(sobra, html, f"{sobra} em {rota}")

    def test_numero_de_consultas_nao_cresce_com_o_numero_de_pedidos(self):
        novo_pedido()
        self.client.get(reverse("painel_pedidos"))
        with CaptureQueriesContext(connection) as poucas:
            self.client.get(reverse("painel_pedidos"))
        for i in range(15):
            p = novo_pedido(f"C{i}", telefone_cliente="61998765432", itens=(("A", 1, "5"), ("B", 2, "6")))
            Pagamento.objects.create(pedido=p, valor=p.total)
        with CaptureQueriesContext(connection) as muitas:
            self.client.get(reverse("painel_pedidos"))
        self.assertEqual(len(poucas), len(muitas))  # sem consulta por pedido (N+1)

    def test_parcial_nao_traz_a_pagina_inteira(self):
        novo_pedido()
        html = self.client.get(reverse("painel_pedidos_quadro")).content.decode()
        self.assertIn("quadro__coluna", html)
        self.assertNotIn("<html", html)


class AvancarEEtapasTests(QuadroBase):
    def setUp(self):
        self.entrar()

    def _avancar(self, pedido, de=None, **extra):
        return self.client.post(reverse("painel_pedido_avancar", args=[pedido.pk]), {"de": de if de is not None else pedido.status}, **extra)

    def test_percorre_todas_as_etapas_e_cada_uma_vira_evento_no_historico(self):
        pedido = novo_pedido()
        for esperado in (S.CONFIRMADO, S.PREPARANDO, S.CONCLUIDO):
            self._avancar(pedido, **HTMX)
            pedido.refresh_from_db()
            self.assertEqual(pedido.status, esperado)
        self.assertEqual([h.status for h in pedido.historico.all()], [S.PENDENTE, S.CONFIRMADO, S.PREPARANDO, S.CONCLUIDO])

    def test_botao_desatualizado_nao_pula_etapa(self):
        """Duas pessoas olhando o mesmo quadro: a 2ª clica em 'Confirmar' depois que a 1ª já confirmou."""
        pedido = novo_pedido()
        self._avancar(pedido, de=S.PENDENTE, **HTMX)          # 1ª pessoa: pendente -> confirmado
        resposta = self._avancar(pedido, de=S.PENDENTE, **HTMX)  # 2ª pessoa, com a tela velha
        pedido.refresh_from_db()
        self.assertEqual(pedido.status, S.CONFIRMADO)         # NÃO foi para "preparando"
        aviso = json.loads(resposta["HX-Trigger"])["painel-aviso"]
        self.assertIn("já mudou de etapa", aviso)

    def test_sem_o_campo_de_nao_faz_nada(self):
        pedido = novo_pedido()
        self.client.post(reverse("painel_pedido_avancar", args=[pedido.pk]))
        self.client.post(reverse("painel_pedido_avancar", args=[pedido.pk]), {"de": ""})
        self.client.post(reverse("painel_pedido_avancar", args=[pedido.pk]), {"de": "lixo"})
        pedido.refresh_from_db()
        self.assertEqual(pedido.status, S.PENDENTE)

    def test_concluido_e_cancelado_nao_avancam(self):
        for status in (S.CONCLUIDO, S.CANCELADO):
            pedido = novo_pedido(status=status)
            self._avancar(pedido, de=status)
            pedido.refresh_from_db()
            self.assertEqual(pedido.status, status)

    def test_htmx_devolve_o_quadro_ja_com_o_cartao_na_nova_coluna(self):
        pedido = novo_pedido("Zeca")
        resposta = self._avancar(pedido, **HTMX)
        html = resposta.content.decode()
        self.assertNotIn("<html", html)
        coluna_confirmados = html.split("quadro__coluna--confirmado")[1].split("quadro__coluna--preparando")[0]
        self.assertIn(f'id="pedido-{pedido.pk}"', coluna_confirmados)
        self.assertNotIn("HX-Trigger", resposta)  # sucesso normal: sem aviso

    def test_sem_javascript_volta_para_o_quadro_com_mensagem(self):
        pedido = novo_pedido()
        self._avancar(pedido)                         # confirma
        resposta = self._avancar(pedido, de=S.PENDENTE, follow=True)  # tela velha, sem HTMX
        self.assertRedirects(resposta, reverse("painel_pedidos"))
        self.assertContains(resposta, "já mudou de etapa")

    def test_aviso_do_servidor_e_json_valido_e_cabecalho_so_ascii(self):
        pedido = novo_pedido()
        self._avancar(pedido, **HTMX)
        resposta = self._avancar(pedido, de=S.PENDENTE, **HTMX)
        cabecalho = resposta["HX-Trigger"]
        cabecalho.encode("ascii")                      # não pode ter acento cru no cabeçalho HTTP
        self.assertIn("já mudou", json.loads(cabecalho)["painel-aviso"])

    def test_concluir_pelo_quadro_gera_a_venda_no_caixa(self):
        pedido = novo_pedido(itens=(("Açaí", 1, "13.90"),), status=S.PREPARANDO)
        self.assertEqual(Venda.objects.count(), 0)
        self._avancar(pedido, **HTMX)
        venda = Venda.objects.get()
        self.assertEqual((venda.pedido, venda.valor, venda.origem), (pedido, Decimal("13.90"), "site"))

    def test_so_a_proxima_etapa_e_a_unica_acao_oferecida(self):
        self.assertEqual({k: v[1] for k, v in ACOES.items()},
                         {S.PENDENTE: S.CONFIRMADO, S.CONFIRMADO: S.PREPARANDO, S.PREPARANDO: S.CONCLUIDO})


class CancelarPedidoTests(QuadroBase):
    def setUp(self):
        self.entrar()

    def test_cancela_em_qualquer_etapa_aberta(self):
        for status in (S.PENDENTE, S.CONFIRMADO, S.PREPARANDO):
            pedido = novo_pedido(status=status)
            resposta = self.client.post(reverse("painel_pedido_cancelar", args=[pedido.pk]), {"de": status}, **HTMX)
            pedido.refresh_from_db()
            self.assertEqual(pedido.status, S.CANCELADO, status)
            self.assertIn("cancelado", json.loads(resposta["HX-Trigger"])["painel-aviso"])

    def test_nao_cancela_o_que_ja_foi_concluido_ou_mudou(self):
        concluido = novo_pedido(status=S.CONCLUIDO)
        self.client.post(reverse("painel_pedido_cancelar", args=[concluido.pk]), {"de": S.CONCLUIDO}, **HTMX)
        concluido.refresh_from_db()
        self.assertEqual(concluido.status, S.CONCLUIDO)
        pendente = novo_pedido()
        self.client.post(reverse("painel_pedido_avancar", args=[pendente.pk]), {"de": S.PENDENTE})
        self.client.post(reverse("painel_pedido_cancelar", args=[pendente.pk]), {"de": S.PENDENTE}, **HTMX)  # tela velha
        pendente.refresh_from_db()
        self.assertEqual(pendente.status, S.CONFIRMADO)

    def test_cancelado_some_do_quadro(self):
        pedido = novo_pedido("Sumiu")
        self.client.post(reverse("painel_pedido_cancelar", args=[pedido.pk]), {"de": S.PENDENTE})
        self.assertNotContains(self.client.get(reverse("painel_pedidos")), "Sumiu")


class WhatsAppDoPedidoTests(QuadroBase):
    def _req(self):
        return RequestFactory().get("/")

    def test_sem_telefone_nao_ha_link(self):
        self.assertIsNone(link_whatsapp(novo_pedido(), self._req()))

    def test_link_usa_o_telefone_com_ddi_55(self):
        pedido = novo_pedido(telefone_cliente="61998765432")
        self.assertTrue(link_whatsapp(pedido, self._req()).startswith("https://wa.me/5561998765432?text="))

    def test_mensagem_por_etapa(self):
        casos = [
            (S.PENDENTE, "recebemos seu pedido"), (S.CONFIRMADO, "confirmado"), (S.PREPARANDO, "preparado"),
        ]
        for status, trecho in casos:
            pedido = novo_pedido("Maria Souza", status=status)
            texto = mensagem_whatsapp(pedido, "http://x/pedido/abc/")
            self.assertIn("Olá, Maria!", texto)
            self.assertIn(trecho.lower(), texto.lower(), status)

    def test_concluido_depende_de_retirada_ou_entrega(self):
        retirada = novo_pedido(status=S.CONCLUIDO, forma_entrega="retirada")
        entrega = novo_pedido(status=S.CONCLUIDO, forma_entrega="entrega")
        self.assertIn("pronto para retirada", mensagem_whatsapp(retirada, "l"))
        self.assertIn("Bom apetite", mensagem_whatsapp(entrega, "l"))

    def test_mensagem_leva_o_link_absoluto_de_acompanhamento_e_vai_codificada(self):
        pedido = novo_pedido("Ana", telefone_cliente="6133334444")
        url = link_whatsapp(pedido, self._req())
        from urllib.parse import unquote
        texto = unquote(url.split("text=")[1])
        self.assertIn(f"http://testserver/pedido/{pedido.codigo}/", texto)
        self.assertNotIn(" ", url)       # espaços/acentos/quebras viram %XX
        self.assertNotIn("\n", url)

    def test_cartao_so_mostra_o_botao_quando_ha_telefone(self):
        self.entrar()
        novo_pedido("Sem fone")
        self.assertNotContains(self.client.get(reverse("painel_pedidos")), "wa.me/55")
        novo_pedido("Com fone", telefone_cliente="61998765432")
        self.assertContains(self.client.get(reverse("painel_pedidos")), "wa.me/5561998765432")


class ComandaTests(QuadroBase):
    def setUp(self):
        self.entrar()

    def test_comanda_traz_tudo_que_a_cozinha_precisa(self):
        pedido = novo_pedido("Maria Souza", forma_entrega="entrega", endereco_entrega="Rua das Flores, 10", observacoes="sem granola",
                             telefone_cliente="61998765432", itens=(("Açaí na Garrafa", 2, "13.90"),))
        r = self.client.get(reverse("painel_pedido_comanda", args=[pedido.pk]))
        for trecho in (f"PEDIDO #{pedido.pk}", "Maria Souza", "ENTREGA", "Rua das Flores, 10", "2x", "Açaí na Garrafa",
                       "OBS: sem granola", "27,80", "A RECEBER"):
            self.assertContains(r, trecho)

    def test_retirada_e_pago_online(self):
        pedido = novo_pedido()
        Pagamento.objects.create(pedido=pedido, valor=pedido.total, status=Pagamento.Status.APROVADO)
        r = self.client.get(reverse("painel_pedido_comanda", args=[pedido.pk]))
        self.assertContains(r, "RETIRADA NA LOJA")
        self.assertContains(r, "PAGO ONLINE")
        self.assertNotContains(r, "A RECEBER")

    def test_pagina_independente_do_painel_e_nao_indexada(self):
        r = self.client.get(reverse("painel_pedido_comanda", args=[novo_pedido().pk]))
        self.assertContains(r, 'name="robots" content="noindex, nofollow"')
        self.assertNotContains(r, "dashboard-sidebar")
        self.assertContains(r, "@media print")

    def test_imprimir_automatico_so_com_o_parametro(self):
        pedido = novo_pedido()
        url = reverse("painel_pedido_comanda", args=[pedido.pk])
        self.assertNotContains(self.client.get(url), "window.print(); });")
        self.assertContains(self.client.get(url, {"imprimir": "1"}), "window.print(); });")

    def test_texto_do_cliente_e_escapado(self):
        pedido = novo_pedido("<script>alert(1)</script>", observacoes="<img src=x onerror=1>")
        html = self.client.get(reverse("painel_pedido_comanda", args=[pedido.pk])).content.decode()
        self.assertNotIn("<script>alert(1)</script>", html)
        self.assertNotIn("<img src=x", html)

    def test_nao_vaza_sintaxe_de_template(self):
        html = self.client.get(reverse("painel_pedido_comanda", args=[novo_pedido().pk])).content.decode()
        for sobra in ("{#", "#}", "{%", "%}", "{{", "}}"):
            self.assertNotIn(sobra, html, sobra)


class AvisoDePedidoNovoTests(QuadroBase):
    def setUp(self):
        self.entrar()

    def _novos(self, **params):
        return self.client.get(reverse("painel_pedidos_novos"), params).json()

    def test_conta_so_o_que_chegou_depois_do_ultimo_visto(self):
        a, b, c = novo_pedido("A"), novo_pedido("B"), novo_pedido("C")
        d = self._novos(depois=a.pk)
        self.assertEqual((d["novos"], d["ultimo_id"], d["pendentes"]), (2, c.pk, 3))
        self.assertEqual(self._novos(depois=c.pk)["novos"], 0)

    def test_pendentes_so_conta_os_ainda_nao_confirmados(self):
        novo_pedido(status=S.CONFIRMADO)
        novo_pedido()
        self.assertEqual(self._novos(depois=0)["pendentes"], 1)

    def test_parametro_ruim_nao_dispara_alarme_falso(self):
        novo_pedido()
        for ruim in ("abc", "", "-5", "1.5", "99999999999999999999"):
            self.assertEqual(self._novos(depois=ruim)["novos"], 0, ruim)

    def test_banco_vazio(self):
        self.assertEqual(self._novos(depois=0), {"ultimo_id": 0, "novos": 0, "pendentes": 0})

    def test_pagina_do_quadro_entrega_o_ultimo_id_para_o_aviso_nao_tocar_pelos_antigos(self):
        ultimo = novo_pedido().pk
        self.assertContains(self.client.get(reverse("painel_pedidos")), f'data-ultimo-id="{ultimo}"')


class SeloDePendentesTests(QuadroBase):
    def test_selo_no_menu_conta_pedidos_novos(self):
        self.entrar()
        self.assertNotContains(self.client.get(reverse("dashboard")), 'id="badge-pendentes"')
        novo_pedido()
        novo_pedido()
        novo_pedido(status=S.CONFIRMADO)  # não conta
        r = self.client.get(reverse("dashboard"))
        self.assertContains(r, 'id="badge-pendentes">2<')
        self.assertEqual(r.context["pedidos_pendentes_count"], 2)

    def test_menu_aponta_para_o_quadro(self):
        self.entrar()
        self.assertContains(self.client.get(reverse("dashboard")), f'href="{reverse("painel_pedidos")}"')

    def test_site_publico_nao_paga_essa_consulta(self):
        novo_pedido()
        for logado in (False, True):
            if logado:
                self.entrar()
            self.assertNotIn("pedidos_pendentes_count", self.client.get(reverse("home")).context)

    def test_usuario_sem_permissao_nao_recebe_o_numero(self):
        novo_pedido()
        self.client.login(username="cliente", password="senha-forte-123")
        resposta = self.client.get(reverse("dashboard_login"))
        self.assertNotIn("pedidos_pendentes_count", resposta.context)
