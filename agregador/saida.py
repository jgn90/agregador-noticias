"""Gera os arquivos publicados: JSON, RSS e uma página índice."""
from __future__ import annotations

from datetime import datetime
from email.utils import format_datetime
from xml.sax.saxutils import escape, quoteattr

from .util import formatar_data, gravar_json

CAMPOS_PUBLICOS = ("id", "tier", "tipo", "idioma", "regiao", "fonte", "autor", "autor_nome", "titulo", "texto", "link",
                   "imagem", "publicado_em", "publicado_ts", "visto_em", "visto_ts", "via", "tambem_em")


def item_publico(item: dict, tz) -> dict:
    it = dict(item)
    it["publicado_em"] = formatar_data(it["publicado_ts"], tz)
    it["visto_em"] = formatar_data(it.get("visto_ts", it["publicado_ts"]), tz)
    return {k: it[k] for k in CAMPOS_PUBLICOS if it.get(k) not in (None, "", [])}


def gravar_json_feed(caminho, itens, meta, tz) -> None:
    gravar_json(caminho, {**meta, "total": len(itens), "itens": [item_publico(i, tz) for i in itens]})


def gravar_rss(caminho, itens, meta, tz, url_feed: str) -> None:
    agora = datetime.fromtimestamp(meta["gerado_ts"], tz)
    partes = [
        '<?xml version="1.0" encoding="UTF-8"?>\n',
        '<rss version="2.0" xmlns:dc="http://purl.org/dc/elements/1.1/" '
        'xmlns:media="http://search.yahoo.com/mrss/" xmlns:atom="http://www.w3.org/2005/Atom">\n<channel>\n',
        f"<title>{escape(meta['titulo'])}</title>\n",
        f"<link>{escape(meta.get('site') or url_feed)}</link>\n",
        f"<description>{escape(meta.get('descricao', ''))}</description>\n",
        "<language>pt-br</language>\n",
        f"<lastBuildDate>{format_datetime(agora)}</lastBuildDate>\n",
        "<ttl>10</ttl>\n",
    ]
    if url_feed:
        partes.append(f'<atom:link href={quoteattr(url_feed)} rel="self" type="application/rss+xml"/>\n')
    for i in itens:
        data = datetime.fromtimestamp(i["publicado_ts"], tz)
        titulo = i.get("titulo") or i.get("texto", "")[:200]
        descricao = i.get("texto") or ""
        if i.get("tambem_em"):
            descricao += "\n\nTambém em: " + ", ".join(e["fonte"] if e["fonte"] != "X" else e.get("autor", "X")
                                                     for e in i["tambem_em"])
        partes.append("<item>\n")
        partes.append(f"<title>{escape(titulo)}</title>\n")
        if i.get("link"):
            partes.append(f"<link>{escape(i['link'])}</link>\n")
        partes.append(f'<guid isPermaLink="false">{escape(i["id"])}</guid>\n')
        partes.append(f"<pubDate>{format_datetime(data)}</pubDate>\n")
        partes.append(f"<dc:creator>{escape(i.get('autor') or i['fonte'])}</dc:creator>\n")
        partes.append(f"<category>{escape(i['fonte'])}</category>\n")
        partes.append(f"<category>tier {i.get('tier', 2)}</category>\n")
        if descricao:
            partes.append(f"<description>{escape(descricao)}</description>\n")
        if i.get("imagem"):
            partes.append(f'<media:content url={quoteattr(i["imagem"])} medium="image"/>\n')
        partes.append("</item>\n")
    partes.append("</channel>\n</rss>\n")
    with open(caminho, "w", encoding="utf-8") as f:
        f.write("".join(partes))


def gravar_indice(caminho, meta, contagens: dict, base: str, extras=()) -> None:
    linhas = "".join(
        f'<li><a href="{base}{nome}">{nome}</a> — {desc}</li>'
        for nome, desc in (
            ("novos.json", f"só tier 1 que entrou na última rodada ({contagens['novos']} itens) — para a IA"),
            ("feed.json", f"últimas {meta['janela_horas']} h em JSON ({contagens['total']} itens)"),
            ("feed.xml", f"últimas {meta['janela_horas']} h em RSS"),
            ("ultimas-2h.json", f"últimas 2 h em JSON ({contagens['recentes']} itens)"),
            ("ultimas-2h.xml", "últimas 2 h em RSS"),
            ("tier1.json", f"só tier 1, últimas 2 h, JSON ({contagens['tier1']} itens) — primeira mão"),
            ("tier1.xml", "só tier 1, últimas 2 h, RSS"),
            ("status.json", "saúde de cada fonte na última execução"),
            *extras,
        )
    )
    html = (
        "<!DOCTYPE html><html lang='pt-BR'><head><meta charset='utf-8'>"
        f"<title>{escape(meta['titulo'])}</title>"
        "<meta name='viewport' content='width=device-width,initial-scale=1'>"
        "<style>body{font-family:system-ui,sans-serif;max-width:720px;margin:40px auto;padding:0 16px;"
        "line-height:1.5}code{background:#f2f2f2;padding:2px 4px}</style></head><body>"
        f"<h1>{escape(meta['titulo'])}</h1>"
        f"<p>Atualizado em <b>{escape(meta['gerado_em'])}</b> (horário de Brasília).</p>"
        f"<ul>{linhas}</ul>"
        "<p>Para robôs: leia <code>tier1.json</code> (ou <code>ultimas-2h.json</code>) e guarde o maior <code>visto_ts</code> "
        "já processado; na próxima leitura, use só itens com <code>visto_ts</code> maior.</p>"
        "</body></html>"
    )
    with open(caminho, "w", encoding="utf-8") as f:
        f.write(html)
