import io
import json
import shutil
import tempfile
from decimal import Decimal

from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.db import connection
from django.test import Client, TestCase, override_settings
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from PIL import Image

from .imagens import LADO_MAXIMO, otimizar_upload
from .models import Combo, ConfiguracaoLoja, ImagemProduto, ItemPedido, Pedido, Produto


def png_bytes(tamanho=(40, 30), cor=(200, 80, 20)):
    buffer = io.BytesIO()
    Image.new("RGB", tamanho, cor).save(buffer, "PNG")
    return buffer.getvalue()


def foto(nome="foto.png", **kwargs):
    return SimpleUploadedFile(nome, png_bytes(**kwargs), content_type="image/png")


class MediaTemporariaMixin:
    """Grava as fotos dos testes numa pasta temporária (não suja o media/ real)."""

    @classmethod
    def setUpClass(cls):
        cls._midia = tempfile.mkdtemp()
        cls._override = override_settings(MEDIA_ROOT=cls._midia)
        cls._override.enable()
        super().setUpClass()

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        cls._override.disable()
        shutil.rmtree(cls._midia, ignore_errors=True)


class BaseLojaTestCase(MediaTemporariaMixin, TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.garrafa = Produto.objects.create(
            nome="Açaí na Garrafa", categoria=Produto.Categoria.ACAI,
            descricao="x", preco=Decimal("13.90"), destaque=True,
        )
        cls.manga = Produto.objects.create(
            nome="Suco de Manga", categoria=Produto.Categoria.SUCOS,
            descricao="y", preco=Decimal("8.00"),
        )
        cls.inativo = Produto.objects.create(
            nome="Suco de Morango", categoria=Produto.Categoria.SUCOS,
            descricao="x", preco=Decimal("11.00"), ativo=False,
        )
        cls.combo = Combo.objects.create(
            nome="Combo Suco", composicao="1 suco + 1 salgado", preco=Decimal("13.90")
        )


def dados_do_produto(resposta, produto):
    return next(p for p in resposta.context["produtos_data"] if p["id"] == produto.id)


# ============================================================
# Páginas públicas
# ============================================================

class HomeTests(BaseLojaTestCase):
    def test_home_carrega_e_so_leva_produtos_ativos_no_json(self):
        resposta = self.client.get(reverse("home"))
        self.assertEqual(resposta.status_code, 200)
        nomes = {p["name"] for p in resposta.context["produtos_data"]}
        self.assertEqual(nomes, {"Açaí na Garrafa", "Suco de Manga"})

    def test_home_mostra_combos_do_banco(self):
        resposta = self.client.get(reverse("home"))
        self.assertContains(resposta, "Combo Suco")
        self.assertContains(resposta, f'data-combo-id="combo-{self.combo.id}"')

    def test_secao_de_combos_some_se_nao_ha_combo_ativo(self):
        Combo.objects.update(ativo=False)
        resposta = self.client.get(reverse("home"))
        self.assertNotContains(resposta, 'id="combos"')

    def test_home_nao_tem_mais_a_grade_do_cardapio_completo(self):
        resposta = self.client.get(reverse("home"))
        self.assertNotContains(resposta, 'id="menu-products"')
        self.assertContains(resposta, reverse("cardapio"))


class CardapioPageTests(BaseLojaTestCase):
    def test_pagina_do_cardapio(self):
        resposta = self.client.get(reverse("cardapio"))
        self.assertEqual(resposta.status_code, 200)
        self.assertContains(resposta, 'id="menu-products"')
        self.assertContains(resposta, 'id="menu-search"')
        self.assertContains(resposta, "<h1")
        usados = {t.name for t in resposta.templates}
        for nome in ("loja/partials/_cardapio.html", "loja/partials/_cardapio_filtros.html"):
            self.assertIn(nome, usados)

    def test_categoria_da_url_vira_filtro_inicial(self):
        resposta = self.client.get(reverse("cardapio"), {"categoria": "sucos"})
        self.assertEqual(resposta.context["categoria_inicial"], "sucos")
        self.assertContains(resposta, 'data-initial="sucos"')

    def test_categoria_invalida_cai_em_todos(self):
        resposta = self.client.get(reverse("cardapio"), {"categoria": "<script>"})
        self.assertEqual(resposta.context["categoria_inicial"], "todos")
        self.assertNotContains(resposta, "<script>alert")

    def test_filtro_combos_so_aparece_se_existe_combo(self):
        self.assertContains(self.client.get(reverse("cardapio")), 'data-filter="combos"')
        Combo.objects.update(ativo=False)
        self.assertNotContains(self.client.get(reverse("cardapio")), 'data-filter="combos"')


class TemplatesLimposTests(BaseLojaTestCase):
    """Garante que nenhum comentário/tag de template vaza como texto na página
    (um `{# ... #}` de várias linhas, por exemplo, apareceria literalmente)."""

    def test_nenhuma_sobra_de_sintaxe_de_template(self):
        for nome in ("home", "cardapio"):
            html = self.client.get(reverse(nome)).content.decode()
            for sobra in ("{#", "#}", "{%", "%}", "{{", "}}"):
                self.assertNotIn(sobra, html, f"'{sobra}' apareceu na página {nome}")


class MenuTests(BaseLojaTestCase):
    def test_dropdown_lista_so_categorias_com_produto_ativo(self):
        resposta = self.client.get(reverse("home"))
        slugs = [c["slug"] for c in resposta.context["menu_categorias"]]
        self.assertEqual(slugs, ["acai", "sucos", "combos"])  # sem "salgados": não há produto ativo

    def test_contagem_ignora_inativos(self):
        categorias = {c["slug"]: c for c in self.client.get(reverse("home")).context["menu_categorias"]}
        self.assertEqual(categorias["sucos"]["quantidade"], 1)  # o Morango está inativo

    def test_miniatura_vem_da_foto_de_um_produto_da_categoria(self):
        self.garrafa.imagem.save("g.png", foto(), save=True)
        categorias = {c["slug"]: c for c in self.client.get(reverse("home")).context["menu_categorias"]}
        self.assertIn("g", categorias["acai"]["miniatura"])
        self.assertEqual(categorias["sucos"]["miniatura"], "")  # sem foto: usa emoji

    def test_opcoes_do_menu_e_links_entre_paginas(self):
        resposta = self.client.get(reverse("cardapio"))
        for rotulo in ("Início", "Cardápio", "Combos", "Sobre", "Localização"):
            self.assertContains(resposta, f">{rotulo}</a>")
        # âncoras de "Sobre"/"Localização" apontam para a HOME (funcionam da página do cardápio)
        self.assertContains(resposta, 'href="/#sobre"')
        self.assertContains(resposta, 'href="/#localizacao"')

    def test_pagina_atual_fica_marcada(self):
        self.assertContains(self.client.get(reverse("home")), 'data-nav="home" aria-current="page"')
        self.assertContains(self.client.get(reverse("cardapio")), 'data-nav="cardapio" aria-current="page"')

    def test_partials_do_menu_e_da_barra_inferior(self):
        usados = {t.name for t in self.client.get(reverse("home")).templates}
        for nome in ("loja/partials/_header.html", "loja/partials/_menu_navegacao.html", "loja/partials/_bottom_nav.html"):
            self.assertIn(nome, usados)


class EsgotadoNoSiteTests(BaseLojaTestCase):
    def test_json_marca_produto_e_combo_esgotados(self):
        self.manga.disponivel = False
        self.manga.save()
        self.combo.disponivel = False
        self.combo.save()
        resposta = self.client.get(reverse("home"))
        self.assertFalse(dados_do_produto(resposta, self.manga)["available"])
        self.assertTrue(dados_do_produto(resposta, self.garrafa)["available"])
        self.assertFalse(resposta.context["combos_data"][0]["available"])
        self.assertContains(resposta, "Esgotado")  # botão do combo

    def test_produto_esgotado_continua_na_lista(self):
        self.manga.disponivel = False
        self.manga.save()
        nomes = {p["name"] for p in self.client.get(reverse("cardapio")).context["produtos_data"]}
        self.assertIn("Suco de Manga", nomes)


# ============================================================
# Detalhes do produto (galeria + descrição)
# ============================================================

class DetalhesDoProdutoTests(BaseLojaTestCase):
    def test_json_traz_descricao_detalhada_e_categoria(self):
        self.garrafa.descricao_longa = "Linha 1\nLinha 2"
        self.garrafa.save()
        item = dados_do_produto(self.client.get(reverse("home")), self.garrafa)
        self.assertEqual(item["longDescription"], "Linha 1\nLinha 2")
        self.assertEqual(item["categoryLabel"], "Açaí")

    def test_descricao_detalhada_vazia_cai_pra_descricao_curta(self):
        item = dados_do_produto(self.client.get(reverse("home")), self.garrafa)
        self.assertEqual(item["longDescription"], self.garrafa.descricao)

    def test_galeria_junta_foto_principal_e_extras_na_ordem(self):
        self.garrafa.imagem.save("principal.png", foto(), save=True)
        ImagemProduto.objects.create(produto=self.garrafa, imagem=foto("b.png"), ordem=2, legenda="B")
        ImagemProduto.objects.create(produto=self.garrafa, imagem=foto("a.png"), ordem=1)

        imagens = Produto.objects.prefetch_related("imagens_extras").get(pk=self.garrafa.pk).todas_as_imagens()
        self.assertEqual(len(imagens), 3)
        self.assertIn("principal", imagens[0]["src"])
        self.assertIn("a", imagens[1]["src"].split("/")[-1])
        self.assertEqual(imagens[2]["alt"], "B")
        self.assertEqual(imagens[1]["alt"], self.garrafa.nome)

    def test_numero_de_consultas_nao_cresce_com_o_numero_de_produtos(self):
        ConfiguracaoLoja.obter()
        self.client.get(reverse("home"))
        with CaptureQueriesContext(connection) as poucas:
            self.client.get(reverse("home"))
        for i in range(8):
            Produto.objects.create(nome=f"P{i}", categoria="sucos", descricao="x", preco=Decimal("5"))
        with CaptureQueriesContext(connection) as muitas:
            self.client.get(reverse("home"))
        self.assertEqual(len(poucas), len(muitas))  # sem "uma consulta por produto" (N+1)

    def test_nome_com_script_nao_quebra_a_pagina(self):
        Produto.objects.create(
            nome="</script><script>alert(1)</script>", categoria="sucos", descricao="x", preco=Decimal("5")
        )
        html = self.client.get(reverse("home")).content.decode()
        self.assertNotIn("<script>alert(1)</script>", html)


# ============================================================
# Fotos: otimização automática de uploads
# ============================================================

class OtimizacaoDeImagensTests(MediaTemporariaMixin, TestCase):
    def _jpeg(self, tamanho, orientacao=None):
        imagem = Image.new("RGB", tamanho, (30, 120, 200))
        buffer = io.BytesIO()
        kwargs = {}
        if orientacao:
            exif = imagem.getexif()
            exif[0x0112] = orientacao
            kwargs["exif"] = exif
        imagem.save(buffer, "JPEG", **kwargs)
        return SimpleUploadedFile("foto.jpg", buffer.getvalue(), content_type="image/jpeg")

    def test_foto_grande_e_reduzida(self):
        resultado = otimizar_upload(self._jpeg((4000, 3000)))
        self.assertLessEqual(max(Image.open(resultado).size), LADO_MAXIMO)

    def test_foto_pequena_passa_intacta(self):
        original = foto(tamanho=(200, 150))
        self.assertIs(otimizar_upload(original), original)

    def test_rotacao_do_celular_e_corrigida(self):
        # orientação EXIF 6 = "gire 90°": uma foto 300x200 vira 200x300
        resultado = otimizar_upload(self._jpeg((300, 200), orientacao=6))
        self.assertEqual(Image.open(resultado).size, (200, 300))

    def test_arquivo_que_nao_e_imagem_nao_explode(self):
        lixo = SimpleUploadedFile("x.png", b"isto nao e imagem", content_type="image/png")
        self.assertIs(otimizar_upload(lixo), lixo)

    def test_upload_grande_e_otimizado_ao_salvar_o_produto(self):
        produto = Produto.objects.create(
            nome="X", categoria="sucos", descricao="x", preco=1, imagem=self._jpeg((4000, 3000))
        )
        self.assertLessEqual(max(Image.open(produto.imagem.path).size), LADO_MAXIMO)


# ============================================================
# Pedido pela API (criar_pedido)
# ============================================================

class CriarPedidoTests(BaseLojaTestCase):
    def _post(self, payload, client=None):
        client = client or Client(enforce_csrf_checks=True)
        client.get(reverse("home"))  # define o cookie CSRF
        return client.post(
            reverse("criar_pedido"),
            data=json.dumps(payload),
            content_type="application/json",
            HTTP_X_CSRFTOKEN=client.cookies["csrftoken"].value,
        )

    def test_exige_csrf(self):
        client = Client(enforce_csrf_checks=True)
        resposta = client.post(
            reverse("criar_pedido"),
            data=json.dumps({"itens": [{"id": self.garrafa.id, "quantity": 1}]}),
            content_type="application/json",
        )
        self.assertEqual(resposta.status_code, 403)

    def test_preco_vem_do_banco_e_nao_do_navegador(self):
        resposta = self._post({"itens": [{"id": self.garrafa.id, "price": 0.01, "name": "HACK", "quantity": 2}]})
        self.assertEqual(resposta.status_code, 200)
        pedido = Pedido.objects.get(pk=resposta.json()["pedido_id"])
        item = pedido.itens.get()
        self.assertEqual(item.preco_unitario, Decimal("13.90"))
        self.assertEqual(item.nome_produto, "Açaí na Garrafa")
        self.assertEqual(pedido.total, Decimal("27.80"))

    def test_combo_entra_no_pedido_com_preco_do_banco(self):
        resposta = self._post({"itens": [{"id": f"combo-{self.combo.id}", "price": 0.01, "quantity": 2}]})
        self.assertEqual(resposta.status_code, 200)
        item = Pedido.objects.get(pk=resposta.json()["pedido_id"]).itens.get()
        self.assertEqual(item.combo, self.combo)
        self.assertIsNone(item.produto)
        self.assertEqual(item.nome_produto, "Combo Suco")
        self.assertEqual(item.preco_unitario, Decimal("13.90"))

    def test_pedido_misto_soma_produto_e_combo(self):
        resposta = self._post({"itens": [
            {"id": self.garrafa.id, "quantity": 1},
            {"id": f"combo-{self.combo.id}", "quantity": 1},
        ]})
        self.assertEqual(resposta.json()["total"], 27.8)

    def test_produto_esgotado_recusa_o_pedido_com_409(self):
        self.manga.disponivel = False
        self.manga.save()
        resposta = self._post({"itens": [
            {"id": self.garrafa.id, "quantity": 1},
            {"id": self.manga.id, "quantity": 1},
        ]})
        self.assertEqual(resposta.status_code, 409)
        self.assertIn("Suco de Manga", resposta.json()["erro"])
        self.assertEqual(Pedido.objects.count(), 0)  # nada foi gravado

    def test_combo_esgotado_recusa_o_pedido(self):
        self.combo.disponivel = False
        self.combo.save()
        self.assertEqual(self._post({"itens": [{"id": f"combo-{self.combo.id}", "quantity": 1}]}).status_code, 409)

    def test_ignora_inativo_inexistente_e_ids_malformados(self):
        resposta = self._post({"itens": [
            {"id": self.inativo.id, "quantity": 1},
            {"id": 99999, "quantity": 1},
            {"id": "combo-abc", "quantity": 1},
            {"id": "combo-99999", "quantity": 1},
            {"id": True, "quantity": 1},
            {"id": None},
            "lixo",
        ]})
        self.assertEqual(resposta.status_code, 400)
        self.assertEqual(Pedido.objects.count(), 0)

    def test_carrinho_vazio_e_json_invalido(self):
        self.assertEqual(self._post({"itens": []}).status_code, 400)
        client = Client(enforce_csrf_checks=True)
        client.get(reverse("home"))
        resposta = client.post(
            reverse("criar_pedido"), data="isso não é json", content_type="application/json",
            HTTP_X_CSRFTOKEN=client.cookies["csrftoken"].value,
        )
        self.assertEqual(resposta.status_code, 400)

    def test_quantidade_e_limitada(self):
        resposta = self._post({"itens": [{"id": self.garrafa.id, "quantity": 99999}]})
        self.assertEqual(Pedido.objects.get(pk=resposta.json()["pedido_id"]).itens.get().quantidade, 50)


# ============================================================
# Modelos e seed
# ============================================================

class ConfiguracaoLojaTests(TestCase):
    def test_singleton(self):
        ConfiguracaoLoja.objects.create(whatsapp_numero="1")
        ConfiguracaoLoja.objects.create(whatsapp_numero="2")
        self.assertEqual(ConfiguracaoLoja.objects.count(), 1)


class SeedTests(MediaTemporariaMixin, TestCase):
    def test_seed_cria_produtos_e_combos_sem_sobrescrever_na_segunda_vez(self):
        call_command("seed_gela", verbosity=0)
        self.assertEqual(Combo.objects.count(), 3)
        Combo.objects.filter(nome="Combo Açaí").update(preco=Decimal("99.00"))
        call_command("seed_gela", verbosity=0)
        self.assertEqual(Combo.objects.get(nome="Combo Açaí").preco, Decimal("99.00"))  # preservado
        call_command("seed_gela", "--force", verbosity=0)
        self.assertEqual(Combo.objects.get(nome="Combo Açaí").preco, Decimal("17.90"))

    def test_demo_gera_galeria_uma_unica_vez_e_nao_roda_sem_a_flag(self):
        call_command("seed_gela", verbosity=0)
        self.assertEqual(ImagemProduto.objects.count(), 0)
        call_command("seed_gela", "--demo", verbosity=0)
        primeira = ImagemProduto.objects.count()
        self.assertGreater(primeira, 0)
        call_command("seed_gela", "--demo", verbosity=0)
        self.assertEqual(ImagemProduto.objects.count(), primeira)
