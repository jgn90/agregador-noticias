# Agregador de Notícias — feed único para robô de IA

Monitor de notícias do **The Investor**. Junta **8 contas do X**, **48 sites e fontes oficiais** (RSS, com reserva no Google Notícias) e **30 buscas do Google Notícias** em **um feed só**, cobrindo mercado, macro, cripto, **política brasileira** e **Brasil/América Latina em inglês**,, sem duplicados, do mais novo para o mais antigo, com as **últimas 48 h**. Cada item vem marcado como **tier 1** (fonte de primeira mão) ou **tier 2** (contexto). Roda sozinho a cada 5 min no GitHub Actions e publica no GitHub Pages — **hospedagem grátis**. O único custo é a leitura do X (≈ US$ 4–6/mês com as contas do tier 1).

## Arquivos publicados

Troque `SEU_USUARIO` e `NOME_DO_REPO` pelos seus (ex.: `https://joao.github.io/agregador-noticias/feed.json`):

| Arquivo | Conteúdo |
|---|---|
| `https://SEU_USUARIO.github.io/NOME_DO_REPO/feed.json` | últimas 48 h, JSON |
| `https://SEU_USUARIO.github.io/NOME_DO_REPO/feed.xml` | últimas 48 h, RSS 2.0 |
| `https://SEU_USUARIO.github.io/NOME_DO_REPO/novos.json` | só o tier 1 que entrou na última rodada (**o que a IA deve ler**: poucos itens, custo baixo) |
| `https://SEU_USUARIO.github.io/NOME_DO_REPO/tier1.json` | só tier 1, últimas 2 h, JSON |
| `https://SEU_USUARIO.github.io/NOME_DO_REPO/tier1.xml` | só tier 1, últimas 2 h, RSS |
| `https://SEU_USUARIO.github.io/NOME_DO_REPO/ultimas-2h.json` | tiers 1 e 2, últimas 2 h, JSON |
| `https://SEU_USUARIO.github.io/NOME_DO_REPO/ultimas-2h.xml` | últimas 2 h, RSS |
| `https://SEU_USUARIO.github.io/NOME_DO_REPO/latam-novos.json` | edição Brasil e América Latina: só o que entrou na última rodada (para a edição em inglês) |
| `https://SEU_USUARIO.github.io/NOME_DO_REPO/latam.json` / `latam.xml` | edição Brasil e América Latina, últimas 2 h |
| `https://SEU_USUARIO.github.io/NOME_DO_REPO/status.json` | saúde de cada fonte, custo do X e envios ao Grok Bot |

**Atenção à velocidade:** o GitHub Pages guarda os arquivos em cache por até 10 min, o que atrasa a notícia. Para o robô pegar a versão mais nova assim que ela é gerada, leia pela API do GitHub, que não usa esse cache:

```
GET https://api.github.com/repos/SEU_USUARIO/NOME_DO_REPO/contents/tier1.json?ref=dados
Accept: application/vnd.github.raw+json
```

Sem login, a API aceita 60 leituras por hora do mesmo IP, o suficiente para ler a cada 5 min.

### Formato de cada item (JSON)

```jsonc
{
  "id": "x:1865432109876543210",
  "tier": 1,                         // 1 = primeira mão, 2 = contexto
  "tipo": "x",                       // x | rss | google_noticias
  "idioma": "en",                    // pt | en | es: o que a IA precisa traduzir
  "regiao": "brasil",                // brasil | latam (quando a fonte tem região)
  "fonte": "X",                      // ou "InfoMoney", "Reuters", ...
  "autor": "@DeItaone",              // conta do X, autor da matéria ou editora
  "autor_nome": "Walter Bloomberg",
  "titulo": "*FED'S WALLER SAYS ...",
  "texto": "texto completo do post ou resumo da matéria",
  "link": "https://x.com/DeItaone/status/1865432109876543210",
  "imagem": "https://pbs.twimg.com/media/....jpg",
  "publicado_em": "2026-12-08T13:55:00-03:00",   // horário de Brasília
  "publicado_ts": 1796748900,
  "visto_em": "2026-12-08T14:03:12-03:00",       // quando entrou no feed
  "visto_ts": 1796749392,
  "via": "Google Notícias (site:reuters.com)",   // só quando veio do Google
  "tambem_em": [ { "fonte": "X", "autor": "@FirstSquawk", "link": "..." } ]  // duplicados removidos
}
```

### Como o robô lê só o que é novo (sem gastar à toa com a IA)

O custo da IA cresce com o tamanho do que ela lê. Se ela ler o arquivo das últimas 2 h a cada 5 min, vai reler as mesmas notícias o dia inteiro. Por isso existe o `novos.json`: ele tem **só o tier 1 que entrou na última rodada**, normalmente poucos itens.

1. A cada 5 min, a IA lê o `novos.json`.
2. Se `total` for 0, não há nada a fazer, e a rodada sai de graça.
3. Se o campo `gerado_ts` for igual ao da leitura anterior, o arquivo ainda não mudou (o GitHub atrasou): também não faz nada.
4. Se `execucao_anterior_ts` for diferente do `gerado_ts` que ela leu da última vez, alguma rodada passou sem ser lida. Nesse caso, leia o `tier1.json` e use só os itens com `visto_ts` maior que o último processado.

Com um script no meio (em vez de a IA ler a URL direto), dá para fazer ainda melhor: o script lê o `tier1.json`, guarda o maior `visto_ts` já processado e chama a IA só quando houver item novo.

A edição em inglês funciona igual, com `latam-novos.json` e `latam.json`.

## Edição em inglês: Brasil e América Latina

O arquivo `latam.json` (e o `latam-novos.json`) junta tudo o que interessa ao público que lê em inglês:

- **Todas as fontes brasileiras do feed** (marcadas com `regiao: brasil`): mercado, BC, governo, Congresso, STF e política. Vêm em português, com `"idioma": "pt"`, para a IA traduzir. As fontes brasileiras costumam dar a notícia antes das estrangeiras.
- **Fontes que já escrevem em inglês ou espanhol sobre a região:** Agência Brasil (versão em inglês), The Rio Times, MercoPress, Reuters Américas, Buenos Aires Times e Bloomberg Línea (espanhol).
- **Qualquer item de outra fonte que cite o Brasil ou a América Latina:** por exemplo, um post da @DeItaone com "BRAZIL'S CENTRAL BANK..." ou uma matéria da CNBC sobre o México. A lista de palavras fica em `edicoes → palavras` no `config.yaml`.
- **Seis buscas em inglês no Google Notícias:** Brazil economy, Brazil politics, Brazilian real, Latin America markets, Argentina economy e Mexico economy.

O agregador gera esses arquivos o dia inteiro. Quem decide o horário é o seu robô: ele pode ler o `latam-novos.json` só de madrugada, por exemplo.

Para criar outra edição (outro país, outro tema), copie o bloco `latam` em `edicoes`, troque o nome, as regiões e as palavras.

---

## Passo a passo para colocar no ar (≈ 15 min)

### 1. Crie a chave do twitterapi.io (leitura do X)
1. Acesse **https://twitterapi.io**, crie a conta e faça uma recarga pequena (o valor mínimo que o site aceitar; US$ 10 deve durar 2 meses ou mais com as contas do tier 1).
2. No painel, copie a **API Key**.

(Se preferir o rss.app, siga a seção "Usar o rss.app no lugar do twitterapi.io" e pule o passo 3.)

### 2. Crie o repositório no GitHub
1. Em **https://github.com/new**, crie um repositório **público** (ex.: `agregador-noticias`). Precisa ser público: assim o GitHub Actions e o Pages são grátis e ilimitados.
2. Envie os arquivos deste pacote mantendo as pastas:
   ```
   config.yaml
   requirements.txt
   README.md
   agregador/   (pasta com o código)
   tests/
   .github/workflows/atualizar-feed.yml
   ```
   - **Pelo site:** "Add file → Upload files" e arraste o conteúdo da pasta descompactada.
     A pasta `.github` começa com ponto e pode ficar oculta no Mac/Windows. Se ela não subir, use
     "Add file → Create new file", digite o nome `.github/workflows/atualizar-feed.yml` e cole o conteúdo do arquivo.
   - **Pelo terminal:** `git init && git add . && git commit -m "agregador" && git branch -M main && git remote add origin https://github.com/SEU_USUARIO/NOME_DO_REPO.git && git push -u origin main`

### 3. Guarde a chave como segredo
**Settings → Secrets and variables → Actions → New repository secret**
- Nome: `TWITTERAPI_IO_KEY`
- Valor: a API Key do passo 1

(O segredo não aparece no código nem nos logs, mesmo com o repositório público.)

### 4. Ligue o GitHub Pages
**Settings → Pages → Build and deployment → Source: "GitHub Actions"**.

### 5. Rode a primeira vez
**Actions → "Atualizar feed" → Run workflow**. Se o GitHub pedir para habilitar o Actions, clique para habilitar.
Em 1–2 min a execução fica verde. A partir daí ela roda sozinha a cada 5 min.

### 6. Confira
Abra `https://SEU_USUARIO.github.io/NOME_DO_REPO/` (página com os links) e o `status.json`.
No `status.json`, o campo `fontes_com_erro` lista o que falhou e por quê. Fontes com `"via_google_noticias": true` estão sendo lidas pelo Google Notícias porque o RSS delas bloqueou ou caiu. Nada precisa ser feito.

### 7. Ligue o Grok Bot (opcional)
O agregador pode **mandar as notícias novas direto para o Grok Bot** depois de cada rodada, só quando houver novidade. O passo a passo e a mensagem pronta para criar a rotina (português e inglês numa rotina só) estão em **`GROK_BOT.md`**.

---

## Adicionar ou remover fontes — só no `config.yaml`

Edite o `config.yaml` direto no GitHub (ícone de lápis) e salve com "Commit changes". O feed é gerado de novo na mesma hora.

**Conta do X:** acrescente ou apague uma linha em `x → contas` (sem o @):
```yaml
  contas:
    - DeItaone
    - NovaConta
```

**Site com RSS** (`tier: 1` para marcar como primeira mão; sem a linha, é tier 2; `filtro` opcional para pegar só uma parte do site):
```yaml
  - nome: Brazil Journal
    tier: 1
    rss: https://braziljournal.com/feed/
    dominio: braziljournal.com        # reserva no Google Notícias se o RSS falhar
```

**Site sem RSS** (vai direto no Google Notícias):
```yaml
  - nome: Bloomberg
    dominio: bloomberg.com
    idioma: en
```

**Tema do Google Notícias:**
```yaml
    - { pt: "Selic", en: "" }     # deixe vazio o idioma que não quiser
```

Para remover qualquer coisa, apague o bloco ou a linha. Outros ajustes no topo do arquivo: janela de 48 h, arquivo de 2 h, rigor da deduplicação (`similaridade_titulo`) teto de gasto do X (`limite_custo_mensal_usd`, padrão US$ 15: passou disso, a leitura do X pausa até o mês seguinte) e `incluir_tier2` (`false` deixa o feed só com o tier 1).

---

## Leitura do X: opções e custos (pesquisado em dez/2026)

Os valores abaixo foram calculados para a lista original de 37 contas (1.500 a 3.500 posts/dia, sem respostas nem reposts). Com as **8 contas do tier 1**, o volume cai para algo como 600 a 950 posts/dia, quase tudo da @DeItaone, da @FirstSquawk e do @zerohedge, e o twitterapi.io fica em **≈ US$ 4–6/mês**. O `status.json` mostra o volume e o custo reais, conta por conta.

| Opção | Preço | Custo/mês estimado (37 contas) | Funciona a cada 5–10 min? |
|---|---|---|---|
| **twitterapi.io** (implementado) | US$ 0,15 / 1.000 posts; mínimo US$ 0,00015 por chamada | **US$ 8–17** | Sim |
| GetXAPI | US$ 0,001 por chamada (até ~20 posts) | US$ 10–15 | Sim (cobra por chamada, inclusive as vazias) |
| API oficial do X (pague por uso) | US$ 0,005 por post lido | **US$ 225–525** | Sim (opção `x_oficial`) |
| rss.app (implementado como alternativa) | Developer: US$ 16,64/mês no anual ou ~US$ 19,99 no mensal; 100 feeds | **US$ 16,64–19,99 fixo** | Quase: cada feed atualiza a cada 15 min |
| Nitter / xcancel | grátis | — | **Não**: xcancel suspenso em 27/10/2026, nitter.net fora do ar |
| RSSHub | grátis (software) | servidor próprio | Instável: precisa do cookie de uma conta do X, que pode ser bloqueada |
| Listas do X | — | — | Não reduzem custo: as APIs cobram por post lido. No twitterapi.io, ler lista é **mais caro**, porque cada chamada devolve 20 posts mesmo sem nenhum novo |

**Por que fica barato:** em vez de consultar conta por conta, o robô junta as contas em poucas buscas (as 8 do tier 1 cabem em **1 busca**) (`(from:a OR from:b ...) since_time:...`). Assim, cada execução faz 1 ou 2 chamadas e só paga pelos posts publicados desde a anterior. Por isso, rodar a cada 5 min em vez de 10 praticamente não muda o custo.

**Risco a conhecer:** o twitterapi.io (e o GetXAPI) **não é oficial**. Ele lê o X por conta própria, o que contraria os termos do X e pode parar de funcionar, como aconteceu com o xcancel. Se isso acontecer, troque uma linha no `config.yaml`:
```yaml
x:
  provedor: x_oficial      # e crie o segredo X_BEARER_TOKEN (console.x.com)
```
Com a API oficial, o custo sobe ~30x. Nesse caso, ajuste `limite_custo_mensal_usd` ou corte as contas mais barulhentas. Para desligar o X: `provedor: desligado`.

### Usar o rss.app no lugar do twitterapi.io

Vale a pena só se você fizer questão de **preço fixo** e não quiser depender de uma API não oficial na sua conta. Com as 8 contas do tier 1, sai bem mais caro (US$ 16,64+ contra ~US$ 4–6 do twitterapi.io), e os posts chegam com até 15 min de atraso, o que pesa contra dar a notícia em primeira mão.

1. Assine o plano **Developer** do rss.app. O Basic não serve: tem só 15 feeds e atualiza a cada 60 min.
2. Para cada conta, crie um feed colando `https://x.com/CONTA` no gerador de feeds do X e copie o link do feed (termina em `.xml`).
3. No `config.yaml`, cole cada link em `x → feeds_rss_app` e troque `provedor: twitterapi_io` por `provedor: rss_app`.
4. O segredo `TWITTERAPI_IO_KEY` deixa de ser necessário.

Os **sites não precisam do rss.app**: eles já têm RSS grátis, lido direto pelo agregador. Também não dá para usar só o rss.app e dispensar o GitHub: o feed que junta várias fontes (bundle) guarda no máximo 50 posts no plano Developer, sem as 48 h, sem remover duplicados e sem o arquivo de 2 h. Então o rss.app entra só como leitor das contas do X, e o agregador continua montando o feed único.

---

## Bom saber

- **Horário:** o GitHub não garante o minuto exato do agendamento; em horários de pico, uma execução pode atrasar ou ser pulada. Não se perde nada, porque a execução seguinte cobre a janela inteira desde a anterior.
- **Agendamento sempre ligado:** o GitHub desliga agendamentos de repositórios sem atividade por 60 dias. O workflow reativa o próprio agendamento a cada execução.
- **Links do Google Notícias** apontam para `news.google.com/...`, que redireciona para a matéria. A Reuters não tem RSS público, então vem sempre por esse caminho.
- **Deduplicação:** remove itens com o mesmo link e manchetes quase idênticas (≥ 90% iguais, com os mesmos números) de fontes diferentes, num intervalo de até 12 h. Fica a versão publicada primeiro; as outras aparecem em `tambem_em`. Posts parecidos da mesma conta do X são mantidos, como "CPI 0,3%" e "núcleo do CPI 0,2%".
- **Quais contas pesam no custo:** no `status.json`, em `fontes → X → posts_por_conta_no_mes`, cada conta aparece com o número de posts no mês e o custo estimado, da mais cara para a mais barata. Depois de 1 ou 2 dias já dá para ver quais vale cortar.
- **Primeira execução:** traz o X das últimas 2 h e os sites das últimas 48 h.
- **Testes locais (opcional):** `pip install -r requirements.txt pytest && python -m pytest -q` (não precisa de internet). Para gerar o feed na sua máquina sem gastar com o X: `python -m agregador --sem-x --saida public`.
