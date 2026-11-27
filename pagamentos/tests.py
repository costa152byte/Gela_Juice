import json
from decimal import Decimal
from unittest import mock

from django.test import TestCase, override_settings
from django.urls import reverse

from loja.models import ItemPedido, Pedido, Produto

from .models import Pagamento


class PagamentoTests(TestCase):
    def setUp(self):
        produto = Produto.objects.create(
            nome="Suco de Laranja", categoria="sucos", descricao="x", preco=Decimal("8.00")
        )
        self.pedido = Pedido.objects.create(nome_cliente="João")
        ItemPedido.objects.create(
            pedido=self.pedido, produto=produto, nome_produto=produto.nome,
            preco_unitario=produto.preco, quantidade=2,
        )
        self.pedido.recalcular_total()

    def test_sem_credenciais_volta_pra_home_sem_quebrar(self):
        with override_settings(MERCADOPAGO_ACCESS_TOKEN=""):
            resposta = self.client.get(reverse("iniciar_pagamento", args=[self.pedido.pk]))
        self.assertRedirects(resposta, reverse("home"), fetch_redirect_response=False)
        self.assertEqual(Pagamento.objects.count(), 0)

    def _sdk_falso(self, status="approved", amount=16.0, referencia=None):
        sdk = mock.MagicMock()
        sdk.preference.return_value.create.return_value = {
            "response": {"id": "PREF-1", "init_point": "https://mp.test/checkout/PREF-1"}
        }
        sdk.payment.return_value.get.return_value = {
            "response": {"status": status, "external_reference": referencia if referencia is not None else str(self.pedido.pk),
                         "transaction_amount": amount, "currency_id": "BRL"}
        }
        return sdk

    def test_inicia_pagamento_e_redireciona_pro_checkout(self):
        sdk = self._sdk_falso()
        with mock.patch("pagamentos.services._get_sdk", return_value=sdk):
            resposta = self.client.get(reverse("iniciar_pagamento", args=[self.pedido.pk]))
        self.assertEqual(resposta.status_code, 302)
        self.assertEqual(resposta["Location"], "https://mp.test/checkout/PREF-1")
        pagamento = Pagamento.objects.get()
        self.assertEqual(pagamento.valor, Decimal("16.00"))
        self.assertEqual(pagamento.status, Pagamento.Status.PENDENTE)
        enviado = sdk.preference.return_value.create.call_args[0][0]
        self.assertEqual(enviado["items"][0]["unit_price"], 8.0)
        self.assertEqual(enviado["external_reference"], str(self.pedido.pk))

    def _webhook(self, sdk):
        with mock.patch("pagamentos.services._get_sdk", return_value=sdk):
            return self.client.post(
                reverse("webhook_pagamento"),
                data=json.dumps({"type": "payment", "data": {"id": "PAY-1"}}),
                content_type="application/json",
            )

    def test_webhook_aprovado_confirma_o_pedido(self):
        Pagamento.objects.create(pedido=self.pedido, valor=self.pedido.total, preference_id="PREF-1")
        resposta = self._webhook(self._sdk_falso("approved"))
        self.assertEqual(resposta.status_code, 200)
        self.pedido.refresh_from_db()
        pagamento = Pagamento.objects.get()
        self.assertEqual(pagamento.status, Pagamento.Status.APROVADO)
        self.assertEqual(pagamento.payment_id, "PAY-1")
        self.assertEqual(self.pedido.status, Pedido.Status.CONFIRMADO)

    def test_webhook_rejeitado_nao_confirma_o_pedido(self):
        Pagamento.objects.create(pedido=self.pedido, valor=self.pedido.total)
        self._webhook(self._sdk_falso("rejected"))
        self.pedido.refresh_from_db()
        self.assertEqual(Pagamento.objects.get().status, Pagamento.Status.REJEITADO)
        self.assertEqual(self.pedido.status, Pedido.Status.PENDENTE)

    def test_webhook_ignora_lixo(self):
        resposta = self.client.post(reverse("webhook_pagamento"), data="lixo", content_type="application/json")
        self.assertEqual(resposta.status_code, 200)


    # ---------- conferência do valor e proteção contra regressão ----------

    def test_valor_menor_que_o_do_pedido_nao_confirma_e_marca_divergente(self):
        Pagamento.objects.create(pedido=self.pedido, valor=self.pedido.total)
        self._webhook(self._sdk_falso("approved", amount=1.0))
        self.pedido.refresh_from_db()
        self.assertEqual(Pagamento.objects.get().status, Pagamento.Status.DIVERGENTE)
        self.assertEqual(self.pedido.status, Pedido.Status.PENDENTE)  # não confirmou

    def test_valor_maior_tambem_e_divergente(self):
        Pagamento.objects.create(pedido=self.pedido, valor=self.pedido.total)
        self._webhook(self._sdk_falso("approved", amount=160.0))
        self.assertEqual(Pagamento.objects.get().status, Pagamento.Status.DIVERGENTE)

    def test_valor_exato_com_centavos_confere(self):
        pedido = Pedido.objects.create(nome_cliente="Ana", total=Decimal("27.80"))
        Pagamento.objects.create(pedido=pedido, valor=Decimal("27.80"))
        sdk = self._sdk_falso("approved", amount=27.8, referencia=str(pedido.pk))
        self._webhook(sdk)
        pedido.refresh_from_db()
        self.assertEqual(pedido.status, Pedido.Status.CONFIRMADO)

    def test_sem_valor_na_resposta_nao_confirma(self):
        Pagamento.objects.create(pedido=self.pedido, valor=self.pedido.total)
        sdk = self._sdk_falso("approved")
        sdk.payment.return_value.get.return_value["response"].pop("transaction_amount")
        self._webhook(sdk)
        self.assertEqual(Pagamento.objects.get().status, Pagamento.Status.DIVERGENTE)

    def test_moeda_diferente_de_real_nao_confirma(self):
        Pagamento.objects.create(pedido=self.pedido, valor=self.pedido.total)
        sdk = self._sdk_falso("approved")
        sdk.payment.return_value.get.return_value["response"]["currency_id"] = "USD"
        self._webhook(sdk)
        self.assertEqual(Pagamento.objects.get().status, Pagamento.Status.DIVERGENTE)

    def test_notificacao_repetida_nao_empurra_o_pedido_para_tras(self):
        Pagamento.objects.create(pedido=self.pedido, valor=self.pedido.total)
        self._webhook(self._sdk_falso("approved"))
        self.pedido.status = Pedido.Status.PREPARANDO  # o dono já está preparando
        self.pedido.save()
        self._webhook(self._sdk_falso("approved"))  # o MP reenvia
        self.pedido.refresh_from_db()
        self.assertEqual(self.pedido.status, Pedido.Status.PREPARANDO)

    def test_pagamento_aprovado_de_pedido_cancelado_nao_ressuscita_o_pedido(self):
        Pagamento.objects.create(pedido=self.pedido, valor=self.pedido.total)
        self.pedido.status = Pedido.Status.CANCELADO
        self.pedido.save()
        self._webhook(self._sdk_falso("approved"))
        self.pedido.refresh_from_db()
        self.assertEqual(self.pedido.status, Pedido.Status.CANCELADO)
        self.assertEqual(Pagamento.objects.get().status, Pagamento.Status.APROVADO)  # o registro do pagamento fica

    def test_referencia_que_nao_e_numero_nao_quebra(self):
        for ruim in ("abc", "", "12abc", "../..", "99999999999999999999"):
            resposta = self._webhook(self._sdk_falso("approved", referencia=ruim))
            self.assertEqual(resposta.status_code, 200, ruim)

    def test_pagamento_de_pedido_que_nao_existe_e_ignorado(self):
        resposta = self._webhook(self._sdk_falso("approved", referencia="999999"))
        self.assertEqual(resposta.status_code, 200)
        self.assertEqual(Pagamento.objects.count(), 0)

    def test_status_pendente_nao_confirma_nem_marca_divergente(self):
        Pagamento.objects.create(pedido=self.pedido, valor=self.pedido.total)
        self._webhook(self._sdk_falso("pending", amount=1.0))  # valor errado mas ainda pendente: só registra
        self.assertEqual(Pagamento.objects.get().status, Pagamento.Status.PENDENTE)
