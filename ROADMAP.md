# Roteiro do projeto — o que está pronto e o que falta

Legenda: ✅ pronto · 🟡 parcial · ⬜ falta · Tamanho: **P** (pequeno), **M** (médio), **G** (grande)

## Etapa 1 — Fundação ✅

- ✅ Home e Cardápio em páginas separadas; cardápio com busca, filtros e `?categoria=`
- ✅ Menu novo: dropdown no computador (com miniaturas das suas fotos), gaveta em tela
  cheia + barra inferior no celular, cabeçalho que fica sólido ao rolar
- ✅ **Correção do bug do menu mobile** (ver "Histórico" abaixo)
- ✅ Painel próprio: cardápio (esgotar, ocultar, destacar, preço inline, ordem por arrastar
  ou ↑↓, formulário com pré-visualização, fotos extras), combos, visão geral, pedidos
- ✅ "Esgotado" no site, validado também no servidor (carrinho antigo não fura)
- ✅ Combos no banco (entram no carrinho e no pedido)
- ✅ Modal de detalhes do produto (galeria + descrição)
- ✅ Fotos otimizadas automaticamente no upload
- ✅ Pagamento Mercado Pago pronto para ligar (falta conta/credenciais)
- ✅ Testes automatizados + verificação em Chromium real

## Etapa 1.5 — Acabamentos que ficaram de fora (cada um é **P**)

- ⬜ **"Aberto agora / Fechado"** na home. Hoje os horários são texto livre ("06:00 às 18:00");
  precisa de um modelo de horário por dia da semana (e confirmar: segunda é fechado?)
- ⬜ **Contraste dos botões laranja:** texto branco sobre `#FE9E13` dá ~2,1:1 (o mínimo é 4,5:1);
  trocar para texto roxo (~7:1)
- ⬜ **Logo com fundo transparente** (o cabeçalho usa a imagem completa em 140×40px)
- ⬜ **Foto do Instagram:** `loja/static/img/instagram/profile.webp` é um recorte da logo;
  trocar pela foto real do perfil
- ⬜ **Textos reais:** descrições detalhadas dos produtos (no painel) e o "Sobre" — só você
  sabe os ingredientes e a história; não inventei nada disso
- ⬜ Confirmar os preços dos 3 combos (vieram do site antigo, que dizia "valores demonstrativos")
- ⬜ Páginas 404/500 com a marca, favicon e imagem de compartilhamento (Open Graph)

## Etapa 2 — Controle da loja: vendas e gastos ✅ (esta entrega)

- ✅ Caixa do dia: lançar venda e gasto em poucos toques (celular em primeiro lugar)
- ✅ Pedido do site concluído gera a venda automaticamente (sem lançar duas vezes)
- ✅ Gastos: compra de material, perda (com motivo), fixa e outras; foto da nota
- ✅ Fechamento de caixa com conferência do dinheiro (sobrou / faltou / bate)
- ✅ Relatório do mês com gráfico, comparação com o mesmo trecho do mês passado, ticket
  médio, melhor dia e quebras por forma de pagamento, origem, categoria e motivo de perda
- ✅ Listas de vendas e gastos por mês, com filtros, busca e paginação
- ✅ Exportar o mês para Excel
- ✅ Testes automatizados + verificação em Chromium real (celular e computador)

**Decisões que tomei por você — confirme ou me diga para mudar:**
- Venda de balcão/WhatsApp por **valor total** (itens por venda ficam para a Etapa 4)
- Formas: dinheiro, Pix, débito, crédito, online (site) e "a definir"; **sem taxa de cartão**
  (vale o valor bruto lançado)
- Pedido do site concluído entra como **"A definir"** (o sistema não sabe como o cliente
  pagou no WhatsApp); você acerta depois com um toque
- **Perda é indicador**, não entra no resultado (evita contar o mesmo dinheiro duas vezes)
- Não aceita data futura; venda que veio de pedido não pode ser apagada aqui (cancele o pedido)
- Todo administrador vê todo o financeiro (perfil de funcionário que não vê lucro: Etapa 4)

## Etapa 3 — Pedidos online completos ✅ (esta entrega) — exceto o que depende de você

- ✅ **Checkout pede nome, WhatsApp, retirada/entrega (com endereço) e observações**; dados lembrados
- ✅ **Página de acompanhamento** do pedido para o cliente, com atualização automática
- ✅ **Quadro de pedidos** por etapa, com ações, cancelamento e proteção contra clique em tela velha
- ✅ **Aviso de pedido novo** (som, tela, título da aba, selo no menu)
- ✅ **Comanda** para imprimir e botão **"responder no WhatsApp"** com mensagem pronta por etapa
- ✅ **Webhook do Mercado Pago endurecido** (confere valor, não regride pedido, não quebra com dado estranho)
- ✅ Pedido idempotente e em transação; venda gerada ao concluir

**Falta nesta etapa (depende de você ou de decisão):**
- ⬜ **Ligar o Pix/cartão de verdade:** criar a conta Mercado Pago, colocar as credenciais no Render e
  testar no ambiente de teste deles. O código está pronto e testado só com o serviço simulado.
- ⬜ **Taxa de entrega por bairro** e horário de corte — preciso saber **se vocês fazem entrega** e como cobram
- ⬜ **Aviso com o painel fechado** (notificação no celular do dono / WhatsApp automático): exige
  notificação push (PWA) ou a API oficial do WhatsApp Business — Etapa 4
- ⬜ Limite de pedidos por IP e proteção contra robôs na gravação do pedido (rota pública) — Produção
- ⬜ Pedido pago online e depois **cancelado** pelo dono não gera estorno sozinho (o pagamento fica
  registrado como aprovado; o estorno é feito no Mercado Pago)

## Etapa 4 — Evolução ⬜ **G**

- ⬜ Estoque de insumos e ficha técnica (custo e margem por produto; perda valorada)
- ⬜ Relatórios em PDF; perfil de funcionário (só lança, não vê lucro); painel instalável no
  celular (PWA); verificação em duas etapas no admin

## Produção — antes de divulgar o site (**M**, pode andar em paralelo)

- ⬜ Web Service + **PostgreSQL** no Render (Django não roda em "Static Site")
- ⬜ **Fotos permanentes** (Cloudinary/S3 ou disco persistente) — hoje, fotos novas enviadas
  pelo painel se perdem a cada deploy
- ⬜ **Backup do banco** com exportação periódica (**obrigatório antes de usar o controle da
  loja de verdade**: são dados financeiros — a exportação para Excel já ajuda como cópia
  mensal). Confira as regras do plano gratuito de banco do Render
- ⬜ Domínio próprio + HTTPS; monitoramento de erros (Sentry); Analytics/Meta Pixel
- ⬜ Limitar tentativas de login (django-axes)

## Pendências e o que NÃO foi verificado

- **Todos os testes rodaram em SQLite.** As contas de dinheiro foram escritas para dar o mesmo
  resultado em PostgreSQL (totais arredondados para centavos), mas **não foram executadas em
  PostgreSQL**. Faça uma conferência manual de alguns dias quando o banco de produção estiver no ar.
- Testei em **Chromium** (celular e computador emulados). **Não** testei em Safari/iPhone,
  nem Firefox. O cabeçalho sólido com menu aberto usa `:has()` (Chrome 105+, Safari 15.4+,
  Firefox 121+); em navegador mais antigo o menu continua funcionando, só sem esse fundo.
- **Deploy no Render:** não executado por mim.
- **Embed do Instagram** e **Google Fonts:** dependem de internet; estavam bloqueados na minha
  rede de teste, então as fontes dos meus screenshots não são as finais.
- **Mercado Pago:** lógica testada com o SDK simulado; nunca com credenciais reais.
- **Aviso de pedido novo** depende da aba do quadro aberta; navegadores reduzem a frequência de abas
  escondidas há muito tempo. Testei com a aba visível e com som simulado (não ouvi o som de verdade).
- Arrastar-e-soltar funciona no computador; no celular use ↑ ↓ (limitação do navegador).
- Excluir um produto não apaga o arquivo da foto do disco.

## Histórico: o bug do menu mobile

Sintoma: no celular, o menu abria como uma caixa branca minúscula e os links vazavam por cima
da página. Causa (reproduzida em Chromium real com o CSS publicado): o `<header>` tinha
`backdrop-filter`; em Chrome/Safari isso transforma o header no "bloco de referência" dos
elementos `position: fixed` dentro dele, e o painel do menu (`height: calc(100% - 76px)`)
passava a medir 48px. Correção: o desfoque foi para um `::before`, e o painel usa
`top`/`bottom` em vez de altura em porcentagem. Há um comentário no CSS avisando para não
recolocar `backdrop-filter` no `.header`.
