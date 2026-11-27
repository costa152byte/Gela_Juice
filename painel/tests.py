import json
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from loja.models import Combo, ImagemProduto, Pedido, Produto
from loja.tests import MediaTemporariaMixin, foto

from .views import _parse_preco

HTMX = {"HTTP_HX_REQUEST": "true"}


class PainelBase(MediaTemporariaMixin, TestCase):
    @classmethod
    def setUpTestData(cls):
        User = get_user_model()
        cls.staff = User.objects.create_user("gela", password="senha-forte-123", is_staff=True)
        cls.cliente = User.objects.create_user("cliente", password="senha-forte-123")

        # 3 sucos com a MESMA ordem (0): é o caso real do admin e pede normalização
        cls.laranja = Produto.objects.create(nome="Laranja", categoria="sucos", descricao="a", preco=Decimal("8.00"))
        cls.manga = Produto.objects.create(nome="Manga", categoria="sucos", descricao="b", preco=Decimal("9.00"))
        cls.maracuja = Produto.objects.create(nome="Maracujá", categoria="sucos", descricao="c", preco=Decimal("10.00"))
        cls.garrafa = Produto.objects.create(nome="Garrafa", categoria="acai", descricao="d", preco=Decimal("13.90"))
        cls.combo1 = Combo.objects.create(nome="Combo 1", composicao="x", preco=Decimal("10.00"), ordem=0)
        cls.combo2 = Combo.objects.create(nome="Combo 2", composicao="y", preco=Decimal("12.00"), ordem=1)

    def entrar(self):
        self.client.login(username="gela", password="senha-forte-123")

    def ordem_sucos(self):
        return list(Produto.objects.filter(categoria="sucos").values_list("nome", flat=True))


class AcessoTests(PainelBase):
    ROTAS_GET = [
        "dashboard", "painel_cardapio", "painel_produto_novo", "painel_combos", "painel_combo_novo",
    ]

    def test_visitante_vai_para_o_login_em_toda_rota_do_painel(self):
        rotas = [reverse(r) for r in self.ROTAS_GET] + [
            reverse("painel_produto_editar", args=[self.laranja.pk]),
            reverse("painel_produto_excluir", args=[self.laranja.pk]),
            reverse("painel_combo_editar", args=[self.combo1.pk]),
        ]
        for rota in rotas:
            resposta = self.client.get(rota)
            self.assertEqual(resposta.status_code, 302, rota)
            self.assertIn(reverse("dashboard_login"), resposta["Location"], rota)

    def test_acoes_de_escrita_tambem_exigem_login(self):
        resposta = self.client.post(reverse("painel_produto_alternar", args=[self.laranja.pk, "disponivel"]))
        self.assertEqual(resposta.status_code, 302)
        self.laranja.refresh_from_db()
        self.assertTrue(self.laranja.disponivel)  # nada mudou

    def test_usuario_comum_nao_entra(self):
        self.client.login(username="cliente", password="senha-forte-123")
        for rota in self.ROTAS_GET:
            self.assertEqual(self.client.get(reverse(rota)).status_code, 302, rota)

    def test_staff_entra_em_todas_as_telas(self):
        self.entrar()
        for rota in self.ROTAS_GET:
            self.assertEqual(self.client.get(reverse(rota)).status_code, 200, rota)
        self.assertEqual(self.client.get(reverse("painel_produto_editar", args=[self.laranja.pk])).status_code, 200)
        self.assertEqual(self.client.get(reverse("painel_combo_editar", args=[self.combo1.pk])).status_code, 200)

    def test_acoes_so_aceitam_post(self):
        self.entrar()
        for rota in (
            reverse("painel_produto_alternar", args=[self.laranja.pk, "ativo"]),
            reverse("painel_produto_preco", args=[self.laranja.pk]),
            reverse("painel_produto_mover", args=[self.laranja.pk, "up"]),
            reverse("painel_produto_reordenar"),
            reverse("painel_combo_mover", args=[self.combo1.pk, "up"]),
        ):
            self.assertEqual(self.client.get(rota).status_code, 405, rota)

    def test_paginas_do_painel_pedem_para_nao_ser_indexadas(self):
        self.entrar()
        self.assertContains(self.client.get(reverse("dashboard")), 'name="robots" content="noindex, nofollow"')


class LoginTests(PainelBase):
    def _login(self, **extra):
        return self.client.post(reverse("dashboard_login"), {"username": "gela", "password": "senha-forte-123", **extra})

    def test_login_ok_vai_para_o_painel(self):
        self.assertRedirects(self._login(), reverse("dashboard"), fetch_redirect_response=False)

    def test_login_errado_e_nao_staff(self):
        self.assertContains(self.client.post(reverse("dashboard_login"), {"username": "gela", "password": "errada"}), "inválidos")
        resposta = self.client.post(reverse("dashboard_login"), {"username": "cliente", "password": "senha-forte-123"})
        self.assertContains(resposta, "não tem permissão")

    def test_next_interno_e_respeitado(self):
        resposta = self._login(next=reverse("painel_cardapio"))
        self.assertRedirects(resposta, reverse("painel_cardapio"), fetch_redirect_response=False)

    def test_next_externo_e_ignorado(self):
        """Sem isso, um link malicioso poderia mandar o dono para outro site logo após o login."""
        for destino in ("https://site-malicioso.example/", "//site-malicioso.example/", "javascript:alert(1)"):
            self.client.logout()
            resposta = self._login(next=destino)
            self.assertRedirects(resposta, reverse("dashboard"), fetch_redirect_response=False)

    def test_logout(self):
        self.entrar()
        self.assertRedirects(self.client.get(reverse("dashboard_logout")), reverse("dashboard_login"), fetch_redirect_response=False)
        self.assertEqual(self.client.get(reverse("dashboard")).status_code, 302)


class PedidosNoPainelTests(PainelBase):
    def setUp(self):
        self.entrar()
        self.pedido = Pedido.objects.create(nome_cliente="Maria")

    def test_fluxo_de_status_do_pedido(self):
        for rota, esperado in [
            ("dashboard_confirmar_pedido", "confirmado"),
            ("dashboard_preparar_pedido", "preparando"),
            ("dashboard_concluir_pedido", "concluido"),
        ]:
            self.client.post(reverse(rota, args=[self.pedido.pk]))
            self.pedido.refresh_from_db()
            self.assertEqual(self.pedido.status, esperado)

    def test_nao_pula_etapas(self):
        self.client.post(reverse("dashboard_concluir_pedido", args=[self.pedido.pk]))
        self.pedido.refresh_from_db()
        self.assertEqual(self.pedido.status, "pendente")

    def test_visao_geral_lista_esgotados(self):
        self.manga.disponivel = False
        self.manga.save()
        self.combo1.disponivel = False
        self.combo1.save()
        resposta = self.client.get(reverse("dashboard"))
        self.assertContains(resposta, "Esgotados agora")
        self.assertContains(resposta, "Manga")
        self.assertContains(resposta, "Combo 1")


class PrecoTests(TestCase):
    def test_formatos_aceitos(self):
        for texto, esperado in [("13,90", "13.90"), ("13.90", "13.90"), (" R$ 8 ", "8.00"),
                                ("1.234,50", "1234.50"), ("0", "0.00"), ("9999,99", "9999.99")]:
            self.assertEqual(_parse_preco(texto), Decimal(esperado), texto)

    def test_formatos_recusados(self):
        for texto in ["", "abc", "-1", "10000", "1e3", "NaN", "Infinity", "1,2,3", "13,9,0"]:
            with self.assertRaises(ValueError, msg=texto):
                _parse_preco(texto)


class AcoesDeLinhaProdutoTests(PainelBase):
    def setUp(self):
        self.entrar()

    def test_alternar_com_htmx_devolve_so_a_linha(self):
        url = reverse("painel_produto_alternar", args=[self.manga.pk, "disponivel"])
        resposta = self.client.post(url, **HTMX)
        self.assertEqual(resposta.status_code, 200)
        self.manga.refresh_from_db()
        self.assertFalse(self.manga.disponivel)
        self.assertContains(resposta, f'id="produto-{self.manga.pk}"')
        self.assertContains(resposta, "Esgotado")
        self.assertNotContains(resposta, "<html")  # é só um pedaço, não a página toda

    def test_alternar_duas_vezes_volta_ao_estado_original(self):
        url = reverse("painel_produto_alternar", args=[self.manga.pk, "destaque"])
        self.client.post(url, **HTMX)
        self.client.post(url, **HTMX)
        self.manga.refresh_from_db()
        self.assertFalse(self.manga.destaque)

    def test_alternar_sem_htmx_redireciona_com_mensagem(self):
        resposta = self.client.post(reverse("painel_produto_alternar", args=[self.manga.pk, "ativo"]), follow=True)
        self.assertRedirects(resposta, reverse("painel_cardapio"))
        self.assertContains(resposta, "Manga")
        self.manga.refresh_from_db()
        self.assertFalse(self.manga.ativo)

    def test_campo_nao_permitido_da_404_e_nao_altera_nada(self):
        for campo in ("preco", "nome", "ordem", "id", "pk"):
            resposta = self.client.post(reverse("painel_produto_alternar", args=[self.manga.pk, campo]))
            self.assertEqual(resposta.status_code, 404, campo)

    def test_produto_inexistente_da_404(self):
        self.assertEqual(self.client.post(reverse("painel_produto_alternar", args=[99999, "ativo"])).status_code, 404)

    def test_preco_com_virgula(self):
        resposta = self.client.post(reverse("painel_produto_preco", args=[self.manga.pk]), {"preco": "11,50"}, **HTMX)
        self.assertEqual(resposta.status_code, 200)
        self.manga.refresh_from_db()
        self.assertEqual(self.manga.preco, Decimal("11.50"))
        self.assertContains(resposta, 'value="11,50"')  # a linha já volta com o preço novo

    def test_preco_invalido_nao_altera_e_mostra_erro_na_linha(self):
        resposta = self.client.post(reverse("painel_produto_preco", args=[self.manga.pk]), {"preco": "abc"}, **HTMX)
        self.assertEqual(resposta.status_code, 200)
        self.manga.refresh_from_db()
        self.assertEqual(self.manga.preco, Decimal("9.00"))
        self.assertContains(resposta, "Use números")
        self.assertContains(resposta, 'value="abc"')  # mantém o que a pessoa digitou

    def test_preco_negativo_ou_enorme_e_recusado(self):
        for valor in ("-5", "99999"):
            self.client.post(reverse("painel_produto_preco", args=[self.manga.pk]), {"preco": valor}, **HTMX)
            self.manga.refresh_from_db()
            self.assertEqual(self.manga.preco, Decimal("9.00"), valor)

    def test_preco_sem_htmx(self):
        self.client.post(reverse("painel_produto_preco", args=[self.manga.pk]), {"preco": "abc"})
        self.manga.refresh_from_db()
        self.assertEqual(self.manga.preco, Decimal("9.00"))


class OrdenacaoTests(PainelBase):
    def setUp(self):
        self.entrar()

    def test_ordem_inicial_e_alfabetica_quando_tudo_empata(self):
        self.assertEqual(self.ordem_sucos(), ["Laranja", "Manga", "Maracujá"])

    def test_subir_troca_com_o_vizinho_mesmo_com_ordens_iguais(self):
        self.client.post(reverse("painel_produto_mover", args=[self.manga.pk, "up"]), **HTMX)
        self.assertEqual(self.ordem_sucos(), ["Manga", "Laranja", "Maracujá"])

    def test_descer(self):
        self.client.post(reverse("painel_produto_mover", args=[self.laranja.pk, "down"]), **HTMX)
        self.assertEqual(self.ordem_sucos(), ["Manga", "Laranja", "Maracujá"])

    def test_subir_o_primeiro_e_descer_o_ultimo_nao_faz_nada(self):
        self.client.post(reverse("painel_produto_mover", args=[self.laranja.pk, "up"]), **HTMX)
        self.client.post(reverse("painel_produto_mover", args=[self.maracuja.pk, "down"]), **HTMX)
        self.assertEqual(self.ordem_sucos(), ["Laranja", "Manga", "Maracujá"])

    def test_mover_nao_mexe_em_outras_categorias(self):
        antes = Produto.objects.get(pk=self.garrafa.pk).ordem
        self.client.post(reverse("painel_produto_mover", args=[self.manga.pk, "up"]), **HTMX)
        self.assertEqual(Produto.objects.get(pk=self.garrafa.pk).ordem, antes)

    def test_direcao_invalida_da_404(self):
        self.assertEqual(self.client.post(reverse("painel_produto_mover", args=[self.manga.pk, "left"])).status_code, 404)

    def test_htmx_devolve_o_bloco_da_categoria_na_nova_ordem(self):
        resposta = self.client.post(reverse("painel_produto_mover", args=[self.maracuja.pk, "up"]), **HTMX)
        html = resposta.content.decode()
        self.assertIn('id="bloco-sucos"', html)
        self.assertLess(html.index("Maracujá"), html.index("Manga"))

    def _reordenar(self, corpo, bruto=False):
        return self.client.post(
            reverse("painel_produto_reordenar"),
            data=corpo if bruto else json.dumps(corpo),
            content_type="application/json",
        )

    def test_arrastar_grava_a_nova_ordem(self):
        resposta = self._reordenar({"ids": [self.maracuja.pk, self.laranja.pk, self.manga.pk]})
        self.assertEqual(resposta.status_code, 200)
        self.assertEqual(self.ordem_sucos(), ["Maracujá", "Laranja", "Manga"])

    def test_reordenar_recusa_categorias_misturadas(self):
        resposta = self._reordenar({"ids": [self.manga.pk, self.garrafa.pk]})
        self.assertEqual(resposta.status_code, 400)

    def test_reordenar_recusa_lista_incompleta_com_409(self):
        """Lista desatualizada (alguém adicionou produto em outra aba): não aplica pela metade."""
        resposta = self._reordenar({"ids": [self.manga.pk, self.laranja.pk]})
        self.assertEqual(resposta.status_code, 409)
        self.assertEqual(self.ordem_sucos(), ["Laranja", "Manga", "Maracujá"])

    def test_reordenar_recusa_lixo(self):
        self.assertEqual(self._reordenar("não é json", bruto=True).status_code, 400)
        self.assertEqual(self._reordenar({"ids": "x"}).status_code, 400)
        self.assertEqual(self._reordenar({"ids": []}).status_code, 400)
        self.assertEqual(self._reordenar({"ids": [True]}).status_code, 400)
        self.assertEqual(self._reordenar({"ids": [99999]}).status_code, 400)
        self.assertEqual(self._reordenar({"ids": [self.manga.pk, self.manga.pk, self.laranja.pk, self.maracuja.pk]}).status_code, 400)


class FormularioDeProdutoTests(PainelBase):
    def setUp(self):
        self.entrar()

    def _dados(self, **extra):
        dados = {
            "nome": "Suco de Abacaxi", "categoria": "sucos", "descricao": "Refrescante",
            "descricao_longa": "Linha 1\nLinha 2", "preco": "10,50", "ordem": "0",
            "disponivel": "on", "ativo": "on",
            "fotos-TOTAL_FORMS": "2", "fotos-INITIAL_FORMS": "0",
            "fotos-MIN_NUM_FORMS": "0", "fotos-MAX_NUM_FORMS": "1000",
        }
        dados.update(extra)
        return dados

    def test_criar_produto_com_foto_principal_e_foto_extra(self):
        resposta = self.client.post(
            reverse("painel_produto_novo"),
            self._dados(imagem=foto("p.png"), **{"fotos-0-imagem": foto("e.png"), "fotos-0-legenda": "De lado", "fotos-0-ordem": "0"}),
        )
        self.assertRedirects(resposta, reverse("painel_cardapio"))
        produto = Produto.objects.get(nome="Suco de Abacaxi")
        self.assertEqual(produto.preco, Decimal("10.50"))  # vírgula aceita
        self.assertTrue(produto.imagem)
        self.assertEqual(produto.imagens_extras.count(), 1)
        self.assertEqual(produto.imagens_extras.get().legenda, "De lado")
        self.assertEqual(produto.todas_as_imagens()[1]["alt"], "De lado")

    def test_criar_produto_sem_foto(self):
        self.client.post(reverse("painel_produto_novo"), self._dados())
        self.assertFalse(Produto.objects.get(nome="Suco de Abacaxi").imagem)

    def test_nome_e_preco_sao_obrigatorios_e_nada_e_salvo(self):
        resposta = self.client.post(reverse("painel_produto_novo"), self._dados(nome="", preco=""))
        self.assertEqual(resposta.status_code, 200)
        self.assertContains(resposta, "Confira os campos")
        self.assertFalse(Produto.objects.filter(descricao="Refrescante").exists())

    def test_preco_negativo_e_recusado(self):
        resposta = self.client.post(reverse("painel_produto_novo"), self._dados(preco="-3"))
        self.assertEqual(resposta.status_code, 200)
        self.assertFalse(Produto.objects.filter(nome="Suco de Abacaxi").exists())

    def test_arquivo_que_nao_e_imagem_e_recusado(self):
        from django.core.files.uploadedfile import SimpleUploadedFile

        falso = SimpleUploadedFile("virus.png", b"MZ nao sou imagem", content_type="image/png")
        resposta = self.client.post(reverse("painel_produto_novo"), self._dados(imagem=falso))
        self.assertEqual(resposta.status_code, 200)
        self.assertFalse(Produto.objects.filter(nome="Suco de Abacaxi").exists())

    def test_categoria_pre_selecionada_pela_url(self):
        resposta = self.client.get(reverse("painel_produto_novo"), {"categoria": "salgados"})
        self.assertEqual(resposta.context["form"]["categoria"].value(), "salgados")

    def test_editar_produto_mantem_foto_se_nao_enviar_outra(self):
        self.manga.imagem.save("m.png", foto(), save=True)
        caminho = self.manga.imagem.name
        dados = self._dados(nome="Manga Premium", **{"fotos-TOTAL_FORMS": "2"})
        self.client.post(reverse("painel_produto_editar", args=[self.manga.pk]), dados)
        self.manga.refresh_from_db()
        self.assertEqual(self.manga.nome, "Manga Premium")
        self.assertEqual(self.manga.imagem.name, caminho)

    def test_remover_foto_extra(self):
        extra = ImagemProduto.objects.create(produto=self.manga, imagem=foto("x.png"))
        dados = self._dados(**{
            "fotos-TOTAL_FORMS": "3", "fotos-INITIAL_FORMS": "1",
            "fotos-0-id": str(extra.pk), "fotos-0-produto": str(self.manga.pk),
            "fotos-0-DELETE": "on", "fotos-0-ordem": "0",
        })
        self.client.post(reverse("painel_produto_editar", args=[self.manga.pk]), dados)
        self.assertEqual(self.manga.imagens_extras.count(), 0)

    def test_excluir_pede_confirmacao_e_preserva_pedidos_antigos(self):
        from loja.models import ItemPedido

        pedido = Pedido.objects.create(nome_cliente="Ana")
        item = ItemPedido.objects.create(pedido=pedido, produto=self.manga, nome_produto="Manga", preco_unitario=9, quantidade=1)

        url = reverse("painel_produto_excluir", args=[self.manga.pk])
        self.assertContains(self.client.get(url), "Excluir")
        self.assertTrue(Produto.objects.filter(pk=self.manga.pk).exists())  # GET não apaga

        self.client.post(url)
        self.assertFalse(Produto.objects.filter(pk=self.manga.pk).exists())
        item.refresh_from_db()
        self.assertEqual(item.nome_produto, "Manga")  # histórico intacto
        self.assertIsNone(item.produto)


class CombosNoPainelTests(PainelBase):
    def setUp(self):
        self.entrar()

    def test_criar_combo(self):
        resposta = self.client.post(reverse("painel_combo_novo"), {
            "nome": "Combo Família", "composicao": "4 sucos + 4 salgados", "descricao": "",
            "preco": "49,90", "disponivel": "on", "ativo": "on", "ordem": "5",
        })
        self.assertRedirects(resposta, reverse("painel_combos"))
        self.assertEqual(Combo.objects.get(nome="Combo Família").preco, Decimal("49.90"))

    def test_combo_invalido_nao_salva(self):
        resposta = self.client.post(reverse("painel_combo_novo"), {"nome": "", "composicao": "", "preco": "x"})
        self.assertEqual(resposta.status_code, 200)
        self.assertEqual(Combo.objects.count(), 2)

    def test_esgotar_combo_e_preco(self):
        self.client.post(reverse("painel_combo_alternar", args=[self.combo1.pk, "disponivel"]), **HTMX)
        self.client.post(reverse("painel_combo_preco", args=[self.combo1.pk]), {"preco": "11,00"}, **HTMX)
        self.combo1.refresh_from_db()
        self.assertFalse(self.combo1.disponivel)
        self.assertEqual(self.combo1.preco, Decimal("11.00"))

    def test_combo_so_aceita_alternar_disponivel_e_ativo(self):
        self.assertEqual(self.client.post(reverse("painel_combo_alternar", args=[self.combo1.pk, "destaque"])).status_code, 404)

    def test_mover_e_reordenar_combos(self):
        self.client.post(reverse("painel_combo_mover", args=[self.combo2.pk, "up"]), **HTMX)
        self.assertEqual(list(Combo.objects.values_list("nome", flat=True)), ["Combo 2", "Combo 1"])
        resposta = self.client.post(
            reverse("painel_combo_reordenar"),
            data=json.dumps({"ids": [self.combo1.pk, self.combo2.pk]}), content_type="application/json",
        )
        self.assertEqual(resposta.status_code, 200)
        self.assertEqual(list(Combo.objects.values_list("nome", flat=True)), ["Combo 1", "Combo 2"])

    def test_excluir_combo(self):
        self.client.post(reverse("painel_combo_excluir", args=[self.combo1.pk]))
        self.assertFalse(Combo.objects.filter(pk=self.combo1.pk).exists())


class PainelEsiteIntegradosTests(PainelBase):
    """O que o dono faz no painel precisa refletir no site público."""

    def test_esgotar_no_painel_aparece_esgotado_no_site_e_bloqueia_o_pedido(self):
        self.entrar()
        self.client.post(reverse("painel_produto_alternar", args=[self.manga.pk, "disponivel"]), **HTMX)

        publico = self.client.get(reverse("cardapio"))
        item = next(p for p in publico.context["produtos_data"] if p["id"] == self.manga.pk)
        self.assertFalse(item["available"])

        self.client.logout()
        resposta = self.client.post(
            reverse("criar_pedido"), data=json.dumps({"itens": [{"id": self.manga.pk, "quantity": 1}]}),
            content_type="application/json",
        )
        self.assertEqual(resposta.status_code, 409)

    def test_ocultar_no_painel_tira_do_site(self):
        self.entrar()
        self.client.post(reverse("painel_produto_alternar", args=[self.manga.pk, "ativo"]), **HTMX)
        nomes = {p["name"] for p in self.client.get(reverse("home")).context["produtos_data"]}
        self.assertNotIn("Manga", nomes)

    def test_novo_combo_do_painel_aparece_no_site(self):
        self.entrar()
        self.client.post(reverse("painel_combo_novo"), {
            "nome": "Combo Novo", "composicao": "a + b", "preco": "5,00", "disponivel": "on", "ativo": "on", "ordem": "9",
        })
        self.assertContains(self.client.get(reverse("home")), "Combo Novo")
