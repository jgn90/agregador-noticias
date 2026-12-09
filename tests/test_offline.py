"""Testes sem internet: simulam as fontes e conferem o feed gerado.

Rodar:  pip install pytest && python -m pytest -q
"""
import json
import time
from datetime import datetime, timezone
from email.utils import format_datetime
from urllib.parse import parse_qs, urlsplit

import feedparser
import pytest

import agregador.__main__ as app

T0 = int(datetime(2026, 12, 8, 17, 0, tzinfo=timezone.utc).timestamp())  # 14:00 em Brasília


def rfc(ts):
    return format_datetime(datetime.fromtimestamp(ts, timezone.utc))


def twdate(ts):
    return datetime.fromtimestamp(ts, timezone.utc).strftime("%a %b %d %H:%M:%S +0000 %Y")


def rss(titulo_canal, itens):
    corpo = "".join(
        f"<item><title>{t}</title><link>{l}</link><pubDate>{rfc(ts)}</pubDate>"
        f"<description>&lt;p&gt;{d}&lt;/p&gt;&lt;img src=\"https://img.exemplo/{i}.jpg\"&gt;</description></item>"
        for i, (t, l, ts, d) in enumerate(itens)
    )
    return (f'<?xml version="1.0"?><rss version="2.0"><channel><title>{titulo_canal}</title>'
            f"<link>https://x</link><description>d</description>{corpo}</channel></rss>").encode()


def google(itens):
    corpo = "".join(
        f'<item><title>{t} - {ed}</title><link>https://news.google.com/rss/articles/{g}?oc=5</link>'
        f'<guid isPermaLink="false">{g}</guid><pubDate>{rfc(ts)}</pubDate>'
        f'<source url="https://{ed.lower()}.com">{ed}</source></item>'
        for t, ed, g, ts in itens
    )
    return (f'<?xml version="1.0"?><rss version="2.0"><channel><title>Google</title>{corpo}'
            f"</channel></rss>").encode()


class Resp:
    def __init__(self, status=200, content=b"", payload=None):
        self.status_code, self.content, self._payload = status, content, payload
        self.text = content.decode("utf-8", "ignore") if content else json.dumps(payload or {})

    def json(self):
        return self._payload


class SessaoFalsa:
    """Responde cada URL com o conteúdo do 'mundo' atual do teste."""

    def __init__(self, mundo):
        self.mundo = mundo
        self.chamadas = []

    def post(self, url, json=None, headers=None, timeout=None):
        self.mundo.setdefault("posts", []).append({"url": url, "json": json, "headers": headers})
        return Resp(self.mundo.get("status_webhook", 200), b"ok")

    def get(self, url, params=None, headers=None, timeout=None):
        self.chamadas.append((url, params))
        if "twitterapi.io" in url:
            return self.mundo["x"](params)
        if "news.google.com" in url:
            q = parse_qs(urlsplit(url).query)["q"][0]
            for chave, conteudo in self.mundo["google"].items():
                if chave in q:
                    return Resp(200, conteudo)
            return Resp(200, google([]))
        for chave, resp in self.mundo["sites"].items():
            if chave in url:
                return resp
        return Resp(404, b"nada")


CONFIG = """
geral:
  titulo_feed: Teste
  manter_horas: 48
  recentes_horas: 2
  similaridade_titulo: 90
x:
  provedor: twitterapi_io
  contas: [DeItaone, FirstSquawk]
  limite_custo_mensal_usd: 25
sites:
  - nome: InfoMoney
    tier: 1
    regiao: brasil
    rss: https://www.infomoney.com.br/feed/
    dominio: infomoney.com.br
  - nome: Valor Econômico
    rss: https://valor.globo.com/rss/valor/
    dominio: valor.globo.com
  - nome: Reuters
    dominio: reuters.com
    idioma: en
google_noticias:
  janela: 1d
  buscas:
    - { pt: "dólar", en: "dollar" }
edicoes:
  - nome: latam
    tiers: [1, 2]
    regioes: [brasil]
    palavras: [brazil, "latin america"]
"""


def tweets_payload(tweets, since):
    lista = [t for t in tweets if t["ts"] >= since]
    return {
        "tweets": [{
            "type": "tweet", "id": t["id"], "url": f"https://x.com/{t['u']}/status/{t['id']}",
            "text": t["text"], "createdAt": twdate(t["ts"]), "isReply": False, "isRetweet": False,
            "author": {"userName": t["u"], "name": t["u"].upper()},
            "entities": {"urls": []},
            "extendedEntities": {"media": [{"media_url_https": f"https://pbs.twimg.com/{t['id']}.jpg",
                                            "type": "photo"}]} if t.get("img") else {},
        } for t in lista],
        "has_next_page": False, "next_cursor": "",
    }


@pytest.fixture
def ambiente(tmp_path, monkeypatch):
    cfg = tmp_path / "config.yaml"
    cfg.write_text(CONFIG, encoding="utf-8")
    saida = tmp_path / "public"
    monkeypatch.setenv("TWITTERAPI_IO_KEY", "chave-teste")
    monkeypatch.setenv("GITHUB_REPOSITORY", "Fulano/agregador-noticias")
    relogio = {"agora": T0}
    monkeypatch.setattr(app, "agora_ts", lambda: relogio["agora"])
    tweets = []
    consultas_x = []

    def responder_x(params):
        consultas_x.append(params["query"])
        since = int(params["query"].split("since_time:")[1].split()[0])
        return Resp(200, payload=tweets_payload(tweets, since))

    mundo = {
        "x": responder_x,
        "sites": {
            "infomoney.com.br/feed": Resp(200, rss("InfoMoney", [
                ("Dólar fecha em alta de 1,2% com cenário fiscal", "https://www.infomoney.com.br/a1/?utm_source=rss",
                 T0 - 1800, "Moeda sobe"),
                ("Ibovespa recua puxado por Petrobras e Vale nesta terça-feira", "https://www.infomoney.com.br/a2/",
                 T0 - 3 * 3600, "Bolsa"),
                ("Notícia velha de 3 dias atrás sobre juros futuros", "https://www.infomoney.com.br/velha/",
                 T0 - 72 * 3600, "x"),
            ])),
            "valor.globo.com": Resp(403, b"bloqueado"),
        },
        "google": {
            "site:valor.globo.com": google([("Copom mantém Selic e sinaliza cautela com inflação de serviços",
                                             "Valor", "gv1", T0 - 600)]),
            "site:reuters.com": google([("Fed's Powell says rates to stay restrictive for some time ahead",
                                         "Reuters", "gr1", T0 - 900)]),
            "dólar": google([
                # mesma manchete do RSS da InfoMoney -> deve virar duplicado
                ("Dólar fecha em alta de 1,2% com cenário fiscal", "InfoMoney", "gd1", T0 - 1700),
                ("Dólar à vista sobe pelo terceiro dia seguido no Brasil hoje", "CNN Brasil", "gd2", T0 - 4000),
            ]),
        },
    }
    sessao = SessaoFalsa(mundo)
    monkeypatch.setattr(app, "nova_sessao", lambda: sessao)
    return {"cfg": str(cfg), "saida": str(saida), "relogio": relogio, "tweets": tweets,
            "consultas_x": consultas_x, "mundo": mundo, "sessao": sessao}


def ler(saida, nome):
    with open(f"{saida}/{nome}", encoding="utf-8") as f:
        return json.load(f)


def test_fluxo_completo(ambiente):
    a = ambiente
    a["tweets"] += [
        {"id": "101", "u": "DeItaone", "ts": T0 - 300, "img": True,
         "text": "*FED'S WALLER SAYS HE SUPPORTS ANOTHER RATE CUT IN DECEMBER MEETING"},
        {"id": "102", "u": "FirstSquawk", "ts": T0 - 290,
         "text": "FED'S WALLER SAYS HE SUPPORTS ANOTHER RATE CUT IN DECEMBER MEETING"},
        {"id": "103", "u": "FirstSquawk", "ts": T0 - 200, "text": "US CPI MOM ACTUAL 0.3% VS 0.2% ESTIMATE FOR NOVEMBER"},
        {"id": "104", "u": "FirstSquawk", "ts": T0 - 190, "text": "US CORE CPI MOM ACTUAL 0.2% VS 0.2% ESTIMATE FOR NOVEMBER"},
        {"id": "999", "u": "DeItaone", "ts": T0 - 5 * 3600, "text": "post antigo fora da janela da 1a execucao"},
    ]

    # ---------------- 1ª execução
    r1 = app.executar(a["cfg"], a["saida"])
    feed = ler(a["saida"], "feed.json")
    itens = feed["itens"]
    ids = [i["id"] for i in itens]

    assert len(ids) == len(set(ids)), "ids duplicados"
    assert [i["publicado_ts"] for i in itens] == sorted((i["publicado_ts"] for i in itens), reverse=True)
    assert all(i["publicado_em"].endswith("-03:00") for i in itens), "datas devem estar em Brasília"
    titulos = [i["titulo"] for i in itens]
    assert "Notícia velha de 3 dias atrás sobre juros futuros" not in titulos   # > 48 h
    assert "x:999" not in ids                                                    # fora da janela do X

    # X: Waller duplicado entre contas vira 1 item com "tambem_em"
    waller = [i for i in itens if "WALLER" in i["titulo"]]
    assert len(waller) == 1 and waller[0]["autor"] == "@DeItaone"
    assert waller[0]["tambem_em"][0]["autor"] == "@FirstSquawk"
    assert waller[0]["imagem"].startswith("https://pbs.twimg.com/")
    # números diferentes (CPI x núcleo) continuam separados
    assert {"x:103", "x:104"} <= set(ids)

    # RSS x Google Notícias: mesma manchete -> fica a do RSS (link original)
    dolar = [i for i in itens if i["titulo"].startswith("Dólar fecha em alta")]
    assert len(dolar) == 1 and dolar[0]["tipo"] == "rss" and dolar[0]["fonte"] == "InfoMoney"
    assert dolar[0]["imagem"] == "https://img.exemplo/0.jpg"
    assert dolar[0]["tambem_em"][0]["fonte"] == "InfoMoney"  # versão do Google anotada

    # Valor: RSS deu 403 -> caiu no Google Notícias site:valor.globo.com
    valor = [i for i in itens if i["fonte"] == "Valor Econômico"]
    assert valor and valor[0]["via"].startswith("Google Notícias (site:valor.globo.com")
    st = ler(a["saida"], "status.json")
    assert st["fontes"]["Valor Econômico"]["via_google_noticias"] is True
    assert st["fontes"]["Reuters"]["via_google_noticias"] is True

    # custo do X: 4 posts x 15 créditos = 60 créditos = US$ 0,0006
    assert st["fontes"]["X"]["custo_execucao_usd"] == pytest.approx(0.0006)
    ranking = st["fontes"]["X"]["posts_por_conta_no_mes"]
    assert ranking[0] == {"conta": "@FirstSquawk", "posts": 3, "custo_usd": 0.0}
    assert ranking[1]["conta"] == "@DeItaone" and ranking[1]["posts"] == 1
    assert "since_time:%d" % (T0 - 7200) in a["consultas_x"][0]
    assert "-filter:replies" in a["consultas_x"][0] and "-filter:retweets" in a["consultas_x"][0]

    # RSS válido e com o mesmo número de itens
    rss_feed = feedparser.parse(f"{a['saida']}/feed.xml")
    assert not rss_feed.bozo, rss_feed.get("bozo_exception")
    assert len(rss_feed.entries) == len(itens)
    assert rss_feed.feed.link == "https://fulano.github.io/agregador-noticias/"
    assert any(e.get("media_content") for e in rss_feed.entries)

    # arquivo das últimas 2 h só tem itens publicados nas últimas 2 h (1ª execução)
    rec = ler(a["saida"], "ultimas-2h.json")["itens"]
    assert rec and all(i["publicado_ts"] >= T0 - 7200 for i in rec)
    assert not feedparser.parse(f"{a['saida']}/ultimas-2h.xml").bozo

    # tier: X e InfoMoney são tier 1; Valor (sem tier) e buscas do Google são tier 2
    por_id = {i["id"]: i for i in itens}
    assert por_id["x:101"]["tier"] == 1 and dolar[0]["tier"] == 1
    assert valor[0]["tier"] == 2
    assert all(i["tier"] == 2 for i in itens if i.get("via", "").startswith("Google Notícias (pt-BR"))
    t1 = ler(a["saida"], "tier1.json")["itens"]
    assert t1 and all(i["tier"] == 1 for i in t1)
    assert {i["id"] for i in t1} == {i["id"] for i in rec if i["tier"] == 1}
    assert not feedparser.parse(f"{a['saida']}/tier1.xml").bozo

    # ---------------- 2ª execução, 10 min depois: 1 post novo
    a["relogio"]["agora"] = T0 + 600
    a["tweets"].append({"id": "105", "u": "DeItaone", "ts": T0 + 500, "text": "*BREAKING: OIL JUMPS 3% AFTER OPEC+ SURPRISE CUT"})
    r2 = app.executar(a["cfg"], a["saida"])
    assert r2["novos_nesta_execucao"] == 1, r2
    assert "since_time:%d" % (T0 - 60) in a["consultas_x"][-1]   # continua de onde parou
    # novos.json: só o que entrou nesta rodada
    assert [i["id"] for i in ler(a["saida"], "novos.json")["itens"]] == ["x:105"]
    assert ler(a["saida"], "novos.json")["execucao_anterior_ts"] == T0
    feed2 = ler(a["saida"], "feed.json")["itens"]
    assert feed2[0]["id"] == "x:105"
    assert len(feed2) == len(itens) + 1
    # itens já vistos mantêm o visto_ts antigo (robô não reprocessa)
    antigo = next(i for i in feed2 if i["id"] == "x:101")
    assert antigo["visto_ts"] == T0
    novo = next(i for i in feed2 if i["id"] == "x:105")
    assert novo["visto_ts"] == T0 + 600

    # ---------------- 49 h depois: tudo antigo sai do feed
    a["relogio"]["agora"] = T0 + 49 * 3600
    a["tweets"].clear()
    for resp in a["mundo"]["sites"].values():
        resp.status_code = 500
    a["mundo"]["google"].clear()
    r3 = app.executar(a["cfg"], a["saida"])
    assert r3["itens_no_feed"] == 0
    assert r1["itens_no_feed"] > 0


def test_limite_de_custo_pausa_o_x(ambiente):
    a = ambiente
    estado = {"x": {"mes": datetime.fromtimestamp(time.time(), timezone.utc).strftime("%Y-%m"),
                    "custo_mes_usd": 30}}
    import os
    os.makedirs(a["saida"], exist_ok=True)
    with open(f"{a['saida']}/estado.json", "w") as f:
        json.dump(estado, f)
    app.executar(a["cfg"], a["saida"])
    st = ler(a["saida"], "status.json")
    assert "pausado" in st["fontes"]["X"]["erros"][0]
    assert a["consultas_x"] == []


def test_grupos_respeitam_512_caracteres():
    from agregador.fontes_x import _busca, montar_grupos
    import yaml
    contas = yaml.safe_load(open("config.yaml", encoding="utf-8"))["x"]["contas"]
    sufixo = "since_time:1765213200 -filter:replies -filter:retweets"
    grupos = montar_grupos(contas, sufixo)
    assert sum(len(g) for g in grupos) == len(contas)
    assert all(len(_busca(g, sufixo)) <= 512 for g in grupos)
    assert len(grupos) <= 3


def test_provedor_rss_app(ambiente):
    a = ambiente
    cfg = open(a["cfg"], encoding="utf-8").read().replace(
        "provedor: twitterapi_io",
        "provedor: rss_app\n  feeds_rss_app:\n"
        "    DeItaone: https://rss.app/feeds/aaa.xml\n"
        "    FirstSquawk: https://rss.app/feeds/bbb.xml\n"
        "    zerohedge: \"\"")
    open(a["cfg"], "w", encoding="utf-8").write(cfg)
    feed_x = (
        '<?xml version="1.0"?><rss version="2.0" xmlns:media="http://search.yahoo.com/mrss/"><channel>'
        "<title>Walter Bloomberg (@DeItaone) / X</title><link>https://x.com/DeItaone</link><description>d</description>"
        f"<item><title>*OIL JUMPS 3% AFTER OPEC+ CUT</title><link>https://x.com/DeItaone/status/555</link>"
        f"<guid>https://x.com/DeItaone/status/555</guid><pubDate>{rfc(T0 - 120)}</pubDate>"
        "<description>&lt;div&gt;*OIL JUMPS 3% AFTER OPEC+ CUT&lt;/div&gt;</description>"
        '<media:content url="https://pbs.twimg.com/media/oil.jpg" medium="image"/></item>'
        f"<item><title>RT @zerohedge: something</title><link>https://x.com/DeItaone/status/556</link>"
        f"<pubDate>{rfc(T0 - 100)}</pubDate></item>"
        "</channel></rss>").encode()
    a["mundo"]["sites"]["rss.app/feeds/aaa"] = Resp(200, feed_x)
    a["mundo"]["sites"]["rss.app/feeds/bbb"] = Resp(404, b"nao existe")
    app.executar(a["cfg"], a["saida"])
    itens = ler(a["saida"], "feed.json")["itens"]
    x = [i for i in itens if i["tipo"] == "x"]
    assert [i["id"] for i in x] == ["x:555"]                    # repost filtrado
    assert x[0]["autor"] == "@DeItaone" and x[0]["imagem"].endswith("oil.jpg")
    st = ler(a["saida"], "status.json")["fontes"]["X"]
    assert st["ok"] and st["provedor"] == "rss_app"
    assert any("@FirstSquawk" in e for e in st["erros"])        # feed quebrado aparece no status
    assert a["consultas_x"] == []                               # não chamou o twitterapi.io


def test_sem_tier2(ambiente):
    a = ambiente
    cfg = open(a["cfg"], encoding="utf-8").read().replace("  similaridade_titulo: 90", "  similaridade_titulo: 90\n  incluir_tier2: false")
    open(a["cfg"], "w", encoding="utf-8").write(cfg)
    a["tweets"].append({"id": "201", "u": "DeItaone", "ts": T0 - 60, "text": "*US 10Y YIELD RISES TO 4.5% AFTER STRONG JOBS DATA RELEASE"})
    app.executar(a["cfg"], a["saida"])
    itens = ler(a["saida"], "feed.json")["itens"]
    assert itens and all(i["tier"] == 1 for i in itens)
    assert {i["fonte"] for i in itens} == {"X", "InfoMoney"}


def test_filtro_por_palavra(ambiente):
    a = ambiente
    cfg = open(a["cfg"], encoding="utf-8").read().replace("sites:\n", """sites:
  - nome: Metrópoles — Política
    tier: 1
    rss: https://www.metropoles.com/feed
    filtro: ["politica"]
""", 1)
    open(a["cfg"], "w", encoding="utf-8").write(cfg)
    a["mundo"]["sites"]["metropoles.com/feed"] = Resp(200, rss("Metrópoles", [
        ("Câmara aprova urgência para projeto do orçamento de 2027", "https://www.metropoles.com/brasil/politica-brasil/a1", T0 - 900, "x"),
        ("Cantora anuncia turnê pelo Brasil no próximo ano", "https://www.metropoles.com/entretenimento/a2", T0 - 800, "x"),
    ]))
    app.executar(a["cfg"], a["saida"])
    itens = [i for i in ler(a["saida"], "feed.json")["itens"] if i["fonte"] == "Metrópoles — Política"]
    assert [i["titulo"] for i in itens] == ["Câmara aprova urgência para projeto do orçamento de 2027"]
    assert itens[0]["tier"] == 1


def test_edicao_latam(ambiente):
    a = ambiente
    a["tweets"] += [
        {"id": "301", "u": "DeItaone", "ts": T0 - 120, "text": "*BRAZIL'S CENTRAL BANK HOLDS RATE, SIGNALS CAUTION ON INFLATION"},
        {"id": "302", "u": "DeItaone", "ts": T0 - 110, "text": "*US INITIAL JOBLESS CLAIMS RISE MORE THAN EXPECTED THIS WEEK"},
    ]
    app.executar(a["cfg"], a["saida"])
    ed = ler(a["saida"], "latam.json")["itens"]
    ids = {i["id"] for i in ed}
    assert "x:301" in ids and "x:302" not in ids          # palavra "brazil"
    assert any(i["fonte"] == "InfoMoney" for i in ed)      # fonte com regiao: brasil
    assert all(i.get("idioma") for i in ed)
    x301 = next(i for i in ed if i["id"] == "x:301")
    assert x301["idioma"] == "en"
    assert next(i for i in ed if i["fonte"] == "InfoMoney")["idioma"] == "pt"
    assert {i["id"] for i in ler(a["saida"], "latam-novos.json")["itens"]} == ids   # 1ª rodada: tudo é novo
    assert not feedparser.parse(f"{a['saida']}/latam.xml").bozo


def test_webhook_grok(ambiente, monkeypatch):
    a = ambiente
    cfg = open(a["cfg"], encoding="utf-8").read() + """
webhooks:
  - nome: grok
    conteudo: novos
    horario: "00:00-23:59"
    a_cada_minutos: 5
    max_itens: 25
    segredo_url: GROK_URL_TESTE
    segredo_chave: GROK_KEY_TESTE
  - nome: grok-noite
    conteudo: latam
    horario: "00:00-06:00"
    segredo_url: GROK_URL_TESTE
"""
    open(a["cfg"], "w", encoding="utf-8").write(cfg)
    monkeypatch.setenv("GROK_URL_TESTE", "https://grok.exemplo/webhook/abc")
    monkeypatch.setenv("GROK_KEY_TESTE", "segredo123")
    a["tweets"].append({"id": "401", "u": "DeItaone", "ts": T0 - 100, "text": "*OIL PRICES RISE 2% AFTER SUPPLY DISRUPTION REPORTS IN GULF"})

    # 1ª rodada (14:00 em Brasília): envia o tier 1; a edição da noite está fora do horário
    app.executar(a["cfg"], a["saida"])
    posts = a["mundo"]["posts"]
    assert len(posts) == 1 and posts[0]["headers"]["Authorization"] == "Bearer segredo123"
    enviados = {i["link"] for i in posts[0]["json"]["itens"]}
    assert "https://x.com/DeItaone/status/401" in enviados
    assert all(i["tier"] == 1 for i in posts[0]["json"]["itens"])
    st = ler(a["saida"], "status.json")["webhooks"]
    assert st["grok"]["enviados"] == posts[0]["json"]["total"] and "fora do horário" in st["grok-noite"]["observacao"]

    # 2ª rodada sem nada novo: o Grok nem é acionado
    a["relogio"]["agora"] = T0 + 300
    app.executar(a["cfg"], a["saida"])
    assert len(a["mundo"]["posts"]) == 1

    # 3ª rodada: post novo, mas o webhook falha -> não perde nada
    a["relogio"]["agora"] = T0 + 600
    a["tweets"].append({"id": "402", "u": "FirstSquawk", "ts": T0 + 550, "text": "GOLD HITS RECORD HIGH AS DOLLAR WEAKENS ACROSS THE BOARD TODAY"})
    a["mundo"]["status_webhook"] = 500
    app.executar(a["cfg"], a["saida"])
    assert ler(a["saida"], "status.json")["webhooks"]["grok"]["ok"] is False

    # 4ª rodada: volta a funcionar e entrega o que ficou pendente + o novo
    a["relogio"]["agora"] = T0 + 900
    a["tweets"].append({"id": "403", "u": "FirstSquawk", "ts": T0 + 850, "text": "US 10-YEAR YIELD FALLS BELOW 4% FOR FIRST TIME SINCE SEPTEMBER"})
    a["mundo"]["status_webhook"] = 200
    app.executar(a["cfg"], a["saida"])
    ultimo = a["mundo"]["posts"][-1]["json"]
    assert {i["link"] for i in ultimo["itens"]} == {"https://x.com/FirstSquawk/status/402", "https://x.com/FirstSquawk/status/403"}


def test_horario_que_vira_a_meia_noite():
    from zoneinfo import ZoneInfo
    from agregador.webhooks import dentro_do_horario
    tz = ZoneInfo("America/Sao_Paulo")
    def ts(h, m):
        return int(datetime(2026, 12, 8, h, m, tzinfo=tz).timestamp())
    assert dentro_do_horario("22:00-06:00", ts(23, 30), tz)
    assert dentro_do_horario("22:00-06:00", ts(3, 0), tz)
    assert not dentro_do_horario("22:00-06:00", ts(14, 0), tz)
    assert dentro_do_horario("00:00-06:00", ts(5, 59), tz) and not dentro_do_horario("00:00-06:00", ts(6, 30), tz)


def test_lote_de_15_min_com_urgentes(ambiente, monkeypatch):
    a = ambiente
    cfg = open(a["cfg"], encoding="utf-8").read() + """
webhooks:
  - nome: grok
    conteudo: novos
    a_cada_minutos: 15
    urgentes_contas: [DeItaone]
    max_caracteres_texto: 500
    segredo_url: GROK_URL_TESTE
"""
    open(a["cfg"], "w", encoding="utf-8").write(cfg)
    monkeypatch.setenv("GROK_URL_TESTE", "https://grok.exemplo/webhook/abc")
    longo = "OIL MARKET UPDATE " + "palavra " * 1200
    a["tweets"].append({"id": "501", "u": "FirstSquawk", "ts": T0 - 60, "text": longo})

    app.executar(a["cfg"], a["saida"])                     # 1º lote (14:00)
    corpo = a["mundo"]["posts"][-1]["json"]
    assert corpo["tipo"] == "lote"
    item = next(i for i in corpo["itens"] if i.get("link", "").endswith("/501"))
    assert len(item["texto"]) <= 500 and "titulo" not in item       # texto curto, sem repetir o título
    assert all("news.google.com" not in i.get("link", "") for i in corpo["itens"])
    n_posts = len(a["mundo"]["posts"])

    # +5 min: post comum -> espera o lote; post urgente -> vai na hora
    a["relogio"]["agora"] = T0 + 300
    a["tweets"].append({"id": "502", "u": "FirstSquawk", "ts": T0 + 250, "text": "COMMON HEADLINE ABOUT EUROPEAN GAS PRICES RISING TODAY AGAIN"})
    app.executar(a["cfg"], a["saida"])
    assert len(a["mundo"]["posts"]) == n_posts                     # nada urgente: Grok não é acionado
    a["relogio"]["agora"] = T0 + 600
    a["tweets"].append({"id": "503", "u": "DeItaone", "ts": T0 + 550, "text": "*FED CUTS RATES BY 50 BASIS POINTS IN SURPRISE EMERGENCY MOVE"})
    app.executar(a["cfg"], a["saida"])
    urg = a["mundo"]["posts"][-1]["json"]
    assert urg["tipo"] == "urgentes" and [i["link"][-3:] for i in urg["itens"]] == ["503"]
    assert urg["itens"][0]["urgente"] is True

    # +15 min: lote normal leva o comum (502), sem repetir o urgente (503)
    a["relogio"]["agora"] = T0 + 900
    app.executar(a["cfg"], a["saida"])
    lote = a["mundo"]["posts"][-1]["json"]
    links = [i.get("link", "")[-3:] for i in lote["itens"]]
    assert lote["tipo"] == "lote" and "502" in links and "503" not in links


def test_lote_grande_vai_em_partes():
    from zoneinfo import ZoneInfo
    from agregador.webhooks import _partes, item_enxuto
    tz = ZoneInfo("America/Sao_Paulo")
    itens = [{"id": f"rss:{k}", "tier": 1, "fonte": "Valor", "titulo": f"Manchete {k}", "texto": "x " * 400,
              "link": f"https://valor.globo.com/{k}", "publicado_ts": T0, "idioma": "pt"} for k in range(30)]
    enx = [(i["id"], item_enxuto(i, tz, 500)) for i in itens]
    partes = _partes(enx, 25, 8000)
    assert len(partes) > 1 and sum(len(p) for p in partes) == 30
    assert all(len(json.dumps([x for _, x in p], ensure_ascii=False)) <= 8000 for p in partes)


def test_filtro_e_top_10(ambiente, monkeypatch):
    a = ambiente
    cfg = open(a["cfg"], encoding="utf-8").read() + """
webhooks:
  - nome: grok
    conteudo: novos
    a_cada_minutos: 30
    max_itens_por_lote: 10
    segredo_url: GROK_URL_TESTE
"""
    open(a["cfg"], "w", encoding="utf-8").write(cfg)
    monkeypatch.setenv("GROK_URL_TESTE", "https://grok.exemplo/webhook/abc")
    for k in range(14):
        a["tweets"].append({"id": f"6{k:02d}", "u": "FirstSquawk", "ts": T0 - 60 - k,
                            "text": f"US TREASURY YIELDS RISE AS INFLATION DATA SURPRISES NUMBER {k}"})
    a["tweets"].append({"id": "699", "u": "FirstSquawk", "ts": T0 - 30,
                        "text": "FLAMENGO WINS THE BRASILEIRAO FINAL AGAINST PALMEIRAS IN RIO"})
    app.executar(a["cfg"], a["saida"])
    corpo = a["mundo"]["posts"][-1]["json"]
    links = [i.get("link", "") for i in corpo["itens"]]
    assert len(corpo["itens"]) == 10                                   # só as 10 melhores
    assert not any(l.endswith("/699") for l in links)                 # esporte fica de fora
    st = ler(a["saida"], "status.json")["webhooks"]["grok"]
    assert st["descartados_pelo_filtro"] >= 1 and st["fora_do_top"] > 0

    # 30 min depois, só notícia irrelevante: o lote não é enviado
    n = len(a["mundo"]["posts"])
    a["relogio"]["agora"] = T0 + 1800
    a["tweets"].append({"id": "700", "u": "FirstSquawk", "ts": T0 + 1700, "text": "SINGER ANNOUNCES WORLD TOUR AFTER GRAMMY WIN LAST NIGHT"})
    a["mundo"]["sites"]["infomoney.com.br/feed"].status_code = 500
    a["mundo"]["google"].clear()
    app.executar(a["cfg"], a["saida"])
    assert len(a["mundo"]["posts"]) == n
    assert "nada relevante" in ler(a["saida"], "status.json")["webhooks"]["grok"]["observacao"]
