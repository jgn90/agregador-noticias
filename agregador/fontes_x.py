"""Leitura das contas do X.

Provedores:
  twitterapi_io -> https://twitterapi.io (busca avançada, cobra por post devolvido)
  x_oficial     -> API oficial do X v2, pague-por-uso (search/recent)
  rss_app       -> um feed do rss.app por conta (assinatura de preço fixo)

Estratégia para gastar pouco: em vez de consultar conta por conta, junta
as contas em poucas buscas "(from:a OR from:b ...) since_time:T" — cada
execução faz ~2 chamadas e só paga pelos posts novos.
"""
from __future__ import annotations

import calendar
import html
import os
import re
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

from .util import iso_utc, parse_data_x

LIMITE_BUSCA = 500          # as duas APIs aceitam até 512 caracteres
CREDITOS_POR_DOLAR = 100_000
CREDITOS_POR_POST = 15      # twitterapi.io: 15 créditos/post, mínimo 15 por chamada
PRECO_POST_OFICIAL = 0.005  # API oficial: US$ 0,005 por post lido


class ErroX(Exception):
    pass


def montar_grupos(contas: list[str], sufixo: str, limite: int = LIMITE_BUSCA) -> list[list[str]]:
    grupos, atual = [], []
    for c in contas:
        teste = "(" + " OR ".join(f"from:{x}" for x in atual + [c]) + ") " + sufixo
        if atual and len(teste) > limite:
            grupos.append(atual)
            atual = [c]
        else:
            atual.append(c)
    if atual:
        grupos.append(atual)
    return grupos


def _busca(grupo: list[str], sufixo: str) -> str:
    return ("(" + " OR ".join(f"from:{x}" for x in grupo) + ") " + sufixo).strip()


def _get_com_retentativa(sessao, url, **kw):
    espera = 3
    for tentativa in range(4):
        r = sessao.get(url, timeout=30, **kw)
        if r.status_code in (429, 500, 502, 503, 504) and tentativa < 3:
            time.sleep(espera)
            espera *= 2
            continue
        return r
    return r


def _texto_tweet(t: dict) -> str:
    texto = html.unescape(t.get("text") or "")
    ent = t.get("entities") or {}
    for u in ent.get("urls") or []:
        curto, longo = u.get("url"), u.get("expanded_url")
        if curto and longo:
            texto = texto.replace(curto, longo)
    # links t.co de mídia que sobram no fim do texto
    for m in ((t.get("extendedEntities") or {}).get("media") or []) + (ent.get("media") or []):
        if m.get("url"):
            texto = texto.replace(m["url"], "")
    # sobra de link curto no fim (mídia ou post citado)
    texto = re.sub(r"(\s*https://t\.co/\w+)+\s*$", "", texto)
    return texto.strip()


def _imagem_tweet(t: dict) -> str:
    fontes = []
    fontes += (t.get("extendedEntities") or {}).get("media") or []
    fontes += (t.get("extended_entities") or {}).get("media") or []
    fontes += (t.get("entities") or {}).get("media") or []
    if isinstance(t.get("media"), list):
        fontes += t["media"]
    for m in fontes:
        if not isinstance(m, dict):
            continue
        url = m.get("media_url_https") or m.get("media_url") or m.get("url") or m.get("preview_image_url")
        if url and "t.co/" not in url:
            return url
    return ""


def _item(tweet_id: str, usuario: str, nome: str, texto: str, ts: int, link: str, imagem: str) -> dict:
    primeira = texto.split("\n", 1)[0]
    titulo = primeira if len(primeira) <= 280 else primeira[:279] + "…"
    return {
        "id": f"x:{tweet_id}",
        "tipo": "x",
        "fonte": "X",
        "autor": f"@{usuario}",
        "autor_nome": nome,
        "titulo": titulo,
        "texto": texto,
        "link": link or f"https://x.com/{usuario}/status/{tweet_id}",
        "imagem": imagem,
        "publicado_ts": ts,
    }


# ===================================================================== twitterapi.io
class TwitterApiIo:
    URL = "https://api.twitterapi.io/twitter/tweet/advanced_search"

    def __init__(self, sessao, chave: str):
        if not chave:
            raise ErroX("segredo TWITTERAPI_IO_KEY não configurado")
        self.sessao, self.chave = sessao, chave
        self.creditos = 0
        self.chamadas = 0

    def custo_usd(self) -> float:
        return self.creditos / CREDITOS_POR_DOLAR

    def coletar(self, contas, desde_ts, cfg_x) -> list[dict]:
        filtros = [f"since_time:{desde_ts}"]
        if not cfg_x.get("incluir_respostas", False):
            filtros.append("-filter:replies")
        if not cfg_x.get("incluir_reposts", False):
            filtros.append("-filter:retweets")
        sufixo = " ".join(filtros)
        max_pag = int(cfg_x.get("max_paginas_por_busca", 15))
        contas_ok = {c.lower() for c in contas}
        itens = self.itens = []
        for grupo in montar_grupos(contas, sufixo):
            cursor = ""
            for _ in range(max_pag):
                r = _get_com_retentativa(
                    self.sessao, self.URL,
                    params={"query": _busca(grupo, sufixo), "queryType": "Latest", "cursor": cursor},
                    headers={"X-API-Key": self.chave},
                )
                self.chamadas += 1
                if r.status_code != 200:
                    raise ErroX(f"twitterapi.io HTTP {r.status_code}: {r.text[:200]}")
                dados = r.json()
                if str(dados.get("status", "")).lower() == "error" or "tweets" not in dados:
                    raise ErroX(f"twitterapi.io respondeu erro: {str(dados)[:200]}")
                tweets = dados.get("tweets") or []
                self.creditos += max(CREDITOS_POR_POST, CREDITOS_POR_POST * len(tweets))
                mais_antigo = None
                for t in tweets:
                    autor = t.get("author") or {}
                    usuario = autor.get("userName") or ""
                    ts = parse_data_x(t.get("createdAt", ""))
                    if not t.get("id") or not ts:
                        continue
                    mais_antigo = ts if mais_antigo is None else min(mais_antigo, ts)
                    if usuario.lower() not in contas_ok:
                        continue
                    if not cfg_x.get("incluir_reposts", False) and (t.get("isRetweet") or t.get("retweeted_tweet")):
                        continue
                    itens.append(_item(str(t["id"]), usuario, autor.get("name", ""),
                                       _texto_tweet(t), ts, t.get("url", ""), _imagem_tweet(t)))
                if not dados.get("has_next_page") or not dados.get("next_cursor"):
                    break
                if mais_antigo is not None and mais_antigo < desde_ts:
                    break
                cursor = dados["next_cursor"]
                time.sleep(0.3)
        return itens


# ===================================================================== API oficial
class XOficial:
    URL_BUSCA = "https://api.x.com/2/tweets/search/recent"
    URL_USUARIOS = "https://api.x.com/2/users/by"

    def __init__(self, sessao, token: str, estado_x: dict):
        if not token:
            raise ErroX("segredo X_BEARER_TOKEN não configurado")
        self.sessao = sessao
        self.cab = {"Authorization": f"Bearer {token}"}
        self.estado_x = estado_x
        self.posts = 0
        self.usuarios_lidos = 0
        self.chamadas = 0

    def custo_usd(self) -> float:
        return self.posts * PRECO_POST_OFICIAL + self.usuarios_lidos * 0.010

    def _mapa_usuarios(self, contas) -> dict:
        # id -> [usuario, nome]; busca uma vez só e guarda no estado (custa US$ 0,01 por conta)
        mapa = self.estado_x.setdefault("usuarios", {})
        conhecidos = {v[0].lower() for v in mapa.values()}
        faltam = [c for c in contas if c.lower() not in conhecidos]
        for i in range(0, len(faltam), 100):
            lote = faltam[i:i + 100]
            r = _get_com_retentativa(self.sessao, self.URL_USUARIOS, headers=self.cab,
                                     params={"usernames": ",".join(lote), "user.fields": "name"})
            self.chamadas += 1
            if r.status_code != 200:
                raise ErroX(f"X API (usuários) HTTP {r.status_code}: {r.text[:200]}")
            for u in r.json().get("data") or []:
                mapa[u["id"]] = [u["username"], u.get("name", "")]
                self.usuarios_lidos += 1
        return mapa

    def coletar(self, contas, desde_ts, cfg_x) -> list[dict]:
        mapa = self._mapa_usuarios(contas)
        filtros = []
        if not cfg_x.get("incluir_respostas", False):
            filtros.append("-is:reply")
        if not cfg_x.get("incluir_reposts", False):
            filtros.append("-is:retweet")
        sufixo = " ".join(filtros)
        # a API exige start_time de no máximo 7 dias atrás
        desde_ts = max(desde_ts, int(time.time()) - 6 * 86400)
        max_pag = int(cfg_x.get("max_paginas_por_busca", 15))
        itens = self.itens = []
        for grupo in montar_grupos(contas, sufixo):
            token = None
            for _ in range(max_pag):
                params = {
                    "query": _busca(grupo, sufixo),
                    "start_time": iso_utc(desde_ts),
                    "max_results": 100,
                    "tweet.fields": "created_at,author_id,entities,attachments,note_tweet",
                    "expansions": "attachments.media_keys",
                    "media.fields": "url,preview_image_url,type",
                }
                if token:
                    params["next_token"] = token
                r = _get_com_retentativa(self.sessao, self.URL_BUSCA, headers=self.cab, params=params)
                self.chamadas += 1
                if r.status_code != 200:
                    raise ErroX(f"X API HTTP {r.status_code}: {r.text[:200]}")
                dados = r.json()
                midias = {m["media_key"]: m for m in (dados.get("includes") or {}).get("media", [])}
                for t in dados.get("data") or []:
                    self.posts += 1
                    usuario, nome = mapa.get(t.get("author_id"), ["", ""])
                    if not usuario:
                        continue
                    if t.get("note_tweet", {}).get("text"):
                        t = {**t, "text": t["note_tweet"]["text"]}
                    ts = parse_data_x(t.get("created_at", ""))
                    if not ts:
                        continue
                    imagem = ""
                    for k in (t.get("attachments") or {}).get("media_keys", []):
                        m = midias.get(k) or {}
                        imagem = m.get("url") or m.get("preview_image_url") or ""
                        if imagem:
                            break
                    itens.append(_item(t["id"], usuario, nome, _texto_tweet(t), ts, "", imagem))
                token = (dados.get("meta") or {}).get("next_token")
                if not token:
                    break
        return itens


# ===================================================================== rss.app
class RssApp:
    """Lê um feed do rss.app por conta (plano fixo: o custo não depende do volume)."""

    def __init__(self, sessao, feeds: dict):
        if not feeds:
            raise ErroX("nenhum feed em x -> feeds_rss_app no config.yaml")
        self.sessao, self.feeds = sessao, feeds
        self.chamadas = 0
        self.falhas: list[str] = []

    def custo_usd(self) -> float:
        return 0.0

    def _uma_conta(self, conta: str, url: str, cfg_x: dict) -> list[dict]:
        from .fontes_rss import _imagem, baixar_feed   # import local evita ciclo
        from .util import limpar_html
        entradas, erro = baixar_feed(self.sessao, url)
        if erro:
            self.falhas.append(f"@{conta}: {erro}")
            return []
        itens = []
        for e in entradas:
            link = e.get("link", "") or ""
            m = re.search(r"/status(?:es)?/(\d+)", link)
            tweet_id = m.group(1) if m else re.sub(r"\W", "", e.get("id", "") or link)[-24:]
            titulo = limpar_html(e.get("title", ""))
            corpo = limpar_html(e.get("summary", ""))
            texto = corpo if len(corpo) > len(titulo) else titulo
            texto = re.sub(r"(\s*https://t\.co/\w+)+\s*$", "", texto).strip()
            if not texto:
                continue
            if not cfg_x.get("incluir_reposts", False) and re.match(r"^(RT @|RT by @)", texto):
                continue
            if not cfg_x.get("incluir_respostas", False) and re.match(r"^(@\w+\s+)+|^R to @", texto):
                continue
            st = e.get("published_parsed") or e.get("updated_parsed")
            ts = calendar.timegm(st) if st else int(time.time())
            itens.append(_item(tweet_id, conta, "", texto, ts, link, _imagem(e)))
        return itens

    def coletar(self, contas, desde_ts, cfg_x) -> list[dict]:
        self.itens = []
        with ThreadPoolExecutor(max_workers=8) as ex:
            futuros = [ex.submit(self._uma_conta, c, self.feeds[c], cfg_x) for c in contas]
            for f in futuros:
                self.chamadas += 1
                self.itens.extend(f.result())
        if self.falhas and len(self.falhas) == len(contas):
            raise ErroX("todos os feeds do rss.app falharam: " + "; ".join(self.falhas)[:300])
        return self.itens


# ===================================================================== orquestração
def coletar_x(sessao, cfg: dict, estado: dict, agora: int) -> tuple[list[dict], dict]:
    cfg_x = cfg.get("x") or {}
    provedor = (cfg_x.get("provedor") or "desligado").lower()
    contas = [c.lstrip("@").strip() for c in cfg_x.get("contas") or [] if c and c.strip()]
    feeds_rss_app = {str(k).lstrip("@").strip(): str(v).strip()
                     for k, v in (cfg_x.get("feeds_rss_app") or {}).items() if k and v}
    if provedor == "rss_app":
        contas = list(feeds_rss_app)
    status = {"tipo": "x", "provedor": provedor, "ok": False, "itens_lidos": 0, "erros": []}
    if provedor == "desligado":
        status["ok"] = True
        status["observacao"] = "leitura do X desligada"
        return [], status
    if not contas:
        campo = "feeds_rss_app" if provedor == "rss_app" else "contas"
        status["erros"].append(f"nenhuma conta preenchida em x -> {campo} no config.yaml")
        return [], status

    estado_x = estado.setdefault("x", {})
    mes = datetime.now(timezone.utc).strftime("%Y-%m")
    if estado_x.get("mes") != mes:
        estado_x["mes"], estado_x["custo_mes_usd"] = mes, 0.0
        estado_x["posts_mes_por_conta"] = {}
    limite = float(cfg_x.get("limite_custo_mensal_usd", 0) or 0)
    if limite and estado_x.get("custo_mes_usd", 0) >= limite:
        status["erros"].append(f"pausado: custo estimado do mês atingiu US$ {limite:.2f}")
        return [], status

    ultimo = estado_x.get("ultimo_inicio_ts")
    if ultimo:
        desde = ultimo - int(cfg_x.get("sobreposicao_segundos", 60))
        desde = max(desde, agora - int(cfg_x.get("max_recuperacao_horas", 6) * 3600))
    else:
        desde = agora - int(cfg_x.get("primeira_execucao_minutos", 120)) * 60

    cliente = None
    itens = []
    try:
        if provedor == "twitterapi_io":
            cliente = TwitterApiIo(sessao, os.environ.get("TWITTERAPI_IO_KEY", "").strip())
        elif provedor == "x_oficial":
            cliente = XOficial(sessao, os.environ.get("X_BEARER_TOKEN", "").strip(), estado_x)
        elif provedor == "rss_app":
            cliente = RssApp(sessao, feeds_rss_app)
        else:
            raise ErroX(f"provedor desconhecido: {provedor}")
        itens = cliente.coletar(contas, desde, cfg_x)
        estado_x["ultimo_inicio_ts"] = agora   # só avança se tudo deu certo
        status["ok"] = True
        status["erros"].extend(getattr(cliente, "falhas", []))
    except ErroX as e:
        status["erros"].append(str(e))
        itens = list(getattr(cliente, "itens", []))   # aproveita o que já foi pago
    except Exception as e:  # noqa: BLE001
        status["erros"].append(f"{type(e).__name__}: {e}")
        itens = list(getattr(cliente, "itens", []))

    for it in itens:
        it["tier"] = int(cfg_x.get("tier", 1))
        it["idioma"] = cfg_x.get("idioma", "en")
    custo = cliente.custo_usd() if cliente else 0.0
    estado_x["custo_mes_usd"] = round(estado_x.get("custo_mes_usd", 0) + custo, 5)

    # quanto cada conta pesa no mês: ajuda a decidir quais contas cortar
    por_conta = estado_x.setdefault("posts_mes_por_conta", {})
    for it in itens:
        por_conta[it["autor"]] = por_conta.get(it["autor"], 0) + 1
    preco = {"twitterapi_io": CREDITOS_POR_POST / CREDITOS_POR_DOLAR,
             "x_oficial": PRECO_POST_OFICIAL}.get(provedor, 0.0)
    status["posts_por_conta_no_mes"] = [
        {"conta": c, "posts": n, "custo_usd": round(n * preco, 2)}
        for c, n in sorted(por_conta.items(), key=lambda kv: kv[1], reverse=True)
    ]
    status.update({
        "itens_lidos": len(itens),
        "chamadas": getattr(cliente, "chamadas", 0) if cliente else 0,
        "janela_desde": iso_utc(desde),
        "custo_execucao_usd": round(custo, 5),
        "custo_mes_estimado_usd": round(estado_x["custo_mes_usd"], 2),
    })
    return itens, status
