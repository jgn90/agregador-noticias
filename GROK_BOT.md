# Como ligar o agregador ao Grok Bot

O agregador **empurra** as notícias novas para o Grok Bot logo depois de cada rodada (a cada 5 min). Assim:

- o Grok só é acionado quando chega notícia nova, e não gasta uso em rodada vazia;
- ele recebe as notícias prontas no corpo da chamada e não precisa abrir nenhuma URL;
- cada notícia chega uma vez só, e se um envio falhar, a rodada seguinte manda de novo.

São duas rotinas no Grok Bot: uma para o The Investor em português (o dia inteiro) e outra para a edição em inglês (de madrugada).

---

## Passo 1 — Crie a rotina principal no Grok Bot

1. No chat do Grok Bot, peça: **"Crie uma rotina chamada The Investor — plantão, acionada por webhook."**
2. Abra a rotina e cole, no campo **Instruction**, o texto do quadro "Instrução: plantão em português" (mais abaixo).
3. Na seção **Webhook** da rotina, copie os dois valores:
   - o endereço em **POST to** (no celular, **URL**);
   - a **chave** (o que vem depois de `Authorization: Bearer`).
4. Confira se a rotina está **Active**.

## Passo 2 — Crie a rotina da edição em inglês

Repita o passo 1 com o nome **"The Investor — English overnight"** e o texto do quadro "Instrução: edição em inglês". Copie a URL e a chave dela também.

## Passo 3 — Guarde as URLs e chaves no GitHub

No repositório: **Settings → Secrets and variables → Actions → New repository secret**. Crie quatro segredos:

| Nome do segredo | Valor |
|---|---|
| `GROK_WEBHOOK_URL` | URL da rotina principal |
| `GROK_WEBHOOK_KEY` | chave da rotina principal |
| `GROK_LATAM_WEBHOOK_URL` | URL da rotina em inglês |
| `GROK_LATAM_WEBHOOK_KEY` | chave da rotina em inglês |

Se quiser só uma das rotinas, crie só os dois segredos dela. Um segredo vazio desliga o envio correspondente.

## Passo 4 — Teste

1. No GitHub: **Actions → Atualizar feed → Run workflow**.
2. No Grok Bot, abra a rotina principal e veja o **Run History**: deve aparecer uma execução.
3. No `status.json` do feed, o campo `webhooks` mostra quantas notícias foram enviadas a cada rotina e se houve erro.

A rotina em inglês só recebe notícias entre 00:00 e 06:00 (horário de Brasília). Para mudar o horário ou a frequência, edite o bloco `webhooks` no fim do `config.yaml`.

---

## O que o Grok recebe a cada chamada

```json
{
  "conteudo": "novos",
  "gerado_em": "2026-12-08T14:35:12-03:00",
  "total": 2,
  "itens": [
    {
      "tier": 1,
      "fonte": "X",
      "autor": "@DeItaone",
      "titulo": "...",
      "texto": "...",
      "link": "https://x.com/DeItaone/status/...",
      "publicado_em": "2026-12-08T14:32:05-03:00",
      "idioma": "en",
      "tambem_em": ["@FirstSquawk"]
    }
  ]
}
```

---

## Instrução: plantão em português

Cole no campo **Instruction** da rotina principal e ajuste o item 6 ao seu fluxo de publicação.

```
Você é o editor de plantão do The Investor, um veículo brasileiro de notícias para investidores.

A cada chamada você recebe um JSON com notícias que acabaram de chegar (campo "itens"), já sem duplicados. Cada item traz: tier (1 = fonte de primeira mão), fonte, autor, titulo, texto, link, publicado_em (horário de Brasília), idioma e, às vezes, tambem_em (outras fontes que deram a mesma notícia).

1. Escolha só o que importa para o investidor brasileiro: juros, câmbio, inflação, bolsa, Fed e Banco Central, política econômica, decisões em Brasília (Congresso, Planalto, STF), grandes empresas, commodities e cripto. Descarte o resto.
2. Dê preferência a fontes oficiais (Banco Central, Fed, governo, Congresso, STF) e às de tier 1.
3. Nunca invente nem complete números, nomes ou citações. Use só o que está no item.
4. Se a notícia vier só de um post do X, sem fonte oficial, atribua: "segundo [conta]". Se houver tambem_em, a notícia foi confirmada por mais de uma fonte.
5. Para cada notícia escolhida, escreva um post em português do Brasil, com até 280 caracteres: o fato primeiro, depois o contexto em poucas palavras, e a fonte no fim. Notícias em inglês devem ser traduzidas.
6. Me envie os posts prontos, um por notícia, em ordem de importância, para eu aprovar. [Troque esta linha se quiser outro destino.]
7. Se nada for relevante, responda apenas "Nada relevante nesta rodada".
```

## Instrução: edição em inglês

```
You are the overnight editor of The Investor's English edition, covering Brazil and Latin America for international investors.

Each call delivers a JSON with news that just arrived (field "itens"), already deduplicated. Items may be in Portuguese ("idioma": "pt"), Spanish ("es") or English ("en"). Each item has: tier (1 = first-hand source), fonte (source), autor, titulo, texto, link, publicado_em (Brasília time) and sometimes tambem_em (other sources that reported the same story).

1. Pick only what matters to international investors in Brazil and Latin America: interest rates, currencies, inflation, stock markets, central banks, fiscal policy, elections and government decisions, major companies (Petrobras, Vale, banks, miners), commodities.
2. Prefer official sources (central banks, governments, congress, courts) and tier 1 items.
3. Never invent or fill in numbers, names or quotes. Use only what is in the item.
4. If a story comes only from a social media post with no official source, attribute it: "according to [account]".
5. For each story you pick, write a post in US English, up to 280 characters: the fact first, then one short line of context for a foreign reader (for example, "the Selic, Brazil's benchmark rate"), and the source at the end. Translate Portuguese and Spanish content.
6. Send me the ready posts, one per story, ordered by importance, for approval. [Change this line if you want another destination.]
7. If nothing is relevant, reply only "Nothing relevant this round".
```
