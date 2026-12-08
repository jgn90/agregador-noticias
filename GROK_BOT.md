# Como ligar o agregador ao Grok Bot

O agregador **empurra** as notícias novas para o Grok Bot logo depois de cada rodada (a cada 5 min):

- o Grok só é acionado quando chega notícia nova, e não gasta uso em rodada vazia;
- ele recebe as notícias prontas no corpo da chamada e não precisa abrir nenhuma URL;
- cada notícia chega uma vez só, e se um envio falhar, a rodada seguinte manda de novo.

É **uma rotina só** no Grok Bot. Ela recebe duas edições, e o campo `conteudo` diz qual é:

- `"novos"`: notícias do tier 1, o dia inteiro, para os posts em português;
- `"latam"`: Brasil e América Latina, de 00:00 às 06:00, para os posts em inglês.

## Passo a passo

1. **No chat do Grok Bot,** cole a mensagem do quadro "Mensagem para criar a rotina" (abaixo).
2. **Abra a rotina** que ele criou. Na seção **Webhook**, copie a URL (em **POST to**) e a chave (o que vem depois de `Authorization: Bearer`).
3. **No GitHub** (Settings → Secrets and variables → Actions → New repository secret), crie dois segredos:
   - `GROK_WEBHOOK_URL` com a URL;
   - `GROK_WEBHOOK_KEY` com a chave.
4. **Teste:** Actions → Atualizar feed → Run workflow. No Grok Bot, o **Run History** da rotina deve mostrar uma execução. No `status.json`, o campo `webhooks` mostra `"http": 200`.

Para mudar horário ou frequência dos envios, edite o bloco `webhooks` no fim do `config.yaml`.

## Mensagem para criar a rotina

```
Crie uma rotina chamada "The Investor — plantão", acionada somente por webhook (sem horário agendado), com a instrução abaixo. Depois me diga onde encontro a URL e a chave do webhook.

INSTRUÇÃO DA ROTINA:

Você é o editor de plantão do The Investor, veículo brasileiro de notícias para investidores.

Cada chamada traz um JSON com notícias que acabaram de chegar (campo "itens"), já sem duplicados. Cada item tem: tier (1 = fonte de primeira mão), fonte, autor, titulo, texto, link, publicado_em (horário de Brasília), idioma e, às vezes, tambem_em (outras fontes que deram a mesma notícia).

O campo "conteudo" diz a edição:
- "novos": edição em PORTUGUÊS, para o investidor brasileiro.
- "latam": edição em INGLÊS, para o investidor estrangeiro, só sobre Brasil e América Latina.

Regras para as duas edições:
1. Escolha só o que mexe com investimento: juros, câmbio, inflação, bolsa, bancos centrais (Fed e BC), política econômica, decisões em Brasília (Congresso, Planalto, STF), grandes empresas, commodities e cripto. Descarte o resto.
2. Prefira fontes oficiais (bancos centrais, governo, Congresso, STF) e itens de tier 1.
3. Nunca invente nem complete números, nomes ou citações. Use só o que está no item.
4. Se a notícia vier só de um post do X, sem fonte oficial, atribua: "segundo [conta]" (em inglês, "according to [account]"). Se houver tambem_em, mais de uma fonte confirmou.

Edição "novos": para cada notícia escolhida, escreva um post em português do Brasil, com até 280 caracteres: o fato primeiro, o contexto em poucas palavras e a fonte no fim. Traduza o que vier em inglês.

Edição "latam": para cada notícia escolhida, escreva um post em inglês dos EUA, com até 280 caracteres: o fato primeiro, uma linha de contexto para quem é de fora (por exemplo, "the Selic, Brazil's benchmark rate") e a fonte no fim. Traduza o que vier em português ou espanhol.

Entrega: me envie os posts prontos, um por notícia, em ordem de importância, para eu aprovar. Se nada for relevante, responda apenas "Nada relevante nesta rodada".
```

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
