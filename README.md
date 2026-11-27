# Gela Juice — Site + Painel (Django)

Site da Gela Juice (home, cardápio, pedido pelo WhatsApp) com **painel administrativo
próprio** para atualizar o cardápio sem mexer em código, e base pronta para pagamento
online (Mercado Pago), um **quadro de pedidos** com aviso de pedido novo e um **controle de vendas e gastos** da loja. Veja **[ROADMAP.md](ROADMAP.md)** para o que já está pronto e o
que falta, por etapas.

## Apps

| App | Responsabilidade |
|---|---|
| `loja` | Domínio (Produto, Combo, Pedido, fotos, configuração da loja) e **site público** (`/` e `/cardapio/`) |
| `painel` | **Painel administrativo** (`/dashboard/`): cardápio, combos, pedidos |
| `financeiro` | **Controle da loja**: vendas, gastos, fechamento de caixa, relatório mensal com gráfico e exportação para Excel |
| `pagamentos` | Pagamento online via Mercado Pago (iniciar, retorno, webhook) |

O carrinho roda no navegador (JavaScript + LocalStorage). Ao finalizar, o pedido é gravado
no banco **antes** de abrir o WhatsApp ou o pagamento — por isso aparece no painel.

## Rodando localmente

```bash
python -m venv venv
venv\Scripts\activate          # Windows  (Linux/Mac: source venv/bin/activate)
pip install -r requirements.txt

python manage.py migrate
python manage.py seed_gela                 # produtos, combos, fotos e dados da loja
python manage.py createsuperuser           # seu login do painel
python manage.py runserver
```

Opcional, só no seu computador: `python manage.py seed_gela --demo` cria 2 fotos extras e
uma descrição **de exemplo** por produto (marcadas "IMAGEM DE EXEMPLO") para você testar o
modal. O `build.sh` do Render **não** usa `--demo`.

Testes (304): `python manage.py test`

## Páginas

| Endereço | O que é | Login |
|---|---|---|
| `/` | Home: apresentação, como pedir, queridinhos, combos, sobre, localização, Instagram | não |
| `/cardapio/` | Cardápio completo: busca, filtros (`?categoria=sucos`), combos | não |
| `/pedido/<código>/` | **Acompanhamento do pedido** (link que o cliente recebe no WhatsApp) | só quem tem o link |
| `/dashboard/` | Visão geral: pedidos, faturamento do mês, itens esgotados | sim |
| `/dashboard/pedidos/` | **Quadro de pedidos** por etapa, com aviso de pedido novo | sim |
| `/dashboard/cardapio/` | Produtos: esgotar, ocultar, destacar, preço, ordem, editar | sim |
| `/dashboard/combos/` | Combos: mesmas ações | sim |
| `/dashboard/financeiro/` | **Caixa do dia**: lançar venda/gasto, totais do dia | sim |
| `/dashboard/financeiro/vendas/` · `/gastos/` | Listas por mês, com filtros, busca e paginação | sim |
| `/dashboard/financeiro/relatorio/` | **Relatório do mês**: gráfico, comparação, por forma/categoria/perdas | sim |
| `/dashboard/financeiro/fechamento/` | **Fechamento de caixa**: confere o dinheiro da gaveta | sim |
| `/dashboard/financeiro/exportar/?mes=AAAA-MM` | Baixa a planilha do mês (.xlsx) | sim |
| `/admin/` | Admin do Django (usuários, configuração da loja, pedidos) | sim |

Login do painel e do admin: o mesmo, de um usuário **administrador** (`is_staff`).

## Dia a dia no painel

- **Acabou um produto?** `/dashboard/cardapio/` → desligue a chave **Disponível hoje**. Ele
  continua no site como "Esgotado" e **não pode ser pedido** (o servidor também recusa, mesmo
  com um carrinho antigo aberto no celular do cliente).
- **Preço:** edite direto na tabela (aceita `13,90`). **Ordem:** arraste ⋮⋮ ou use ↑ ↓.
- **Novo produto / editar:** formulário com **pré-visualização ao vivo** do card, foto
  principal e fotos extras (aparecem no modal do cliente).
- **Fotos:** podem ser enviadas direto do celular — são giradas, redimensionadas (lado
  maior 1400px) e comprimidas automaticamente.
- Esconder do site (`No site`) é diferente de esgotado: some por completo.

## Pedidos online

**Para o cliente** (carrinho → "Seus dados"): nome, WhatsApp (opcional), retirada ou entrega (com
endereço) e observações. Os dados ficam lembrados neste aparelho (menos as observações). A
mensagem do WhatsApp já sai preenchida e leva um **link de acompanhamento**
(`/pedido/<código>/`): linha do tempo com a hora de cada etapa, que **se atualiza sozinha**.
O link só funciona para quem o recebeu (código aleatório de 12 caracteres) e não mostra o
telefone do cliente. Tocar duas vezes em "Finalizar" **não duplica** o pedido.

**Para o dono** (menu lateral → **Pedidos**): quadro com 4 colunas — Novos, Confirmados, Em
preparo e Concluídos hoje. Cada cartão mostra cliente, itens, observação, endereço, total, há
quanto tempo está na etapa (fica destacado se esperar demais) e se foi pago online.

- Botão de **avançar** a etapa; **Cancelar** (pede confirmação). Se duas pessoas estiverem com
  o quadro aberto, o botão desatualizado **não pula etapa**: avisa que o pedido já mudou.
- **💬 WhatsApp:** abre a conversa com o cliente com a mensagem da etapa já escrita
  (e o link de acompanhamento).
- **🖨 Comanda:** página limpa para impressora térmica de 80 mm ou papel comum.
- **Aviso de pedido novo:** a tela confere a cada 10 s e avisa com **som** (ligue no botão
  "Som" — o navegador só libera som depois de um toque), aviso na tela, número no título da aba
  e selo no menu. **Deixe a aba aberta**: com a aba escondida por muito tempo o navegador pode
  atrasar os avisos. (Aviso com o painel fechado exige notificação push — ver ROADMAP.)
- Concluir um pedido **gera a venda** no controle da loja automaticamente.

## Controle da loja (vendas e gastos)

Menu lateral do painel → **Controle da loja**. Pensado para o celular, no balcão:

- **Lançar venda** (valor + Pix/Dinheiro/Débito/Crédito) e **lançar gasto** em poucos toques,
  direto na tela *Caixa do dia*. Vendas de balcão e WhatsApp são lançadas por **valor total**.
- **Pedido do site concluído vira venda sozinho** (forma "Pagamento online" se foi pago pelo
  Mercado Pago, ou **"A definir"** — a tela avisa e você acerta com um toque em *Editar*).
- **Gastos** têm 4 tipos: compra de material, **perda** (com motivo: venceu, quebrou, erro de
  preparo, sobra...), despesa fixa e outras. Dá para anexar foto da nota (otimizada).
- **Perda é indicador**: aparece nos relatórios, mas **não é subtraída do resultado** — o
  dinheiro dela já saiu na compra do material; subtrair de novo contaria duas vezes.
- **Fechamento de caixa**: informe o troco inicial e quanto contou na gaveta. O sistema calcula
  `esperado = troco + vendas em dinheiro − gastos pagos em dinheiro` (perda não tira dinheiro da
  gaveta) e mostra *sobrou / faltou / bate certinho* enquanto você digita.
- **Relatório do mês**: vendas, gastos, resultado, perdas (% das compras), gráfico por dia,
  ticket médio, melhor dia, quebras por forma de pagamento / origem / categoria / motivo de
  perda. No mês corrente a comparação é com o **mesmo trecho** do mês passado (1..hoje).
- **Exportar para Excel**: abas Resumo, Vendas e Gastos, com valores em R$ e datas reais.
- Valores aceitam `12,50`, `1.200,00` e `12.5`. **`1.200` sem vírgula é recusado** (ambíguo:
  mil e duzentos ou um e vinte) — o sistema pede a vírgula em vez de adivinhar errado.

## Estrutura dos templates (`loja/templates/loja/`)

`home.html` e `cardapio.html` estendem `site_base.html` (cabeçalho, carrinho, barra inferior,
modal, rodapé) e só preenchem o miolo com `{% include %}` de `partials/`:

| Quer mexer em... | Edite |
|---|---|
| **Opções do menu** (Início, Cardápio, Combos...) | `partials/_menu_navegacao.html` |
| Cabeçalho (logo, carrinho, hambúrguer) | `partials/_header.html` |
| Barra inferior do celular | `partials/_bottom_nav.html` |
| **Cardápio** (título, busca, grade) / filtros | `partials/_cardapio.html` / `_cardapio_filtros.html` |
| Combos | `partials/_combos.html` (dados vêm do painel) |
| Janela de detalhes do produto | `partials/_modal_produto.html` |
| Hero, como pedir, categorias, sobre, localização, Instagram, rodapé | `partials/_hero.html`, ... |

Regra importante de Django: comentário de **várias linhas** é `{% comment %}...{% endcomment %}`.
`{# ... #}` só funciona em **uma** linha — em várias, o texto aparece na página. Há um teste
(`TemplatesLimposTests`) que falha se isso acontecer.

Cores do dropdown do celular: `--nav-panel-*` no começo de `loja/static/css/style.css`.
Posts do Instagram: array `instagramPosts` em `loja/static/js/main.js`.

## Deploy no Render (a cada `git push`)

> O site atual no Render provavelmente é um **Static Site**. Django precisa de um **Web
> Service** (Python) com banco **PostgreSQL**. Crie um serviço novo apontando para o
> repositório e, quando estiver funcionando, troque o domínio.

1. Crie um banco **PostgreSQL** no Render e copie a *Internal Database URL*.
2. Web Service: **Build Command** `./build.sh` · **Start Command** `gunicorn gelajuice.wsgi:application`
3. Em **Environment**, cadastre as variáveis do `.env.example` (`DJANGO_SECRET_KEY`,
   `DJANGO_DEBUG=False`, `DATABASE_URL`, `SITE_URL`, ...).
4. `git push` — o `build.sh` instala, migra e cria os dados iniciais **sem sobrescrever** o
   que você editou no painel.

> ⚠️ O disco do Render é **efêmero**: SQLite e fotos enviadas pelo painel seriam apagados a
> cada deploy. O banco precisa ser PostgreSQL. As 15 fotos originais são reanexadas pelo
> `seed_gela`, mas **fotos novas enviadas pelo painel se perdem** a cada deploy até você
> adotar armazenamento permanente (Cloudinary/S3 ou disco persistente) — ver ROADMAP.

Gerar `DJANGO_SECRET_KEY`: `python -c "from django.core.management.utils import get_random_secret_key as g; print(g())"`

## Pagamento online (Mercado Pago)

Código pronto; falta só a sua conta/credenciais. Sem elas, o botão "Pagar com Pix/Cartão"
mostra uma mensagem e o cliente segue pelo WhatsApp (nada quebra). Passo a passo:
`MERCADOPAGO_ACCESS_TOKEN`, `MERCADOPAGO_PUBLIC_KEY` e `SITE_URL` no Render (comece pelas
credenciais de **TESTE**). O webhook (`/pagamentos/webhook/`) **consulta a API do Mercado Pago**
para confirmar o status antes de marcar o pedido — nunca confia só no aviso recebido. Tudo
fica em `pagamentos/services.py`; trocar de provedor mexe só nesse arquivo.

## Segurança e qualidade (o que já está feito)

- Preço e nome de cada item vêm **sempre do banco**; o navegador só diz "qual item" e
  "quantas unidades". CSRF ativo na API de pedidos. Item esgotado/inativo é recusado.
- Painel exige administrador em **toda** rota; ações de escrita só aceitam POST.
- `next` do login só aceita endereços do próprio site (sem redirecionamento aberto).
- **Webhook do Mercado Pago:** além de consultar a API do Mercado Pago (nunca confia só no aviso),
  agora confere **valor e moeda** (pagamento de valor diferente fica "Valor divergente" e não confirma
  o pedido), só confirma pedido que ainda está pendente (aviso repetido não faz o pedido voltar
  etapas) e ignora referências estranhas.
- Gravação do pedido em **transação** (pedido + itens + total: tudo ou nada) e **idempotente**.
- Dados do catálogo entram na página via `json_script` (escapa `</script>` e afins).
- `SECRET_KEY`, `DEBUG` e hosts por variáveis de ambiente; HTTPS/cookies seguros em produção.
- HTMX (2.0.4) e Chart.js (4.4.7) servidos do próprio projeto, sem CDN.
- Totais de dinheiro sempre arredondados para centavos exatos (iguais em qualquer banco).
- Exportação para Excel protegida contra injeção de fórmula (texto que começa com `=` não vira fórmula).
- 304 testes automatizados (acesso, HTMX, preço, ordenação, upload, combos, API, menu,
  templates limpos, regras do caixa, relatório, Excel) + verificação em Chromium real (menu
  mobile, dropdown, carrinho, arrastar-e-soltar, painel, lançamentos, fechamento, gráfico).

## Limitações conhecidas

Ver a seção "Pendências e o que NÃO foi verificado" no [ROADMAP.md](ROADMAP.md).
