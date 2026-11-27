import shutil
from pathlib import Path

from django.conf import settings
from django.core.files import File
from django.core.management.base import BaseCommand

from loja.models import Combo, ConfiguracaoLoja, Produto

# Mapa nome do produto -> caminho da foto dentro de loja/static/img/
# (as mesmas fotos que já estavam no site estático, reaproveitadas aqui)
FOTOS = {
    "Açaí 300ml": "acai/acai-300.png",
    "Açaí 500ml": "acai/acai-500.png",
    "Açaí 700ml": "acai/acai-700.png",
    "Açaí na Garrafa": "acai/acai-garrafa.webp",
    "Suco de Laranja": "sucos/laranja.jpg",
    "Suco de Maracujá": "sucos/maracuja.jpg",
    "Suco de Acerola": "sucos/acerola.jpg",
    "Abacaxi com Hortelã": "sucos/abacaxi-hortela.jpg",
    "Suco de Morango": "sucos/morango.png",
    "Suco de Manga": "sucos/manga.jpg",
    "Pão pizza": "salgados/paopizza.jpg",
    "Frango": "salgados/frango.jpg",
    "Carne": "salgados/carne.jpg",
    "Enroladinho": "salgados/enroladinho.jpg",
    "Pão de Queijo": "salgados/pao-de-queijo.jpg",
}


class Command(BaseCommand):
    help = (
        "Popula o banco com a configuração, os produtos e as fotos reais da "
        "Gela Juice. Por padrão NÃO sobrescreve nada que já existe (seguro "
        "para rodar a cada deploy); use --force para restaurar os valores "
        "originais."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--demo",
            action="store_true",
            help=(
                "Gera fotos extras e descrição de EXEMPLO nos produtos, só para "
                "testar a galeria do modal. NÃO use em produção."
            ),
        )
        parser.add_argument(
            "--force",
            action="store_true",
            help="Sobrescreve preços/descrições/configuração com os valores originais.",
        )

    def handle(self, *args, **options):
        force = options["force"]

        config = ConfiguracaoLoja.obter()
        if config.whatsapp_numero and not force:
            self.stdout.write("Configuração da loja já preenchida — mantida (use --force para sobrescrever).")
        else:
            self._preencher_config(config)

        self._popular_produtos(force)
        self._popular_combos(force)

        if options["demo"]:
            self._popular_demo()

    def _popular_combos(self, force):
        combos = [
            # (nome, composição, preço, ordem) — valores que já estavam no site
            ("Combo Açaí", "1 Açaí 300ml + 1 salgado", "17.90", 0),
            ("Combo Suco", "1 suco natural + 1 salgado", "13.90", 1),
            ("Combo Duplo", "2 sucos + 2 salgados", "24.90", 2),
        ]
        criados = 0
        for nome, composicao, preco, ordem in combos:
            valores = {"composicao": composicao, "preco": preco, "ordem": ordem}
            if force:
                _, created = Combo.objects.update_or_create(nome=nome, defaults=valores)
            else:
                _, created = Combo.objects.get_or_create(nome=nome, defaults=valores)
            criados += created
        self.stdout.write(self.style.SUCCESS(f"Combos: {criados} criados."))

    def _popular_demo(self):
        from loja.demo_media import preencher_galeria_demo

        fotos = descricoes = 0
        for produto in Produto.objects.filter(ativo=True):
            criadas, descricao = preencher_galeria_demo(produto)
            fotos += criadas
            descricoes += descricao
        self.stdout.write(
            self.style.WARNING(
                f"MODO DEMO: {fotos} fotos extras e {descricoes} descrições de "
                "exemplo criadas. Troque pelas reais no admin antes de publicar."
            )
        )

    def _preencher_config(self, config):
        config.nome_loja = "Gela Juice"
        config.whatsapp_numero = "556199893803"
        config.endereco = "QR 629 conjunto 3 casa 5"
        config.cidade = "Brasília - DF"
        config.maps_url = "https://maps.app.goo.gl/TQ5a5zDrREUTCkM56"
        config.instagram_url = "https://www.instagram.com/gelajuice/"
        config.horario_seg_sex = "06:00 às 18:00"
        config.horario_sabado = "07:00 às 17:00"
        config.horario_domingo = "11:00 às 17:00"
        config.save()
        self.stdout.write(self.style.SUCCESS("Configuração da loja preenchida."))

    def _popular_produtos(self, force):
        produtos = [
            # (nome, categoria, descrição, preço, destaque, acompanhamento, ativo, ordem)
            ("Açaí 300ml", Produto.Categoria.ACAI, "Açaí cremoso e refrescante.", "13.90", False, False, False, 1),
            ("Açaí 500ml", Produto.Categoria.ACAI, "Cremoso, refrescante e cheio de sabor.", "18.90", True, False, False, 2),
            ("Açaí 700ml", Produto.Categoria.ACAI, "Para quem quer aproveitar ainda mais.", "24.90", False, False, False, 3),
            ("Açaí na Garrafa", Produto.Categoria.ACAI, "Praticidade para levar para qualquer lugar.", "13.90", True, False, True, 0),
            ("Suco de Laranja", Produto.Categoria.SUCOS, "Feito com laranjas selecionadas.", "8.00", False, False, True, 0),
            ("Suco de Maracujá", Produto.Categoria.SUCOS, "Azedinho na medida certa.", "9.00", False, False, True, 1),
            ("Suco de Acerola", Produto.Categoria.SUCOS, "Fresco e rico em vitamina C.", "8.00", False, False, False, 2),
            ("Abacaxi com Hortelã", Produto.Categoria.SUCOS, "A combinação clássica que refresca.", "10.00", True, False, True, 3),
            ("Suco de Morango", Produto.Categoria.SUCOS, "Doce, natural e cheio de sabor.", "11.00", False, False, False, 4),
            ("Suco de Manga", Produto.Categoria.SUCOS, "Tropical e naturalmente doce.", "8.00", False, False, True, 5),
            ("Pão pizza", Produto.Categoria.SALGADOS, "Massa macia com recheio cremoso.", "5.00", False, True, True, 0),
            ("Frango", Produto.Categoria.SALGADOS, "Crocante por fora, saboroso por dentro.", "5.00", False, True, True, 1),
            ("Carne", Produto.Categoria.SALGADOS, "Massa amanteigada com recheio especial.", "5.00", False, True, True, 2),
            ("Enroladinho", Produto.Categoria.SALGADOS, "Prático e cheio de sabor.", "5.00", False, True, True, 3),
            ("Pão de Queijo", Produto.Categoria.SALGADOS, "Quentinho e derretendo por dentro.", "2.00", False, True, True, 4),
        ]

        criados, atualizados, fotos_ok = 0, 0, 0
        static_img_dir = Path(settings.BASE_DIR) / "loja" / "static" / "img"

        for nome, categoria, descricao, preco, destaque, acompanhamento, ativo, ordem in produtos:
            valores = {
                "descricao": descricao,
                "preco": preco,
                "destaque": destaque,
                "acompanhamento": acompanhamento,
                "ativo": ativo,
                "ordem": ordem,
            }
            if force:
                produto, created = Produto.objects.update_or_create(
                    nome=nome, categoria=categoria, defaults=valores
                )
            else:
                produto, created = Produto.objects.get_or_create(
                    nome=nome, categoria=categoria, defaults=valores
                )
            criados += created
            atualizados += (not created) and force

            if not produto.imagem:
                foto_rel = FOTOS.get(nome)
                if foto_rel:
                    origem = static_img_dir / foto_rel
                    if origem.exists():
                        with open(origem, "rb") as f:
                            produto.imagem.save(Path(foto_rel).name, File(f), save=True)
                        fotos_ok += 1

        self.stdout.write(
            self.style.SUCCESS(
                f"Produtos: {criados} criados, {atualizados} sobrescritos. "
                f"Fotos vinculadas: {fotos_ok}."
            )
        )
