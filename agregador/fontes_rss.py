"""Coleta de RSS dos sites e das buscas do Google Notícias."""
from __future__ import annotations

import calendar
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from urllib.parse import urlencode

import feedparser

from .util import cortar, gerar_id, limpar_html, normalizar_link

TIMEOUT = 20
_IMG = re.compile(r"""<img[^>]+src=["']([^"']+)["']""", re.I)
_limite_google = threading.Semaphore(4)   # não martelar o Google Notícias


# ----------------------------------------------------------------- download
def baixar_feed(sessao, url: str):
    """Devolve (entradas, erro). Erro é None quando deu certo."""
    try:
        r = sessao.get(url, timeout=TIMEOUT)
    except Exception as e:  # noqa: BLE001 - qualquer falha de rede vira fallback
        return [], f"falha de conexão: {type(e).__name__}"
    if r.status_code != 200:
        return [], f"HTTP {r.status_code}"
    dados = feedparser.parse(r.content)
    if not dados.entries:
        if dados.get("bozo") or not dados.feed.get("title"):
            return [], "feed vazio ou inválido"
        return [], None          # feed válido, só não tem itens agora
    return dados.entries, None


def baixar_google(sessao, url: str):
    with _limite_google:
        entradas, erro = baixar_feed(sessao, url)
        if erro and erro.startswith(("HTTP 429", "HTTP 503")):
            time.sleep(3)
            entradas, erro = baixar_feed(sessao, url)
        return entradas, erro


def url_google(termo: str, idioma: str, janela: str) -> str:
    if idioma == "en":
        hl, gl, ceid = "en-US", "US", "US:en"
    else:
        hl, gl, ceid = "pt-BR", "BR", "BR:pt-419"
    q = f"{termo} when:{janela}" if janela else termo
    return "https://news.google.com/rss/search?" + urlencode({"q": q, "hl": hl, "gl": gl, "ceid": ceid})


# ----------------------------------------------------------------- conversão
def _data(entrada) -> int | None:
    for campo in ("published_parsed", "updated_parsed", "created_parsed"):
        st = entrada.get(campo)
        if st:
            try:
                return calendar.timegm(st)
            except (TypeError, ValueError, OverflowError):
                pass
    return None


def _imagem(entrada) -> str:
    for m in entrada.get("media_content", []) or []:
        url = m.get("url")
        tipo = (m.get("type") or "") + (m.get("medium") or "")
        if url and ("image" in tipo or not tipo):
            return url
    for m in entrada.get("media_thumbnail", []) or []:
        if m.get("url"):
            return m["url"]
    for enc in entrada.get("enclosures", []) or []:
        if (enc.get("type") or "").startswith("image") and enc.get("href"):
            return enc["href"]
    for campo in ("mediaurl", "image"):
        v = entrada.get(campo)
        if isinstance(v, str) and v.startswith("http"):
            return v
        if isinstance(v, dict) and str(v.get("href", "")).startswith("http"):
            return v["href"]
    html_bruto = entrada.get("summary", "") or ""
    for c in entrada.get("content", []) or []:
        html_bruto += c.get("value", "")
    m = _IMG.search(html_bruto)
    return m.group(1) if m else ""


def entrada_para_item(entrada, fonte: str, agora: int, max_texto: int, via: str = "") -> dict | None:
    titulo = limpar_html(entrada.get("title", "")).replace("\n", " ")
    # alguns arquivos (ex.: Truth Social) trazem o link do post original à parte
    link = entrada.get("truth_originalurl") or entrada.get("link", "") or ""
    if not titulo and not link:
        return None
    texto = limpar_html(entrada.get("summary", "") or "")
    if texto == titulo:
        texto = ""
    publicado = _data(entrada) or agora
    if publicado > agora + 600:          # datas no futuro (feed com fuso errado)
        publicado = agora
    chave = normalizar_link(link) or entrada.get("id", "") or titulo
    item = {
        "id": gerar_id("rss", chave),
        "tipo": "rss",
        "fonte": fonte,
        "autor": limpar_html(entrada.get("author", "")) or fonte,
        "titulo": titulo,
        "texto": cortar(texto, max_texto),
        "link": link,
        "imagem": _imagem(entrada),
        "publicado_ts": publicado,
    }
    if via:
        item["via"] = via
    return item


def entrada_google_para_item(entrada, agora: int, via: str, fonte_fixa: str = "") -> dict | None:
    titulo = limpar_html(entrada.get("title", "")).replace("\n", " ")
    origem = entrada.get("source") or {}
    editora = (origem.get("title") or "").strip()
    if editora and titulo.endswith(" - " + editora):
        titulo = titulo[: -len(editora) - 3].strip()
    elif " - " in titulo and len(titulo.rsplit(" - ", 1)[1]) <= 40:
        titulo, editora2 = titulo.rsplit(" - ", 1)
        editora = editora or editora2.strip()
    if not titulo:
        return None
    publicado = _data(entrada) or agora
    publicado = min(publicado, agora)
    guid = entrada.get("id") or entrada.get("link", "")
    return {
        "id": gerar_id("gn", guid or titulo),
        "tipo": "google_noticias",
        "fonte": fonte_fixa or editora or "Google Notícias",
        "autor": editora or fonte_fixa or "Google Notícias",
        "titulo": titulo,
        "texto": "",
        "link": entrada.get("link", ""),
        "imagem": "",
        "publicado_ts": publicado,
        "via": via,
    }


# ----------------------------------------------------------------- sites
def _urls_do_site(site: dict) -> list[str]:
    rss = site.get("rss") or []
    if isinstance(rss, str):
        rss = [rss]
    ano = str(datetime.now().year)
    return [u.replace("{ano}", ano) for u in rss]


def _coletar_site(sessao, site: dict, agora: int, cfg: dict) -> tuple[list[dict], dict]:
    nome = site["nome"]
    tier = int(site.get("tier", 2))
    max_texto = cfg["geral"].get("max_caracteres_texto", 1500)
    manter = cfg["geral"].get("manter_horas", 48) * 3600
    janela_g = cfg.get("google_noticias", {}).get("janela", "1d")
    inicio = time.time()
    itens, erros = [], []
    filtro = site.get("filtro") or []
    if isinstance(filtro, str):
        filtro = [filtro]
    filtro = [f.lower() for f in filtro if f]
    for url in _urls_do_site(site):
        entradas, erro = baixar_feed(sessao, url)
        if erro:
            erros.append(f"{url}: {erro}")
            continue
        for e in entradas:
            it = entrada_para_item(e, nome, agora, max_texto)
            if not it:
                continue
            if filtro and not any(f in (it["link"] + " " + it["titulo"]).lower() for f in filtro):
                continue
            itens.append(it)

    # fallback: sem RSS, RSS com erro, vazio ou parado há mais de 48 h
    recentes = [i for i in itens if i["publicado_ts"] >= agora - manter]
    usou_google = False
    if not recentes and site.get("dominio"):
        usou_google = True
        idioma = site.get("idioma", "pt")
        url = url_google(f"site:{site['dominio']}", idioma, janela_g)
        entradas, erro = baixar_google(sessao, url)
        if erro:
            erros.append(f"google site:{site['dominio']}: {erro}")
        for e in entradas:
            it = entrada_google_para_item(e, agora, via=f"Google Notícias (site:{site['dominio']})", fonte_fixa=nome)
            if it:
                itens.append(it)

    for it in itens:
        it["tier"] = tier
        it["idioma"] = site.get("idioma", "pt")
        if site.get("regiao"):
            it["regiao"] = site["regiao"]
    status = {
        "tipo": "site",
        "tier": tier,
        "ok": bool(itens),
        "itens_lidos": len(itens),
        "via_google_noticias": usou_google,
        "erros": erros,
        "segundos": round(time.time() - inicio, 1),
    }
    return itens, status


def coletar_sites(sessao, cfg: dict, agora: int) -> tuple[list[dict], dict]:
    sites = cfg.get("sites") or []
    itens, status = [], {}
    with ThreadPoolExecutor(max_workers=12) as ex:
        futuros = {ex.submit(_coletar_site, sessao, s, agora, cfg): s["nome"] for s in sites}
        for fut, nome in futuros.items():
            try:
                its, st = fut.result()
            except Exception as e:  # noqa: BLE001
                its, st = [], {"tipo": "site", "ok": False, "erros": [repr(e)]}
            itens.extend(its)
            status[nome] = st
    return itens, status


# ----------------------------------------------------------------- buscas por tema
def coletar_google(sessao, cfg: dict, agora: int) -> tuple[list[dict], dict]:
    gcfg = cfg.get("google_noticias") or {}
    janela = gcfg.get("janela", "1d")
    tarefas = []
    for busca in gcfg.get("buscas") or []:
        if isinstance(busca, str):
            busca = {"pt": busca}
        for idioma in ("pt", "en"):
            termo = (busca.get(idioma) or "").strip()
            if termo:
                tarefas.append((idioma, termo, busca.get("regiao", "")))

    def rodar(idioma, termo, regiao):
        entradas, erro = baixar_google(sessao, url_google(termo, idioma, janela))
        via = f"Google Notícias ({'pt-BR' if idioma == 'pt' else 'en-US'}: {termo})"
        its = [i for i in (entrada_google_para_item(e, agora, via) for e in entradas) if i]
        for i in its:
            i["tier"] = 2   # o Google indexa com atraso: serve para repercussão
            i["idioma"] = idioma
            if regiao:
                i["regiao"] = regiao
        return its, {"tipo": "google_noticias", "ok": erro is None, "itens_lidos": len(its),
                     "erros": [erro] if erro else []}

    itens, status = [], {}
    with ThreadPoolExecutor(max_workers=4) as ex:
        futuros = {ex.submit(rodar, i, t, r): f"Google Notícias {i}: {t}" for i, t, r in tarefas}
        for fut, nome in futuros.items():
            try:
                its, st = fut.result()
            except Exception as e:  # noqa: BLE001
                its, st = [], {"tipo": "google_noticias", "ok": False, "erros": [repr(e)]}
            itens.extend(its)
            status[nome] = st
    return itens, status
