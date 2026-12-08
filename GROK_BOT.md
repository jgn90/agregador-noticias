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

Cada chamada traz, em JSON, as notícias que acabaram de chegar do agregador do The Investor (campo "itens"), já sem duplicados. Use essas notícias como fonte para o seu trabalho de sempre.

O campo "conteudo" diz a edição: "novos" é a edição em português; "latam" é a edição em inglês sobre Brasil e América Latina.

Cada item traz: tier (1 = primeira mão), fonte, autor, titulo, texto, link, publicado_em (horário de Brasília) e idioma.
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
