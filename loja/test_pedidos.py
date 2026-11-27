"""Pedidos: código de acompanhamento, histórico de status, dados do cliente,
idempotência da API e página pública de acompanhamento."""

import json
import re
from decimal import Decimal
from unittest import mock

from django.test import Client
from django.urls import reverse

from .models import ConfiguracaoLoja, HistoricoStatus, ItemPedido, Pedido, TAMANHO_CODIGO
from .tests import BaseLojaTestCase

S = Pedido.Status


def post_pedido(payload, client=None):
    client = client or Client(enforce_csrf_checks=True)
    client.get(reverse("home"))  # define o cookie CSRF
    return client.post(
        reverse("criar_pedido"), data=json.dumps(payload), content_type="application/json",
        HTTP_X_CSRFTOKEN=client.cookies["csrftoken"].value,
    )


# ============================================================
# Modelo: código e histórico
# ============================================================

class CodigoEHistoricoTests(BaseLojaTestCase):
    def test_codigo_e_gerado_com_formato_e_nao_repete(self):
        codigos = {Pedido.objects.create(nome_cliente=f"c{i}").codigo for i in range(60)}
        self.assertEqual(len(codigos), 60)
        for codigo in codigos:
            self.assertRegex(codigo, rf"^[a-z0-9]{{{TAMANHO_CODIGO}}}$")

    def test_codigo_ja_informado_e_mantido(self):
        self.assertEqual(Pedido.objects.create(nome_cliente="x", codigo="abcdefghij12").codigo, "abcdefghij12")

    def test_criar_pedido_registra_o_primeiro_evento(self):
        pedido = Pedido.objects.create(nome_cliente="Ana")
        self.assertEqual([h.status for h in pedido.historico.all()], [S.PENDENTE])

    def test_cada_mudanca_de_status_vira_um_evento_na_ordem(self):
        pedido = Pedido.objects.create(nome_cliente="Ana")
        for novo in (S.CONFIRMADO, S.PREPARANDO, S.CONCLUIDO):
            pedido.status = novo
            pedido.save()
        self.assertEqual([h.status for h in pedido.historico.all()], [S.PENDENTE, S.CONFIRMADO, S.PREPARANDO, S.CONCLUIDO])

    def test_salvar_sem_mudar_o_status_nao_cria_evento(self):
        pedido = Pedido.objects.create(nome_cliente="Ana")
        pedido.observacoes = "sem gelo"
        pedido.save()
        pedido.save(update_fields=["total"])
        pedido.recalcular_total()
        self.assertEqual(pedido.historico.count(), 1)

    def test_mudanca_em_instancia_carregada_do_banco_tambem_conta(self):
        criado = Pedido.objects.create(nome_cliente="Ana")
        carregado = Pedido.objects.get(pk=criado.pk)  # o painel sempre trabalha assim
        carregado.status = S.CANCELADO
        carregado.save(update_fields=["status"])
        self.assertEqual([h.status for h in criado.historico.all()], [S.PENDENTE, S.CANCELADO])

    def test_historico_some_junto_com_o_pedido(self):
        pedido = Pedido.objects.create(nome_cliente="Ana")
        pedido.delete()
        self.assertEqual(HistoricoStatus.objects.count(), 0)


# ============================================================
# API: dados do cliente, código e idempotência
# ============================================================

class DadosDoClienteNaApiTests(BaseLojaTestCase):
    def _item(self):
        return [{"id": self.garrafa.id, "quantity": 1}]

    def test_grava_nome_telefone_entrega_endereco_e_observacoes(self):
        resposta = post_pedido({
            "itens": self._item(), "nome": "  Maria Souza  ", "telefone": "(61) 99876-5432",
            "forma_entrega": "entrega", "endereco": " QR 629 conj 3 casa 5 ", "observacoes": " sem gelo ",
        })
        self.assertEqual(resposta.status_code, 200)
        p = Pedido.objects.get()
        self.assertEqual((p.nome_cliente, p.telefone_cliente, p.forma_entrega, p.endereco_entrega, p.observacoes),
                         ("Maria Souza", "61998765432", "entrega", "QR 629 conj 3 casa 5", "sem gelo"))

    def test_telefone_e_normalizado_e_o_invalido_e_ignorado(self):
        casos = [("+55 61 99876-5432", "61998765432"), ("5561998765432", "61998765432"), ("6133334444", "6133334444"),
                 ("(61) 3333-4444", "6133334444"), ("123", ""), ("abc", ""), ("", ""), (None, ""), (61998765432, "61998765432"),
                 ("99876-5432", ""), ("0800 123 4567 89", "")]
        for entrada, esperado in casos:
            Pedido.objects.all().delete()
            self.assertEqual(post_pedido({"itens": self._item(), "telefone": entrada}).status_code, 200, entrada)
            self.assertEqual(Pedido.objects.get().telefone_cliente, esperado, f"{entrada!r}")

    def test_retirada_descarta_o_endereco_mesmo_que_venha(self):
        post_pedido({"itens": self._item(), "forma_entrega": "retirada", "endereco": "Rua X"})
        self.assertEqual(Pedido.objects.get().endereco_entrega, "")

    def test_forma_de_entrega_invalida_vira_retirada(self):
        post_pedido({"itens": self._item(), "forma_entrega": "drone", "endereco": "Rua X"})
        p = Pedido.objects.get()
        self.assertEqual((p.forma_entrega, p.endereco_entrega), ("retirada", ""))

    def test_sem_nome_o_pedido_nao_se_perde(self):
        post_pedido({"itens": self._item()})
        self.assertEqual(Pedido.objects.get().nome_cliente, "Cliente do site")

    def test_textos_sao_cortados_no_tamanho_do_campo(self):
        post_pedido({"itens": self._item(), "nome": "n" * 500, "forma_entrega": "entrega", "endereco": "e" * 500, "observacoes": "o" * 5000})
        p = Pedido.objects.get()
        self.assertEqual((len(p.nome_cliente), len(p.endereco_entrega), len(p.observacoes)), (100, 200, 500))

    def test_corpo_que_nao_e_objeto_json_e_recusado(self):
        for corpo in ([], "texto", 5, None):
            self.assertEqual(post_pedido(corpo).status_code, 400, corpo)
        self.assertEqual(Pedido.objects.count(), 0)

    def test_resposta_traz_codigo_e_link_de_acompanhamento(self):
        dados = post_pedido({"itens": self._item(), "nome": "Ana"}).json()
        p = Pedido.objects.get()
        self.assertEqual(dados["codigo"], p.codigo)
        self.assertEqual(dados["acompanhar_url"], f"/pedido/{p.codigo}/")
        self.assertEqual((dados["pedido_id"], dados["total"], dados["repetido"]), (p.id, 13.9, False))
        self.assertEqual(self.client.get(dados["acompanhar_url"]).status_code, 200)


class CodigoVindoDoNavegadorTests(BaseLojaTestCase):
    def _item(self):
        return [{"id": self.garrafa.id, "quantity": 1}]

    def test_codigo_valido_e_usado_para_o_link_da_mensagem_bater(self):
        dados = post_pedido({"itens": self._item(), "codigo": "abc123def456"}).json()
        self.assertEqual(dados["codigo"], "abc123def456")
        self.assertEqual(Pedido.objects.get().codigo, "abc123def456")

    def test_maiusculas_sao_aceitas_como_minusculas(self):
        self.assertEqual(post_pedido({"itens": self._item(), "codigo": "ABC123DEF456"}).json()["codigo"], "abc123def456")

    def test_codigo_mal_formado_e_ignorado_e_o_servidor_gera_outro(self):
        for ruim in ("abc", "x" * 13, "abc-def-ghij", "'; drop table", "../../etc/pa", "ççççççççççç", 123456789012, ["a"], {"a": 1}):
            Pedido.objects.all().delete()
            dados = post_pedido({"itens": self._item(), "codigo": ruim}).json()
            self.assertRegex(dados["codigo"], r"^[a-z0-9]{12}$", ruim)
            self.assertNotEqual(dados["codigo"], ruim)

    def test_mesmo_codigo_duas_vezes_nao_duplica_o_pedido(self):
        """Cliente tocou duas vezes em 'Finalizar': continua sendo UM pedido."""
        primeiro = post_pedido({"itens": self._item(), "codigo": "abc123def456", "nome": "Ana"}).json()
        segundo = post_pedido({"itens": self._item(), "codigo": "abc123def456", "nome": "Ana"}).json()
        self.assertEqual(Pedido.objects.count(), 1)
        self.assertEqual((primeiro["repetido"], segundo["repetido"]), (False, True))
        self.assertEqual(primeiro["pedido_id"], segundo["pedido_id"])

    def test_repetir_o_codigo_nao_altera_o_pedido_que_ja_existe(self):
        post_pedido({"itens": self._item(), "codigo": "abc123def456", "nome": "Ana"})
        post_pedido({"itens": [{"id": self.manga.id, "quantity": 9}], "codigo": "abc123def456", "nome": "Outra pessoa"})
        p = Pedido.objects.get()
        self.assertEqual((p.nome_cliente, p.itens.count(), p.total), ("Ana", 1, Decimal("13.90")))

    def test_repeticao_responde_mesmo_se_agora_um_item_estiver_esgotado(self):
        post_pedido({"itens": self._item(), "codigo": "abc123def456"})
        self.garrafa.disponivel = False
        self.garrafa.save()
        resposta = post_pedido({"itens": self._item(), "codigo": "abc123def456"})
        self.assertEqual((resposta.status_code, resposta.json()["repetido"]), (200, True))

    def test_pedidos_diferentes_com_codigos_diferentes(self):
        post_pedido({"itens": self._item(), "codigo": "aaaaaaaaaaaa"})
        post_pedido({"itens": self._item(), "codigo": "bbbbbbbbbbbb"})
        self.assertEqual(Pedido.objects.count(), 2)


class AtomicidadeDoPedidoTests(BaseLojaTestCase):
    def test_se_falhar_ao_gravar_um_item_nao_sobra_pedido_pela_metade(self):
        client = Client(enforce_csrf_checks=True, raise_request_exception=False)
        with mock.patch.object(ItemPedido.objects, "create", side_effect=RuntimeError("falha simulada")):
            resposta = post_pedido({"itens": [{"id": self.garrafa.id, "quantity": 1}], "nome": "Ana"}, client=client)
        self.assertEqual(resposta.status_code, 500)
        self.assertEqual(Pedido.objects.count(), 0)  # nada ficou gravado


# ============================================================
# Página pública de acompanhamento
# ============================================================

class AcompanhamentoTests(BaseLojaTestCase):
    def setUp(self):
        config = ConfiguracaoLoja.obter()
        config.endereco = "QR 629 conjunto 3 casa 5"
        config.save()
        dados = post_pedido({
            "itens": [{"id": self.garrafa.id, "quantity": 2}, {"id": f"combo-{self.combo.id}", "quantity": 1}],
            "nome": "Maria Souza", "telefone": "(61) 99876-5432", "observacoes": "sem granola",
        }).json()
        self.pedido = Pedido.objects.get(pk=dados["pedido_id"])
        self.url = reverse("acompanhar", args=[self.pedido.codigo])

    def test_mostra_itens_total_e_cumprimenta_pelo_primeiro_nome(self):
        r = self.client.get(self.url)
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, f"Pedido #{self.pedido.pk}")
        self.assertContains(r, "Maria, acompanhe seu pedido")
        self.assertContains(r, "2× Açaí na Garrafa")
        self.assertContains(r, "1× Combo Suco")
        self.assertContains(r, "41,70")  # 2 × 13,90 + 13,90
        self.assertContains(r, "sem granola")

    def test_nao_expoe_telefone_do_cliente(self):
        html = self.client.get(self.url).content.decode()
        # (o campo de exemplo do formulário do carrinho mostra "(61) 99999-9999";
        # por isso procuramos pedaços do número REAL do cliente, não só o DDD)
        for trecho in ("99876", "61998765432", "(61) 99876", "9876-5432"):
            self.assertNotIn(trecho, html)

    def test_pagina_pessoal_nao_e_indexada_nem_guardada_em_cache(self):
        r = self.client.get(self.url)
        self.assertContains(r, 'name="robots" content="noindex, nofollow"')
        self.assertIn("no-store", r["Cache-Control"])

    def test_retirada_mostra_o_endereco_da_loja_e_entrega_mostra_o_do_cliente(self):
        self.assertContains(self.client.get(self.url), "Retirada em:</strong> QR 629 conjunto 3 casa 5")
        self.pedido.forma_entrega = "entrega"
        self.pedido.endereco_entrega = "Rua das Flores, 10"
        self.pedido.save()
        r = self.client.get(self.url)
        self.assertContains(r, "Entrega em:</strong> Rua das Flores, 10")
        self.assertNotContains(r, "Retirada em:")

    def test_codigos_inexistentes_ou_mal_formados_dao_404(self):
        for codigo in ("aaaaaaaaaaaa", "abc", "ABCDEFGHIJKL", "x" * 13, "abc-def-ghij", "%27%3Bdrop"):
            self.assertEqual(self.client.get(f"/pedido/{codigo}/").status_code, 404, codigo)
            self.assertEqual(self.client.get(f"/pedido/{codigo}/status/").status_code, 404, codigo)

    def test_numero_do_pedido_nao_serve_de_chave(self):
        self.assertEqual(self.client.get(f"/pedido/{self.pedido.pk}/").status_code, 404)

    def test_so_aceita_get(self):
        for metodo in ("post", "put", "delete"):
            self.assertEqual(getattr(self.client, metodo)(self.url).status_code, 405, metodo)

    def test_nome_com_html_e_escapado(self):
        self.pedido.nome_cliente = "<script>alert(1)</script> Hacker"
        self.pedido.observacoes = "<img src=x onerror=alert(2)>"
        self.pedido.save()
        html = self.client.get(self.url).content.decode()
        self.assertNotIn("<script>alert(1)</script>", html)
        self.assertNotIn("<img src=x onerror", html)

    def test_pagina_nao_vaza_sintaxe_de_template(self):
        html = self.client.get(self.url).content.decode()
        for sobra in ("{#", "#}", "{%", "%}", "{{", "}}"):
            self.assertNotIn(sobra, html, sobra)

    def test_resumo_flutuante_do_carrinho_fica_escondido_nesta_pagina(self):
        self.assertContains(self.client.get(self.url), '<body class="pagina-acompanhamento">')
        self.assertNotContains(self.client.get(reverse("cardapio")), "pagina-acompanhamento")

    def test_atualizacao_automatica_para_quando_o_pedido_termina(self):
        self.assertContains(self.client.get(self.url), 'data-final="false"')
        self.pedido.status = S.CONCLUIDO
        self.pedido.save()
        self.assertContains(self.client.get(self.url), 'data-final="true"')


class LinhaDoTempoTests(BaseLojaTestCase):
    def _status(self, pedido):
        return self.client.get(reverse("acompanhar_status", args=[pedido.codigo])).json()

    def _pedido(self, **extra):
        return Pedido.objects.create(nome_cliente="Ana", total=Decimal("10"), **extra)

    def test_recem_criado_so_a_primeira_etapa(self):
        d = self._status(self._pedido())
        self.assertEqual([e["feita"] for e in d["etapas"]], [True, False, False, False])
        self.assertEqual([e["atual"] for e in d["etapas"]], [True, False, False, False])
        self.assertEqual((d["status"], d["rotulo"], d["final"], d["cancelado"]), ("pendente", "Pedido recebido", False, False))

    def test_cada_status_avanca_a_linha_do_tempo(self):
        esperado = {S.CONFIRMADO: [True, True, False, False], S.PREPARANDO: [True, True, True, False], S.CONCLUIDO: [True, True, True, True]}
        for status, feitas in esperado.items():
            pedido = self._pedido(status=status)
            d = self._status(pedido)
            self.assertEqual([e["feita"] for e in d["etapas"]], feitas, status)
            self.assertEqual(d["final"], status == S.CONCLUIDO, status)

    def test_hora_so_aparece_nas_etapas_ja_cumpridas_no_formato_hh_mm(self):
        pedido = self._pedido()
        pedido.status = S.CONFIRMADO
        pedido.save()
        etapas = self._status(pedido)["etapas"]
        self.assertRegex(etapas[0]["hora"], r"^\d\d:\d\d$")
        self.assertRegex(etapas[1]["hora"], r"^\d\d:\d\d$")
        self.assertEqual((etapas[2]["hora"], etapas[3]["hora"]), ("", ""))

    def test_pedido_cancelado(self):
        d = self._status(self._pedido(status=S.CANCELADO))
        self.assertEqual((d["cancelado"], d["final"], d["rotulo"]), (True, True, "Pedido cancelado"))
        self.assertFalse(any(e["feita"] for e in d["etapas"]))

    def test_cancelado_no_meio_do_caminho_mostra_o_aviso_e_nao_a_linha_do_tempo(self):
        pedido = self._pedido()
        for novo in (S.CONFIRMADO, S.CANCELADO):
            pedido.status = novo
            pedido.save()
        html = self.client.get(reverse("acompanhar", args=[pedido.codigo])).content.decode()
        self.assertIn("Seu pedido foi cancelado", html)
        self.assertNotIn('class="timeline"', html)

    def test_texto_final_depende_de_retirada_ou_entrega(self):
        retirada = self._status(self._pedido(status=S.CONCLUIDO, forma_entrega="retirada"))
        entrega = self._status(self._pedido(status=S.CONCLUIDO, forma_entrega="entrega"))
        self.assertEqual(retirada["rotulo"], "Pronto para retirada")
        self.assertEqual(entrega["rotulo"], "Pedido entregue")

    def test_pedido_antigo_sem_historico_nao_quebra(self):
        pedido = self._pedido(status=S.PREPARANDO)
        pedido.historico.all().delete()  # como um pedido criado antes da migration, sem evento
        d = self._status(pedido)
        self.assertEqual([e["feita"] for e in d["etapas"]], [True, True, True, False])
        self.assertEqual([e["hora"] for e in d["etapas"]], ["", "", "", ""])
