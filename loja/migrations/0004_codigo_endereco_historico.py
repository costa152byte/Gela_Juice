"""Código de acompanhamento, endereço de entrega e histórico de status do Pedido.

O código precisa ser ÚNICO, mas os pedidos que já existem não têm um. Por isso a
ordem é: (1) cria o campo aceitando vazio, (2) dá um código para cada pedido
existente e reconstrói o histórico que dá para reconstruir, (3) só então torna
o campo obrigatório e único.
"""

import secrets
import string

import django.db.models.deletion
from django.db import migrations, models


def preencher_codigos_e_historico(apps, schema_editor):
    Pedido = apps.get_model("loja", "Pedido")
    HistoricoStatus = apps.get_model("loja", "HistoricoStatus")
    alfabeto = string.ascii_lowercase + string.digits
    usados = set()

    for pedido in Pedido.objects.all().order_by("pk"):
        while True:
            codigo = "".join(secrets.choice(alfabeto) for _ in range(12))
            if codigo not in usados:
                break
        usados.add(codigo)
        Pedido.objects.filter(pk=pedido.pk).update(codigo=codigo)

        # Histórico possível: "recebido" na criação e, se já mudou, o status atual.
        # (auto_now_add ignora a data passada no create, então acertamos com update.)
        inicial = HistoricoStatus.objects.create(pedido=pedido, status="pendente")
        HistoricoStatus.objects.filter(pk=inicial.pk).update(em=pedido.criado_em)
        if pedido.status != "pendente":
            atual = HistoricoStatus.objects.create(pedido=pedido, status=pedido.status)
            HistoricoStatus.objects.filter(pk=atual.pk).update(em=pedido.atualizado_em)


class Migration(migrations.Migration):

    dependencies = [
        ("loja", "0003_disponivel_e_combos"),
    ]

    operations = [
        migrations.AddField(
            model_name="pedido",
            name="codigo",
            field=models.CharField(editable=False, max_length=16, null=True),
        ),
        migrations.AddField(
            model_name="pedido",
            name="endereco_entrega",
            field=models.CharField(blank=True, max_length=200, verbose_name="Endereço de entrega"),
        ),
        migrations.AlterField(
            model_name="pedido",
            name="telefone_cliente",
            field=models.CharField(blank=True, help_text="Só dígitos, com DDD (ex: 61998765432).", max_length=20, verbose_name="WhatsApp do cliente"),
        ),
        migrations.CreateModel(
            name="HistoricoStatus",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("status", models.CharField(choices=[("pendente", "Pendente"), ("confirmado", "Confirmado"), ("preparando", "Preparando"), ("concluido", "Concluído"), ("cancelado", "Cancelado")], max_length=20)),
                ("em", models.DateTimeField(auto_now_add=True)),
                ("pedido", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="historico", to="loja.pedido")),
            ],
            options={
                "verbose_name": "Histórico de status",
                "verbose_name_plural": "Histórico de status",
                "ordering": ["em", "id"],
            },
        ),
        migrations.RunPython(preencher_codigos_e_historico, migrations.RunPython.noop),
        migrations.AlterField(
            model_name="pedido",
            name="codigo",
            field=models.CharField(editable=False, help_text="Segredo do link de acompanhamento do cliente (/pedido/<codigo>/).", max_length=16, unique=True),
        ),
    ]
