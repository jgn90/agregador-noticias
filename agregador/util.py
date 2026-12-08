"""Funções auxiliares: HTTP, datas, normalização de links e textos."""
from __future__ import annotations

import hashlib
import html
import json
import os
import re
import time
import unicodedata
from datetime import datetime, timezone
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit
from zoneinfo import ZoneInfo

import requests

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0 Safari/537.36 agregador-noticias/1.0"
)


def nova_sessao() -> requests.Session:
    s = requests.Session()
    s.headers.update({
        "User-Agent": USER_AGENT,
        "Accept": "application/rss+xml, application/xml;q=0.9, text/xml;q=0.8, */*;q=0.5",
        "Accept-Language": "pt-BR,pt;q=0.9,en;q=0.8",
    })
    adapter = requests.adapters.HTTPAdapter(pool_connections=32, pool_maxsize=32)
    s.mount("https://", adapter)
    s.mount("http://", adapter)
    return s


# ----------------------------------------------------------------- datas
def agora_ts() -> int:
    return int(time.time())


def formatar_data(ts: int, tz: ZoneInfo) -> str:
    return datetime.fromtimestamp(ts, tz).isoformat(timespec="seconds")


def parse_data_x(valor: str) -> int | None:
    """'Tue Dec 10 07:00:30 +0000 2024' ou ISO 8601 -> unix ts."""
    if not valor:
        return None
    for fmt in ("%a %b %d %H:%M:%S %z %Y",):
        try:
            return int(datetime.strptime(valor, fmt).timestamp())
        except ValueError:
            pass
    try:
        return int(datetime.fromisoformat(valor.replace("Z", "+00:00")).timestamp())
    except ValueError:
        return None


def iso_utc(ts: int) -> str:
    return datetime.fromtimestamp(ts, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


# ----------------------------------------------------------------- links
_PARAMS_LIXO = re.compile(
    r"^(utm_.*|fbclid|gclid|mc_cid|mc_eid|cmpid|ref|ref_src|ref_url|oc|"
    r"taid|smid|xtor|ito|ns_.*|at_.*|campaign|outputtype)$",
    re.I,
)


def normalizar_link(url: str) -> str:
    if not url:
        return ""
    try:
        p = urlsplit(url.strip())
    except ValueError:
        return url.strip().lower()
    host = (p.hostname or "").lower()
    if host.startswith("www."):
        host = host[4:]
    if host.startswith("m.") or host.startswith("amp."):
        host = host.split(".", 1)[1]
    if host in ("twitter.com", "mobile.twitter.com", "x.com"):
        host = "x.com"
    caminho = re.sub(r"/amp/?$", "", p.path or "").rstrip("/")
    query = urlencode(sorted((k, v) for k, v in parse_qsl(p.query) if not _PARAMS_LIXO.match(k)))
    return urlunsplit(("https", host, caminho, query, ""))


def gerar_id(prefixo: str, *partes: str) -> str:
    h = hashlib.sha1("|".join(partes).encode("utf-8")).hexdigest()[:16]
    return f"{prefixo}:{h}"


# ----------------------------------------------------------------- textos
_TAG = re.compile(r"<[^>]+>")
_ESPACOS = re.compile(r"\s+")


def limpar_html(texto: str) -> str:
    if not texto:
        return ""
    texto = re.sub(r"(?is)<(script|style)[^>]*>.*?</\1>", " ", texto)
    texto = re.sub(r"(?i)<br\s*/?>|</p>", "\n", texto)
    texto = _TAG.sub(" ", texto)
    texto = html.unescape(texto)
    linhas = [_ESPACOS.sub(" ", ln).strip() for ln in texto.splitlines()]
    return "\n".join(ln for ln in linhas if ln).strip()


def cortar(texto: str, limite: int) -> str:
    if not texto or len(texto) <= limite:
        return texto or ""
    return texto[: limite - 1].rsplit(" ", 1)[0] + "…"


_PREFIXOS = re.compile(
    r"^(breaking( news)?|urgente|just in|ultima hora|última hora|exclusivo|exclusive|"
    r"alert|alerta|update|atualizado|ao vivo|live)\s*[:\-–|]\s*",
    re.I,
)
_URL = re.compile(r"https?://\S+")
_NUM = re.compile(r"\d+(?:[.,]\d+)*")


def sem_acentos(s: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", s) if not unicodedata.combining(c))


def normalizar_titulo(texto: str) -> str:
    """Texto comparável: sem URL, acento, pontuação, emoji e prefixos de alerta."""
    if not texto:
        return ""
    t = _URL.sub(" ", texto)
    t = t.replace("*", " ").replace("$", " ")
    t = sem_acentos(t).lower().strip()
    for _ in range(2):
        t = _PREFIXOS.sub("", t).strip()
    t = re.sub(r"[^\w\s.,%]", " ", t)
    t = re.sub(r"(?<!\d)[.,]|[.,](?!\d)", " ", t)  # mantém 4,25 e 0.3
    return _ESPACOS.sub(" ", t).strip()


def numeros(texto_normalizado: str) -> frozenset:
    return frozenset(n.replace(",", ".") for n in _NUM.findall(texto_normalizado))


# ----------------------------------------------------------------- arquivos
def ler_json(caminho: str, padrao):
    try:
        with open(caminho, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return padrao


def gravar_json(caminho: str, dados, compacto: bool = True) -> None:
    tmp = caminho + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        if compacto:
            json.dump(dados, f, ensure_ascii=False, separators=(",", ":"))
        else:
            json.dump(dados, f, ensure_ascii=False, indent=2)
    os.replace(tmp, caminho)
