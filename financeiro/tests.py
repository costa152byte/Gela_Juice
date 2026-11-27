import datetime
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.test import TestCase
from django.urls import reverse

from loja.models import Pedido
from pagamentos.models import Pagamento

from .models import Despesa, FechamentoCaixa, FormaPagamento, Venda
from .services import conferencia_caixa, resumo_periodo

D = Decimal
DIA = datetime.date(2026, 10, 15)


def venda(valor, forma=FormaPagamento.DINHEIRO, data=DIA, **kw):
    return Venda.objects.create(valor=D(valor), forma_pagamento=forma, data=data, **kw)


def gasto(valor, tipo=Despesa.Tipo.COMPRA, pago_com=Despesa.PagoCom.DINHEIRO, data=DIA, **kw):
    if tipo == Despesa.Tipo.PERDA:
        kw.setdefault("motivo", Despesa.Motivo.VENCIDO)
    return Despesa.objects.create(valor=D(valor), tipo=tipo, pago_com=pago_com, data=data,
                                  descricao=kw.pop("descricao", "x"), **kw)


# ============================================================
# Modelos
# ============================================================

class RegrasDosModelosTests(TestCase):
    def test_banco_recusa_valor_zero_ou_negativo(self):
        for valor in ("0", "-5"):
            with self.assertRaises(IntegrityError), transaction.atomic():
                Venda.objects.create(valor=D(valor))
            with self.assertRaises(IntegrityError), transaction.atomic():
                Despesa.objects.create(valor=D(valor), descricao="x")

    def test_perda_exige_motivo(self):
        despesa = Despesa(valor=D("5"), descricao="suco", tipo=Despesa.Tipo.PERDA)
        with self.assertRaises(ValidationError) as ctx:
            despesa.full_clean()
        self.assertIn("motivo", ctx.exception.message_dict)

    def test_motivo_e_apagado_se_nao_for_perda(self):
        despesa = gasto("10", tipo=Despesa.Tipo.COMPRA, motivo=Despesa.Motivo.VENCIDO)
        despesa.refresh_from_db()
        self.assertEqual(despesa.motivo, "")

    def test_so_gasto_em_dinheiro_e_nao_perda_sai_do_caixa(self):
        self.assertTrue(gasto("1").sai_do_caixa)
        self.assertFalse(gasto("1", pago_com=Despesa.PagoCom.PIX).sai_do_caixa)
        self.assertFalse(gasto("1", tipo=Despesa.Tipo.PERDA).sai_do_caixa)  # perda não tira dinheiro

    def test_um_fechamento_por_dia(self):
        FechamentoCaixa.objects.create(data=DIA)
        with self.assertRaises(IntegrityError), transaction.atomic():
            FechamentoCaixa.objects.create(data=DIA)


# ============================================================
# Cálculos
# ============================================================

class ResumoPeriodoTests(TestCase):
    def test_periodo_vazio_zera_tudo(self):
        r = resumo_periodo(DIA, DIA)
        self.assertEqual(r["vendas_total"], D("0.00"))
        self.assertEqual(r["resultado"], D("0.00"))
        self.assertIsNone(r["perdas_percentual"])

    def test_totais_por_forma_e_resultado(self):
        venda("100", FormaPagamento.DINHEIRO)
        venda("50.50", FormaPagamento.PIX)
        venda("30", FormaPagamento.CREDITO)
        gasto("40", Despesa.Tipo.COMPRA)
        gasto("10", Despesa.Tipo.FIXA)
        gasto("5", Despesa.Tipo.OUTRA)
        r = resumo_periodo(DIA, DIA)
        self.assertEqual(r["vendas_total"], D("180.50"))
        self.assertEqual(r["vendas_quantidade"], 3)
        self.assertEqual(r["vendas_por_forma"]["pix"], D("50.50"))
        self.assertEqual(r["gastos_total"], D("55.00"))
        self.assertEqual(r["resultado"], D("125.50"))

    def test_perda_NAO_entra_no_resultado_mas_aparece_como_indicador(self):
        """Regra central: perda é indicador. Se fosse subtraída, o mesmo dinheiro
        seria contado duas vezes (na compra e na perda)."""
        venda("200")
        gasto("100", Despesa.Tipo.COMPRA)
        gasto("8", Despesa.Tipo.PERDA)
        r = resumo_periodo(DIA, DIA)
        self.assertEqual(r["perdas_total"], D("8.00"))
        self.assertEqual(r["gastos_total"], D("100.00"))   # sem a perda
        self.assertEqual(r["resultado"], D("100.00"))      # 200 - 100, não 200 - 108
        self.assertEqual(r["perdas_percentual"], D("8.0"))  # 8 de 100 de compras

    def test_perda_sem_compra_no_periodo_nao_divide_por_zero(self):
        gasto("8", Despesa.Tipo.PERDA)
        self.assertIsNone(resumo_periodo(DIA, DIA)["perdas_percentual"])

    def test_intervalo_e_inclusivo_nas_duas_pontas_e_ignora_fora(self):
        venda("10", data=DIA - datetime.timedelta(days=1))
        venda("20", data=DIA)
        venda("30", data=DIA + datetime.timedelta(days=1))
        venda("40", data=DIA + datetime.timedelta(days=2))
        r = resumo_periodo(DIA - datetime.timedelta(days=1), DIA + datetime.timedelta(days=1))
        self.assertEqual(r["vendas_total"], D("60.00"))

    def test_centavos_somam_exato(self):
        venda("0.10")
        venda("0.20")
        self.assertEqual(resumo_periodo(DIA, DIA)["vendas_total"], D("0.30"))

    def test_a_definir_e_destacado(self):
        venda("25", FormaPagamento.A_DEFINIR)
        self.assertEqual(resumo_periodo(DIA, DIA)["a_definir"], D("25.00"))


class ConferenciaDeCaixaTests(TestCase):
    def test_conta_do_dinheiro_vivo(self):
        FechamentoCaixa.objects.create(data=DIA, troco_inicial=D("50"), dinheiro_contado=D("118"))
        venda("100", FormaPagamento.DINHEIRO)
        venda("999", FormaPagamento.PIX)                      # não é dinheiro
        gasto("30", pago_com=Despesa.PagoCom.DINHEIRO)         # sai da gaveta
        gasto("20", pago_com=Despesa.PagoCom.PIX)              # não sai
        gasto("15", tipo=Despesa.Tipo.PERDA)                   # perda não tira dinheiro
        c = conferencia_caixa(DIA)
        self.assertEqual(c["esperado"], D("120.00"))           # 50 + 100 - 30
        self.assertEqual(c["diferenca"], D("-2.00"))           # contou 118: faltou 2

    def test_sobra_e_diferenca_zero(self):
        FechamentoCaixa.objects.create(data=DIA, troco_inicial=D("0"), dinheiro_contado=D("100"))
        venda("90")
        self.assertEqual(conferencia_caixa(DIA)["diferenca"], D("10.00"))
        Venda.objects.all().delete()
        venda("100")
        self.assertEqual(conferencia_caixa(DIA)["diferenca"], D("0.00"))

    def test_sem_fechamento_calcula_esperado_mas_sem_diferenca(self):
        venda("40")
        c = conferencia_caixa(DIA)
        self.assertEqual(c["esperado"], D("40.00"))
        self.assertIsNone(c["contado"])
        self.assertIsNone(c["diferenca"])

    def test_dias_diferentes_nao_se_misturam(self):
        FechamentoCaixa.objects.create(data=DIA, troco_inicial=D("10"))
        venda("50", data=DIA + datetime.timedelta(days=1))
        self.assertEqual(conferencia_caixa(DIA)["esperado"], D("10.00"))


# ============================================================
# Pedido concluído -> venda
# ============================================================

class VendaAutomaticaDoPedidoTests(TestCase):
    def _pedido(self, total="27.80", status=Pedido.Status.PENDENTE):
        return Pedido.objects.create(nome_cliente="Ana", total=D(total), status=status)

    def test_concluir_gera_uma_venda_do_site_a_definir(self):
        pedido = self._pedido()
        self.assertEqual(Venda.objects.count(), 0)
        pedido.status = Pedido.Status.CONCLUIDO
        pedido.save()
        v = Venda.objects.get()
        self.assertEqual((v.valor, v.origem, v.forma_pagamento, v.pedido), (D("27.80"), "site", "a_definir", pedido))
        self.assertIn(f"#{pedido.pk}", v.observacao)

    def test_pago_online_vira_forma_online(self):
        pedido = self._pedido()
        Pagamento.objects.create(pedido=pedido, valor=pedido.total, status=Pagamento.Status.APROVADO)
        pedido.status = Pedido.Status.CONCLUIDO
        pedido.save()
        self.assertEqual(Venda.objects.get().forma_pagamento, FormaPagamento.ONLINE)

    def test_salvar_de_novo_nao_duplica_nem_sobrescreve_ajustes_do_dono(self):
        pedido = self._pedido(status=Pedido.Status.CONCLUIDO)
        Venda.objects.filter(pedido=pedido).update(forma_pagamento=FormaPagamento.PIX)  # dono acertou
        pedido.save()
        pedido.save(update_fields=["total"])
        self.assertEqual(Venda.objects.count(), 1)
        self.assertEqual(Venda.objects.get().forma_pagamento, FormaPagamento.PIX)

    def test_pedido_zerado_nao_vira_venda(self):
        self._pedido(total="0", status=Pedido.Status.CONCLUIDO)
        self.assertEqual(Venda.objects.count(), 0)

    def test_voltar_de_concluido_remove_a_venda(self):
        pedido = self._pedido(status=Pedido.Status.CONCLUIDO)
        self.assertEqual(Venda.objects.count(), 1)
        pedido.status = Pedido.Status.CANCELADO
        pedido.save()
        self.assertEqual(Venda.objects.count(), 0)

    def test_pedido_pendente_nao_gera_venda(self):
        self._pedido()
        self.assertEqual(Venda.objects.count(), 0)

    def test_fluxo_completo_pelo_painel(self):
        User = get_user_model()
        User.objects.create_user("gela", password="senha-forte-123", is_staff=True)
        self.client.login(username="gela", password="senha-forte-123")
        pedido = self._pedido()
        for rota in ("dashboard_confirmar_pedido", "dashboard_preparar_pedido", "dashboard_concluir_pedido"):
            self.client.post(reverse(rota, args=[pedido.pk]))
        self.assertEqual(Venda.objects.get().valor, D("27.80"))


# ============================================================
# Telas
# ============================================================

import io  # noqa: E402

from django.core.files.uploadedfile import SimpleUploadedFile  # noqa: E402
from django.utils import timezone  # noqa: E402
from PIL import Image  # noqa: E402

from loja.imagens import LADO_MAXIMO  # noqa: E402
from loja.tests import MediaTemporariaMixin  # noqa: E402

HOJE = timezone.localdate
UM_DIA = datetime.timedelta(days=1)


class TelasBase(MediaTemporariaMixin, TestCase):
    @classmethod
    def setUpTestData(cls):
        User = get_user_model()
        cls.staff = User.objects.create_user("gela", password="senha-forte-123", is_staff=True)
        cls.cliente = User.objects.create_user("cliente", password="senha-forte-123")

    def entrar(self):
        self.client.login(username="gela", password="senha-forte-123")

    def post_venda(self, **extra):
        dados = {"data": HOJE().isoformat(), "origem": "balcao", "forma_pagamento": "dinheiro",
                 "valor": "12,50", "observacao": ""}
        dados.update(extra)
        return self.client.post(reverse("fin_venda_nova"), dados)

    def post_gasto(self, **extra):
        dados = {"data": HOJE().isoformat(), "tipo": "compra", "descricao": "Laranjas", "valor": "80,00",
                 "pago_com": "dinheiro", "categoria": "", "fornecedor": "", "motivo": ""}
        dados.update(extra)
        return self.client.post(reverse("fin_despesa_nova"), dados)


class AcessoFinanceiroTests(TelasBase):
    def test_visitante_e_usuario_comum_sao_barrados_em_toda_rota(self):
        pk_venda = venda("5", data=HOJE()).pk
        pk_gasto = gasto("5", data=HOJE()).pk
        rotas = [
            reverse("fin_caixa"), reverse("fin_fechamento"), reverse("fin_venda_nova"), reverse("fin_despesa_nova"),
            reverse("fin_venda_editar", args=[pk_venda]), reverse("fin_venda_excluir", args=[pk_venda]),
            reverse("fin_despesa_editar", args=[pk_gasto]), reverse("fin_despesa_excluir", args=[pk_gasto]),
        ]
        for logado in (False, True):
            if logado:
                self.client.login(username="cliente", password="senha-forte-123")
            for rota in rotas:
                resposta = self.client.get(rota)
                self.assertEqual(resposta.status_code, 302, rota)
                self.assertIn(reverse("dashboard_login"), resposta["Location"], rota)
        self.assertEqual(self.post_venda().status_code, 302)  # nem POST passa
        self.assertEqual(Venda.objects.count(), 1)             # só a criada pelo teste

    def test_staff_ve_todas_as_telas(self):
        self.entrar()
        pk_venda = venda("5", data=HOJE()).pk
        pk_gasto = gasto("5", data=HOJE()).pk
        for rota in [reverse("fin_caixa"), reverse("fin_fechamento"), reverse("fin_venda_nova"),
                     reverse("fin_despesa_nova"), reverse("fin_venda_editar", args=[pk_venda]),
                     reverse("fin_despesa_editar", args=[pk_gasto])]:
            self.assertEqual(self.client.get(rota).status_code, 200, rota)


class CaixaDoDiaTests(TelasBase):
    def setUp(self):
        self.entrar()

    def test_mostra_so_os_lancamentos_do_dia_escolhido(self):
        venda("11", data=HOJE(), observacao="de hoje")
        venda("22", data=HOJE() - UM_DIA, observacao="de ontem")
        resposta = self.client.get(reverse("fin_caixa"))
        self.assertContains(resposta, "de hoje")
        self.assertNotContains(resposta, "de ontem")
        resposta = self.client.get(reverse("fin_caixa"), {"data": (HOJE() - UM_DIA).isoformat()})
        self.assertContains(resposta, "de ontem")
        self.assertNotContains(resposta, "de hoje")

    def test_data_invalida_ou_futura_vira_hoje(self):
        for valor in ("lixo", "2099-01-01", "", "31/12/2020x"):
            resposta = self.client.get(reverse("fin_caixa"), {"data": valor})
            self.assertEqual(resposta.context["dia"], HOJE(), valor)
        self.assertTrue(self.client.get(reverse("fin_caixa")).context["eh_hoje"])
        self.assertIsNone(self.client.get(reverse("fin_caixa")).context["proximo"])  # não existe "amanhã"

    def test_totais_na_tela_batem_com_os_lancamentos(self):
        venda("100", FormaPagamento.DINHEIRO, data=HOJE())
        venda("50.50", FormaPagamento.PIX, data=HOJE())
        gasto("40", data=HOJE())
        gasto("8", Despesa.Tipo.PERDA, data=HOJE())
        resposta = self.client.get(reverse("fin_caixa"))
        resumo = resposta.context["resumo"]
        self.assertEqual((resumo["vendas_total"], resumo["gastos_total"], resumo["resultado"], resumo["perdas_total"]),
                         (D("150.50"), D("40.00"), D("110.50"), D("8.00")))
        self.assertEqual(dict(resposta.context["por_forma"]), {"Dinheiro": D("100.00"), "Pix": D("50.50")})
        self.assertContains(resposta, "150,50")

    def test_alerta_de_venda_a_definir(self):
        self.assertNotContains(self.client.get(reverse("fin_caixa")), "A definir")
        venda("30", FormaPagamento.A_DEFINIR, data=HOJE())
        self.assertContains(self.client.get(reverse("fin_caixa")), "A definir")

    def test_pagina_nao_vaza_sintaxe_de_template(self):
        venda("1", data=HOJE())
        gasto("1", data=HOJE())
        for rota in (reverse("fin_caixa"), reverse("fin_fechamento")):
            html = self.client.get(rota).content.decode()
            for sobra in ("{#", "#}", "{%", "%}", "{{", "}}"):
                self.assertNotIn(sobra, html, f"'{sobra}' em {rota}")

    def test_visao_geral_do_painel_usa_as_vendas_de_todas_as_origens(self):
        venda("100", data=HOJE(), origem=Venda.Origem.BALCAO)
        gasto("30", data=HOJE())
        resposta = self.client.get(reverse("dashboard"))
        self.assertEqual(resposta.context["resumo_hoje"]["vendas_total"], D("100.00"))
        self.assertEqual(resposta.context["resumo_mes"]["resultado"], D("70.00"))
        self.assertContains(resposta, "Vendas hoje")


class LancarVendaTests(TelasBase):
    def setUp(self):
        self.entrar()

    def test_lancar_venda_aceita_virgula_e_volta_para_o_caixa_do_dia(self):
        resposta = self.post_venda(valor="12,50")
        self.assertRedirects(resposta, f"{reverse('fin_caixa')}?data={HOJE().isoformat()}", fetch_redirect_response=False)
        v = Venda.objects.get()
        self.assertEqual((v.valor, v.forma_pagamento, v.origem, v.criado_por), (D("12.50"), "dinheiro", "balcao", self.staff))

    def test_valores_invalidos_nao_salvam_nada(self):
        for valor in ("", "abc", "0", "0,00", "-5", "12,5,5"):
            resposta = self.post_venda(valor=valor)
            self.assertEqual(resposta.status_code, 200, valor)
            self.assertContains(resposta, "Confira os campos")
        self.assertEqual(Venda.objects.count(), 0)

    def test_data_futura_e_recusada(self):
        resposta = self.post_venda(data=(HOJE() + UM_DIA).isoformat())
        self.assertEqual(resposta.status_code, 200)
        self.assertContains(resposta, "no futuro")
        self.assertEqual(Venda.objects.count(), 0)

    def test_forma_de_pagamento_invalida_e_recusada(self):
        self.assertEqual(self.post_venda(forma_pagamento="bitcoin").status_code, 200)
        self.assertEqual(Venda.objects.count(), 0)

    def test_editar_venda_manual_muda_tudo(self):
        v = venda("10", data=HOJE())
        self.client.post(reverse("fin_venda_editar", args=[v.pk]), {
            "data": HOJE().isoformat(), "origem": "whatsapp", "forma_pagamento": "pix", "valor": "15,00", "observacao": "ajustada"})
        v.refresh_from_db()
        self.assertEqual((v.valor, v.forma_pagamento, v.origem), (D("15.00"), "pix", "whatsapp"))

    def test_venda_do_pedido_so_deixa_ajustar_a_forma_de_pagamento(self):
        pedido = Pedido.objects.create(nome_cliente="Ana", total=D("27.80"), status=Pedido.Status.CONCLUIDO)
        v = Venda.objects.get(pedido=pedido)
        self.client.post(reverse("fin_venda_editar", args=[v.pk]), {
            "data": (HOJE() - UM_DIA).isoformat(), "origem": "balcao", "forma_pagamento": "pix",
            "valor": "1,00", "observacao": "dinheiro entrou na conta"})
        v.refresh_from_db()
        self.assertEqual(v.forma_pagamento, "pix")            # isto pôde mudar
        self.assertEqual(v.valor, D("27.80"))                 # isto NÃO
        self.assertEqual(v.origem, "site")
        self.assertEqual(v.data, HOJE())

    def test_excluir_venda_manual_pede_confirmacao(self):
        v = venda("10", data=HOJE())
        url = reverse("fin_venda_excluir", args=[v.pk])
        self.assertContains(self.client.get(url), "Excluir")
        self.assertTrue(Venda.objects.filter(pk=v.pk).exists())   # GET não apaga
        self.client.post(url)
        self.assertFalse(Venda.objects.filter(pk=v.pk).exists())

    def test_venda_de_pedido_nao_pode_ser_excluida_aqui(self):
        pedido = Pedido.objects.create(nome_cliente="Ana", total=D("9"), status=Pedido.Status.CONCLUIDO)
        v = Venda.objects.get(pedido=pedido)
        resposta = self.client.post(reverse("fin_venda_excluir", args=[v.pk]), follow=True)
        self.assertTrue(Venda.objects.filter(pk=v.pk).exists())
        self.assertContains(resposta, f"pedido #{pedido.pk}")


class LancarGastoTests(TelasBase):
    def setUp(self):
        self.entrar()

    def test_lancar_compra(self):
        self.post_gasto(descricao="20kg de laranja", valor="80,00", categoria="Frutas", fornecedor="Seu Zé")
        d = Despesa.objects.get()
        self.assertEqual((d.tipo, d.valor, d.categoria, d.fornecedor, d.criado_por), ("compra", D("80.00"), "Frutas", "Seu Zé", self.staff))

    def test_perda_exige_motivo_e_aceita_com_motivo(self):
        resposta = self.post_gasto(tipo="perda", motivo="")
        self.assertEqual(resposta.status_code, 200)
        self.assertContains(resposta, "motivo da perda")
        self.assertEqual(Despesa.objects.count(), 0)
        self.post_gasto(tipo="perda", motivo="vencido", valor="8,00")
        self.assertEqual(Despesa.objects.get().motivo, "vencido")

    def test_motivo_enviado_em_compra_e_descartado(self):
        self.post_gasto(tipo="compra", motivo="vencido")
        self.assertEqual(Despesa.objects.get().motivo, "")

    def test_valores_e_data_invalidos(self):
        for extra in ({"valor": "0"}, {"valor": "-1"}, {"valor": "abc"}, {"descricao": ""},
                      {"data": (HOJE() + UM_DIA).isoformat()}, {"tipo": "roubo"}):
            self.assertEqual(self.post_gasto(**extra).status_code, 200, extra)
        self.assertEqual(Despesa.objects.count(), 0)

    def test_foto_da_nota_e_otimizada(self):
        grande = Image.new("RGB", (4000, 3000), (10, 200, 90))
        buffer = io.BytesIO()
        grande.save(buffer, "JPEG")
        arquivo = SimpleUploadedFile("nota.jpg", buffer.getvalue(), content_type="image/jpeg")
        self.post_gasto(comprovante=arquivo)
        d = Despesa.objects.get()
        self.assertLessEqual(max(Image.open(d.comprovante.path).size), LADO_MAXIMO)

    def test_arquivo_falso_como_nota_e_recusado(self):
        falso = SimpleUploadedFile("nota.jpg", b"nao sou imagem", content_type="image/jpeg")
        self.assertEqual(self.post_gasto(comprovante=falso).status_code, 200)
        self.assertEqual(Despesa.objects.count(), 0)

    def test_editar_e_excluir_gasto(self):
        d = gasto("10", data=HOJE())
        self.client.post(reverse("fin_despesa_editar", args=[d.pk]), {
            "data": HOJE().isoformat(), "tipo": "fixa", "descricao": "Aluguel", "valor": "1.200,00",
            "pago_com": "pix", "categoria": "", "fornecedor": "", "motivo": ""})
        d.refresh_from_db()
        self.assertEqual((d.tipo, d.valor), ("fixa", D("1200.00")))
        self.client.post(reverse("fin_despesa_excluir", args=[d.pk]))
        self.assertEqual(Despesa.objects.count(), 0)

    def test_categorias_sugeridas_incluem_as_ja_usadas(self):
        gasto("5", data=HOJE(), categoria="Cobertura de chocolate")
        self.assertIn("Cobertura de chocolate", self.client.get(reverse("fin_despesa_nova")).context["categorias"])


class FechamentoTelaTests(TelasBase):
    def setUp(self):
        self.entrar()

    def test_fechar_o_caixa_e_ver_se_sobrou_ou_faltou(self):
        venda("100", FormaPagamento.DINHEIRO, data=HOJE())
        gasto("30", data=HOJE())
        resposta = self.client.post(reverse("fin_fechamento"), {"troco_inicial": "50,00", "dinheiro_contado": "118,00", "observacao": ""}, follow=True)
        f = FechamentoCaixa.objects.get()
        self.assertEqual((f.data, f.troco_inicial, f.dinheiro_contado, f.fechado_por), (HOJE(), D("50.00"), D("118.00"), self.staff))
        self.assertContains(resposta, "Faltou R$ 2,00")  # esperado 120, contou 118

    def test_salvar_de_novo_atualiza_o_mesmo_fechamento(self):
        self.client.post(reverse("fin_fechamento"), {"troco_inicial": "0", "dinheiro_contado": "10,00", "observacao": ""})
        self.client.post(reverse("fin_fechamento"), {"troco_inicial": "0", "dinheiro_contado": "20,00", "observacao": "corrigi"})
        self.assertEqual(FechamentoCaixa.objects.count(), 1)
        self.assertEqual(FechamentoCaixa.objects.get().dinheiro_contado, D("20.00"))

    def test_fechar_um_dia_passado(self):
        ontem = HOJE() - UM_DIA
        venda("40", data=ontem)
        self.client.post(f"{reverse('fin_fechamento')}?data={ontem.isoformat()}", {"troco_inicial": "10,00", "dinheiro_contado": "50,00", "observacao": ""})
        self.assertEqual(FechamentoCaixa.objects.get().data, ontem)
        self.assertContains(self.client.get(reverse("fin_fechamento"), {"data": ontem.isoformat()}), "Bate certinho")

    def test_valores_negativos_ou_invalidos_sao_recusados(self):
        for troco, contado in (("-1", "10"), ("abc", "10"), ("0", "-5")):
            resposta = self.client.post(reverse("fin_fechamento"), {"troco_inicial": troco, "dinheiro_contado": contado, "observacao": ""})
            self.assertEqual(resposta.status_code, 200, (troco, contado))
        self.assertEqual(FechamentoCaixa.objects.count(), 0)

    def test_contado_pode_ficar_vazio_por_enquanto(self):
        self.client.post(reverse("fin_fechamento"), {"troco_inicial": "20,00", "dinheiro_contado": "", "observacao": ""})
        self.assertIsNone(FechamentoCaixa.objects.get().dinheiro_contado)

    def test_tela_leva_os_numeros_para_a_conta_ao_vivo(self):
        venda("100", FormaPagamento.DINHEIRO, data=HOJE())
        gasto("30", data=HOJE())
        html = self.client.get(reverse("fin_fechamento")).content.decode()
        self.assertIn('data-vendas-dinheiro="100.00"', html)
        self.assertIn('data-gastos-dinheiro="30.00"', html)


class LeituraDeValoresTests(TestCase):
    def test_formatos_aceitos(self):
        from loja.valores import parse_valor_brl

        for texto, esperado in [("12,50", "12.50"), ("12.5", "12.50"), ("12,5", "12.50"), ("1.200,00", "1200.00"),
                                ("1.234.567,89", "1234567.89"), ("1200", "1200.00"), ("R$ 8", "8.00"), (" 0,10 ", "0.10")]:
            self.assertEqual(parse_valor_brl(texto), D(esperado), texto)

    def test_o_ambiguo_e_recusado_em_vez_de_adivinhado(self):
        from loja.valores import parse_valor_brl

        for texto in ("1.200", "12.500", "1.234.567"):
            with self.assertRaises(ValueError, msg=texto):
                parse_valor_brl(texto)

    def test_lixo_e_recusado(self):
        from loja.valores import parse_valor_brl

        for texto in ("", "abc", "-1", "1e3", "NaN", "Infinity", "1,2,3", "12,5,5", "10000000"):
            with self.assertRaises(ValueError, msg=texto):
                parse_valor_brl(texto)

    def test_formulario_aceita_milhar_do_jeito_brasileiro(self):
        from .forms import VendaForm

        form = VendaForm({"data": HOJE().isoformat(), "origem": "balcao", "forma_pagamento": "dinheiro", "valor": "1.200,00"})
        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.cleaned_data["valor"], D("1200.00"))

    def test_formulario_recusa_o_ambiguo_com_mensagem_clara(self):
        from .forms import VendaForm

        form = VendaForm({"data": HOJE().isoformat(), "origem": "balcao", "forma_pagamento": "dinheiro", "valor": "1.200"})
        self.assertFalse(form.is_valid())
        self.assertIn("vírgula", form.errors["valor"][0])

    def test_edicao_mostra_o_valor_com_virgula(self):
        from .forms import VendaForm

        form = VendaForm(instance=Venda(valor=D("12.50"), data=HOJE()))
        self.assertIn('value="12,50"', str(form["valor"]))

    def test_totais_sao_sempre_em_centavos_exatos(self):
        venda("0.10")
        venda("0.20")
        venda("0.30")
        total = resumo_periodo(DIA, DIA)["vendas_total"]
        self.assertEqual(str(total), "0.60")  # nunca 0.6000000000000001 nem "0.6"


# ============================================================
# Relatório mensal (cálculos)
# ============================================================

from .services import (  # noqa: E402
    limites_do_mes, mes_anterior, mes_seguinte, relatorio_do_mes, serie_diaria, variacao_percentual,
)


def d(ano, mes, dia):
    return datetime.date(ano, mes, dia)


class CalendarioTests(TestCase):
    def test_limites_do_mes_incluindo_bissexto(self):
        self.assertEqual(limites_do_mes(2028, 2), (d(2028, 2, 1), d(2028, 2, 29)))
        self.assertEqual(limites_do_mes(2027, 2), (d(2027, 2, 1), d(2027, 2, 28)))
        self.assertEqual(limites_do_mes(2026, 12), (d(2026, 12, 1), d(2026, 12, 31)))

    def test_virada_de_ano(self):
        self.assertEqual(mes_anterior(2027, 1), (2026, 12))
        self.assertEqual(mes_seguinte(2026, 12), (2027, 1))
        self.assertEqual(mes_anterior(2026, 5), (2026, 4))
        self.assertEqual(mes_seguinte(2026, 5), (2026, 6))


class VariacaoTests(TestCase):
    def test_variacao(self):
        self.assertEqual(variacao_percentual(D("150"), D("100")), D("50.0"))
        self.assertEqual(variacao_percentual(D("75"), D("100")), D("-25.0"))
        self.assertEqual(variacao_percentual(D("100"), D("100")), D("0.0"))

    def test_sem_base_de_comparacao(self):
        self.assertIsNone(variacao_percentual(D("100"), D("0")))
        self.assertIsNone(variacao_percentual(D("100"), None))

    def test_base_negativa_usa_valor_absoluto(self):
        # resultado foi -100 no mês passado e agora é +50: melhorou 150%
        self.assertEqual(variacao_percentual(D("50"), D("-100")), D("150.0"))


class SerieDiariaTests(TestCase):
    def test_um_item_por_dia_com_zeros_nos_dias_sem_movimento(self):
        venda("100", data=d(2026, 10, 2))
        gasto("30", data=d(2026, 10, 4))
        serie = serie_diaria(d(2026, 10, 1), d(2026, 10, 5))
        self.assertEqual([x["data"].day for x in serie], [1, 2, 3, 4, 5])
        self.assertEqual([x["vendas"] for x in serie], [D("0"), D("100"), D("0"), D("0"), D("0")])
        self.assertEqual([x["gastos"] for x in serie], [D("0"), D("0"), D("0"), D("30"), D("0")])

    def test_gasto_do_grafico_nao_inclui_perda(self):
        gasto("30", data=d(2026, 10, 2))
        gasto("9", Despesa.Tipo.PERDA, data=d(2026, 10, 2))
        self.assertEqual(serie_diaria(d(2026, 10, 2), d(2026, 10, 2))[0]["gastos"], D("30"))

    def test_periodo_de_um_dia(self):
        self.assertEqual(len(serie_diaria(DIA, DIA)), 1)


class RelatorioDoMesTests(TestCase):
    def test_mes_fechado_soma_so_aquele_mes(self):
        venda("100", data=d(2026, 9, 30))   # fora
        venda("200", data=d(2026, 10, 1))   # dentro (1º dia)
        venda("300", data=d(2026, 10, 31))  # dentro (último dia)
        venda("400", data=d(2026, 11, 1))   # fora
        r = relatorio_do_mes(2026, 10, hoje=d(2026, 12, 20))
        self.assertEqual(r["resumo"]["vendas_total"], D("500.00"))
        self.assertTrue(r["mes_completo"])
        self.assertEqual(len(r["serie"]), 31)

    def test_mes_corrente_vai_ate_hoje_e_compara_com_o_mesmo_trecho_do_mes_passado(self):
        # hoje = dia 12 de outubro -> compara 1..12/out com 1..12/set
        venda("100", data=d(2026, 10, 5))
        venda("60", data=d(2026, 9, 5))    # dentro do trecho comparável
        venda("1000", data=d(2026, 9, 25))  # setembro, MAS depois do dia 12: não entra na comparação
        r = relatorio_do_mes(2026, 10, hoje=d(2026, 10, 12))
        self.assertFalse(r["mes_completo"])
        self.assertEqual(r["fim"], d(2026, 10, 12))
        self.assertEqual(r["comparacao"]["fim"], d(2026, 9, 12))
        self.assertEqual(r["comparacao"]["resumo"]["vendas_total"], D("60.00"))
        self.assertEqual(r["comparacao"]["vendas_pct"], D("66.7"))
        self.assertEqual(len(r["serie"]), 12)

    def test_comparacao_nao_passa_do_fim_do_mes_anterior(self):
        # março tem 31 dias, fevereiro 28: comparar dia 31/mar com 28/fev (o máximo que existe)
        r = relatorio_do_mes(2027, 3, hoje=d(2027, 4, 10))
        self.assertEqual(r["comparacao"]["fim"], d(2027, 2, 28))

    def test_janeiro_compara_com_dezembro_do_ano_anterior(self):
        venda("50", data=d(2026, 12, 3))
        r = relatorio_do_mes(2027, 1, hoje=d(2027, 1, 20))
        self.assertEqual(r["comparacao"]["inicio"], d(2026, 12, 1))
        self.assertEqual(r["comparacao"]["resumo"]["vendas_total"], D("50.00"))

    def test_mes_sem_movimento_nao_quebra(self):
        r = relatorio_do_mes(2026, 10, hoje=d(2026, 10, 12))
        self.assertEqual(r["resumo"]["vendas_total"], D("0.00"))
        self.assertIsNone(r["ticket_medio"])
        self.assertIsNone(r["melhor_dia"])
        self.assertIsNone(r["media_por_dia_com_venda"])
        self.assertIsNone(r["comparacao"]["vendas_pct"])
        self.assertEqual(r["gastos_por_categoria"], [])

    def test_ticket_medio_melhor_dia_e_media(self):
        venda("100", data=d(2026, 10, 2))
        venda("50", data=d(2026, 10, 2))
        venda("30", data=d(2026, 10, 9))
        r = relatorio_do_mes(2026, 10, hoje=d(2026, 10, 12))
        self.assertEqual(r["ticket_medio"], D("60.00"))            # 180 / 3 vendas
        self.assertEqual(r["melhor_dia"]["data"], d(2026, 10, 2))   # 150 no dia 2
        self.assertEqual(r["dias_com_venda"], 2)
        self.assertEqual(r["media_por_dia_com_venda"], D("90.00"))  # 180 / 2 dias

    def test_gastos_por_categoria_ordenados_sem_perdas_e_com_sem_categoria(self):
        gasto("100", data=d(2026, 10, 2), categoria="Frutas")
        gasto("40", data=d(2026, 10, 3), categoria="Frutas")
        gasto("60", data=d(2026, 10, 4), categoria="Gás")
        gasto("25", data=d(2026, 10, 5), categoria="")
        gasto("999", Despesa.Tipo.PERDA, data=d(2026, 10, 6), categoria="Frutas")  # perda não entra aqui
        r = relatorio_do_mes(2026, 10, hoje=d(2026, 10, 12))
        self.assertEqual([(c["categoria"], c["total"]) for c in r["gastos_por_categoria"]],
                         [("Frutas", D("140.00")), ("Gás", D("60.00")), ("Sem categoria", D("25.00"))])

    def test_perdas_por_motivo_com_nome_em_portugues(self):
        gasto("10", Despesa.Tipo.PERDA, data=d(2026, 10, 2), motivo=Despesa.Motivo.VENCIDO)
        gasto("5", Despesa.Tipo.PERDA, data=d(2026, 10, 3), motivo=Despesa.Motivo.VENCIDO)
        gasto("7", Despesa.Tipo.PERDA, data=d(2026, 10, 4), motivo=Despesa.Motivo.QUEBROU)
        r = relatorio_do_mes(2026, 10, hoje=d(2026, 10, 12))
        self.assertEqual([(m["motivo"], m["total"]) for m in r["perdas_por_motivo"]],
                         [("Venceu / estragou", D("15.00")), ("Quebrou / derramou", D("7.00"))])

    def test_vendas_por_origem(self):
        venda("100", data=d(2026, 10, 2), origem=Venda.Origem.BALCAO)
        venda("40", data=d(2026, 10, 3), origem=Venda.Origem.SITE)
        r = relatorio_do_mes(2026, 10, hoje=d(2026, 10, 12))
        self.assertEqual([(o["origem"], o["total"]) for o in r["vendas_por_origem"]],
                         [("Balcão", D("100.00")), ("Site", D("40.00"))])

    def test_resultado_do_mes_bate_com_soma_da_serie_diaria(self):
        """Duas contas independentes (agregação do banco x soma dia a dia) têm que concordar."""
        for dia, v, g in [(2, "120.30", "40.10"), (3, "0.70", "0"), (9, "88.88", "12.34")]:
            venda(v, data=d(2026, 10, dia))
            if D(g):
                gasto(g, data=d(2026, 10, dia))
        r = relatorio_do_mes(2026, 10, hoje=d(2026, 10, 20))
        self.assertEqual(sum(x["vendas"] for x in r["serie"]), r["resumo"]["vendas_total"])
        self.assertEqual(sum(x["gastos"] for x in r["serie"]), r["resumo"]["gastos_total"])
        self.assertEqual(r["resumo"]["resultado"], r["resumo"]["vendas_total"] - r["resumo"]["gastos_total"])


# ============================================================
# Relatório, listas e exportação (telas)
# ============================================================

from openpyxl import load_workbook  # noqa: E402


def mes_atual_str():
    h = HOJE()
    return f"{h.year}-{h.month:02d}"


class AcessoRelatorioTests(TelasBase):
    ROTAS = ["fin_relatorio", "fin_vendas", "fin_gastos", "fin_exportar"]

    def test_so_administrador_ve_relatorio_listas_e_exportacao(self):
        for logado in (False, True):
            if logado:
                self.client.login(username="cliente", password="senha-forte-123")
            for nome in self.ROTAS:
                resposta = self.client.get(reverse(nome))
                self.assertEqual(resposta.status_code, 302, nome)
                self.assertIn(reverse("dashboard_login"), resposta["Location"], nome)

    def test_staff_ve_tudo(self):
        self.entrar()
        for nome in self.ROTAS:
            self.assertEqual(self.client.get(reverse(nome)).status_code, 200, nome)


class RelatorioTelaTests(TelasBase):
    def setUp(self):
        self.entrar()

    def test_mes_atual_mostra_os_numeros(self):
        venda("100", data=HOJE())
        gasto("40", data=HOJE(), categoria="Frutas")
        gasto("8", Despesa.Tipo.PERDA, data=HOJE())
        resposta = self.client.get(reverse("fin_relatorio"))
        self.assertEqual(resposta.context["resumo"]["resultado"], D("60.00"))
        self.assertContains(resposta, "Frutas")
        self.assertContains(resposta, 'id="grafico-mes"')
        self.assertEqual(len(resposta.context["serie_json"]), HOJE().day)  # mês em andamento: até hoje

    def test_mes_passado_por_parametro(self):
        h = HOJE()
        mes_passado = h.replace(day=1) - UM_DIA
        venda("500", data=mes_passado.replace(day=10))
        resposta = self.client.get(reverse("fin_relatorio"), {"mes": f"{mes_passado.year}-{mes_passado.month:02d}"})
        self.assertEqual(resposta.context["resumo"]["vendas_total"], D("500.00"))
        self.assertTrue(resposta.context["r"]["mes_completo"])
        self.assertEqual(resposta.context["mes_proximo_valor"], mes_atual_str())  # dá para avançar

    def test_mes_invalido_antigo_ou_futuro_vira_o_mes_atual(self):
        for valor in ("lixo", "2026-13", "2026-00", "1999-05", "2099-01", "2026-1", "", "2026-10-01"):
            resposta = self.client.get(reverse("fin_relatorio"), {"mes": valor})
            self.assertEqual(resposta.context["mes_valor"], mes_atual_str(), valor)
        self.assertIsNone(self.client.get(reverse("fin_relatorio")).context["mes_proximo_valor"])  # não existe mês que vem

    def test_mes_sem_movimento_nao_quebra_e_nao_desenha_grafico(self):
        resposta = self.client.get(reverse("fin_relatorio"))
        self.assertEqual(resposta.status_code, 200)
        self.assertContains(resposta, "Nenhum lançamento")
        self.assertNotContains(resposta, 'id="grafico-mes"')

    def test_alerta_de_venda_a_definir_leva_para_a_lista_filtrada(self):
        venda("30", FormaPagamento.A_DEFINIR, data=HOJE())
        self.assertContains(self.client.get(reverse("fin_relatorio")), "forma_pagamento=a_definir")

    def test_botao_de_exportar_leva_o_mes_escolhido(self):
        resposta = self.client.get(reverse("fin_relatorio"), {"mes": mes_atual_str()})
        self.assertContains(resposta, f"{reverse('fin_exportar')}?mes={mes_atual_str()}")

    def test_pagina_nao_vaza_sintaxe_de_template(self):
        venda("1", data=HOJE())
        html = self.client.get(reverse("fin_relatorio")).content.decode()
        for sobra in ("{#", "#}", "{%", "%}", "{{", "}}"):
            self.assertNotIn(sobra, html, sobra)

    def test_barras_de_percentual_somam_100(self):
        venda("75", FormaPagamento.DINHEIRO, data=HOJE())
        venda("25", FormaPagamento.PIX, data=HOJE())
        por_forma = self.client.get(reverse("fin_relatorio")).context["por_forma"]
        self.assertEqual(sum(i["pct"] for i in por_forma), D("100.0"))
        self.assertEqual({i["rotulo"]: i["pct"] for i in por_forma}, {"Dinheiro": D("75.0"), "Pix": D("25.0")})

    def test_html_digitado_e_escapado_nas_listas(self):
        venda("10", data=HOJE(), observacao="<script>alert(1)</script>")
        self.assertNotContains(self.client.get(reverse("fin_vendas")), "<script>alert(1)</script>")


class ListasPorMesTests(TelasBase):
    def setUp(self):
        self.entrar()

    def test_vendas_so_do_mes_e_total_do_mes(self):
        h = HOJE()
        venda("11", data=h.replace(day=1), observacao="primeira")
        venda("22", data=h, observacao="ultima")
        venda("33", data=h.replace(day=1) - UM_DIA, observacao="do mes passado")
        resposta = self.client.get(reverse("fin_vendas"))
        obs = [v.observacao for v in resposta.context["registros"]]
        self.assertNotIn("do mes passado", obs)
        self.assertEqual(resposta.context["total"], D("33.00"))

    def test_filtros_de_vendas(self):
        venda("10", FormaPagamento.PIX, data=HOJE(), origem=Venda.Origem.BALCAO, observacao="pix balcao")
        venda("20", FormaPagamento.DINHEIRO, data=HOJE(), origem=Venda.Origem.SITE, observacao="dinheiro site")
        self.assertEqual(self.client.get(reverse("fin_vendas"), {"forma_pagamento": "pix"}).context["quantidade"], 1)
        self.assertEqual(self.client.get(reverse("fin_vendas"), {"origem": "site"}).context["total"], D("20.00"))
        self.assertEqual(self.client.get(reverse("fin_vendas"), {"q": "balcao"}).context["quantidade"], 1)
        # filtro com valor inexistente é ignorado (não dá erro nem esvazia a lista)
        self.assertEqual(self.client.get(reverse("fin_vendas"), {"forma_pagamento": "bitcoin"}).context["quantidade"], 2)

    def test_filtros_de_gastos(self):
        gasto("10", data=HOJE(), categoria="Frutas", fornecedor="Seu Zé", descricao="laranja")
        gasto("30", Despesa.Tipo.FIXA, data=HOJE(), categoria="Aluguel", descricao="aluguel")
        self.assertEqual(self.client.get(reverse("fin_gastos"), {"tipo": "fixa"}).context["total"], D("30.00"))
        self.assertEqual(self.client.get(reverse("fin_gastos"), {"q": "zé"}).context["quantidade"], 1)
        self.assertEqual(self.client.get(reverse("fin_gastos"), {"q": "ALUGUEL"}).context["quantidade"], 1)  # sem diferenciar maiúscula

    def test_paginacao_de_50_em_50_e_pagina_invalida(self):
        for i in range(120):
            venda("1", data=HOJE(), observacao=f"v{i}")
        resposta = self.client.get(reverse("fin_vendas"))
        self.assertEqual((len(resposta.context["registros"]), resposta.context["registros"].paginator.num_pages), (50, 3))
        self.assertEqual(len(self.client.get(reverse("fin_vendas"), {"pagina": 3}).context["registros"]), 20)
        for invalida in ("abc", "0", "-1", "999"):
            self.assertEqual(self.client.get(reverse("fin_vendas"), {"pagina": invalida}).status_code, 200, invalida)
        self.assertEqual(resposta.context["total"], D("120.00"))  # total é do mês todo, não da página

    def test_links_de_pagina_mantem_os_filtros(self):
        for i in range(60):
            venda("1", FormaPagamento.PIX, data=HOJE())
        resposta = self.client.get(reverse("fin_vendas"), {"forma_pagamento": "pix"})
        self.assertContains(resposta, "forma_pagamento=pix&amp;mes=")
        self.assertContains(resposta, "pagina=2")

    def test_listas_nao_vazam_sintaxe_de_template(self):
        venda("1", data=HOJE())
        gasto("1", data=HOJE())
        for nome in ("fin_vendas", "fin_gastos"):
            html = self.client.get(reverse(nome)).content.decode()
            for sobra in ("{#", "#}", "{%", "%}", "{{", "}}"):
                self.assertNotIn(sobra, html, f"{sobra} em {nome}")

    def test_lista_vazia(self):
        self.assertContains(self.client.get(reverse("fin_vendas")), "Nenhuma venda encontrada")
        self.assertContains(self.client.get(reverse("fin_gastos")), "Nenhum gasto encontrado")


class ExportacaoExcelTests(TelasBase):
    def setUp(self):
        self.entrar()

    def _planilha(self, **params):
        resposta = self.client.get(reverse("fin_exportar"), params)
        self.assertEqual(resposta.status_code, 200)
        return resposta, load_workbook(io.BytesIO(resposta.content))

    def test_entrega_um_xlsx_com_nome_do_mes(self):
        resposta, wb = self._planilha(mes=mes_atual_str())
        self.assertEqual(resposta["Content-Type"], "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
        self.assertEqual(resposta["Content-Disposition"], f'attachment; filename="gela-juice-{mes_atual_str()}.xlsx"')
        self.assertEqual(wb.sheetnames, ["Resumo", "Vendas", "Gastos"])

    def test_numeros_da_planilha_batem_com_o_relatorio(self):
        venda("100.50", FormaPagamento.DINHEIRO, data=HOJE(), observacao="v1")
        venda("49.50", FormaPagamento.PIX, data=HOJE(), observacao="v2")
        gasto("40", data=HOJE(), categoria="Frutas", descricao="laranja", fornecedor="Seu Zé")
        gasto("8", Despesa.Tipo.PERDA, data=HOJE(), motivo=Despesa.Motivo.VENCIDO, descricao="suco")
        _, wb = self._planilha()

        resumo = {l[0].value: l[1].value for l in wb["Resumo"].iter_rows(min_row=1) if l[0].value and l[1].value is not None}
        self.assertEqual(resumo["Vendas"], 150.0)
        self.assertEqual(resumo["Gastos (compras, fixas e outras)"], 40.0)
        self.assertEqual(resumo["Resultado (vendas − gastos)"], 110.0)
        self.assertEqual(resumo["Perdas (indicador — não entra no resultado)"], 8.0)
        self.assertEqual(resumo["Frutas"], 40.0)

        vendas = [[c.value for c in l] for l in wb["Vendas"].iter_rows(min_row=2) if l[0].value and l[0].value != "Total"]
        self.assertEqual(len(vendas), 2)
        self.assertEqual(sum(v[2] for v in vendas), 150.0)
        self.assertEqual({v[5] for v in vendas}, {"v1", "v2"})
        self.assertEqual(wb["Vendas"]["C2"].number_format, '"R$" #,##0.00')
        total_vendas = [l for l in wb["Vendas"].iter_rows(min_row=2) if l[0].value == "Total"][0]
        self.assertEqual(total_vendas[2].value, 150.0)

        gastos = [[c.value for c in l] for l in wb["Gastos"].iter_rows(min_row=2) if l[0].value and l[0].value != "Total (inclui perdas)"]
        perda = [g for g in gastos if g[1] == "Perda"][0]
        self.assertEqual((perda[5], perda[7]), (None, "Venceu / estragou"))  # perda: sem "pago com", com motivo

    def test_datas_sao_datas_de_verdade_para_o_excel_ordenar_e_filtrar(self):
        venda("10", data=HOJE())
        _, wb = self._planilha()
        celula = wb["Vendas"]["A2"]
        self.assertIsInstance(celula.value, datetime.datetime)
        self.assertEqual(celula.number_format, "dd/mm/yyyy")

    def test_texto_que_comeca_com_igual_nao_vira_formula(self):
        """Segurança: nome de cliente/descrição '=...' não pode ser executado como fórmula no Excel."""
        gasto("5", data=HOJE(), descricao='=HYPERLINK("http://mal.example","clique")')
        venda("5", data=HOJE(), observacao="=1+1")
        _, wb = self._planilha()
        for celula, texto in ((wb["Gastos"]["D2"], '=HYPERLINK("http://mal.example","clique")'), (wb["Vendas"]["F2"], "=1+1")):
            self.assertEqual(celula.data_type, "s", texto)
            self.assertEqual(celula.value, texto)

    def test_categoria_com_igual_no_resumo_tambem_nao_vira_formula(self):
        gasto("5", data=HOJE(), categoria="=2+2")
        _, wb = self._planilha()
        celulas = [l[0] for l in wb["Resumo"].iter_rows() if l[0].value == "=2+2"]
        self.assertEqual(len(celulas), 1)
        self.assertEqual(celulas[0].data_type, "s")

    def test_mes_vazio_exporta_sem_quebrar(self):
        _, wb = self._planilha()
        self.assertGreaterEqual(wb["Vendas"].max_row, 1)

    def test_mes_invalido_vira_o_mes_atual(self):
        resposta, _ = self._planilha(mes="lixo")
        self.assertIn(mes_atual_str(), resposta["Content-Disposition"])

    def test_mes_passado_filtra_o_periodo(self):
        h = HOJE()
        passado = h.replace(day=1) - UM_DIA
        venda("77", data=passado.replace(day=5), observacao="de la")
        venda("11", data=h, observacao="daqui")
        _, wb = self._planilha(mes=f"{passado.year}-{passado.month:02d}")
        observacoes = [l[5].value for l in wb["Vendas"].iter_rows(min_row=2) if l[0].value and l[0].value != "Total"]
        self.assertEqual(observacoes, ["de la"])
