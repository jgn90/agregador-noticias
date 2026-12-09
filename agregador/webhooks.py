"""Envia as notícias novas para robôs de IA (ex.: Grok Bot) por webhook.

- Lote normal a cada `a_cada_minutos`; as notícias urgentes (contas e fontes
  listadas em `urgentes_contas` / `urgentes_fontes`) vão na rodada seguinte,
  sem esperar o lote.
- Cada notícia é entregue uma vez só, mesmo que uma rodada falhe.
- Sem notícia nova, o robô nem é acionado (não gasta uso).
- Itens enxutos (texto curto, sem repetir o título) e envios divididos em
  partes quando passam do tamanho máximo, para o robô ler tudo.
"""
from __future__ import annotations

import json
import os
from datetime import datetime, time as dtime

from .relevancia import Relevancia
from .util import formatar_data


def dentro_do_horario(faixa: str, agora: int, tz) -> bool:
    if not faixa:
        return True
    try:
        ini_s, fim_s = [p.strip() for p in str(faixa).split("-", 1)]
        ini = dtime(*map(int, ini_s.split(":")))
        fim = dtime(*map(int, fim_s.split(":")))
    except (ValueError, TypeError):
        return True
    t = datetime.fromtimestamp(agora, tz).time()
    if ini <= fim:
        return ini <= t <= fim
    return t >= ini or t <= fim          # faixa que vira a meia-noite (ex.: 22:00-06:00)


def _cortar(texto: str, limite: int) -> str:
    texto = texto or ""
    if len(texto) <= limite:
        return texto
    return texto[: limite - 1].rsplit(" ", 1)[0] + "…"


def item_enxuto(i: dict, tz, max_texto: int = 500, urgente: bool = False) -> dict:
    """Só o que a IA precisa (menos texto = menos custo e nada cortado)."""
    titulo = (i.get("titulo") or "").strip()
    texto = (i.get("texto") or "").strip()
    # posts do X: o título é a primeira linha do texto -> manda só o texto
    if titulo and texto and texto.startswith(titulo.rstrip("…").strip()[:60]):
        titulo = ""
    link = i.get("link") or ""
    if "news.google.com" in link:     # link de redirecionamento, longo e sem informação
        link = ""
    out = {
        "tier": i.get("tier", 2),
        "urgente": True if urgente else None,
        "fonte": i.get("fonte"),
        "autor": i.get("autor") if i.get("autor") != i.get("fonte") else None,
        "titulo": _cortar(titulo, 200),
        "texto": _cortar(texto, max_texto),
        "link": link,
        "publicado_em": formatar_data(i["publicado_ts"], tz)[:16],
        "idioma": i.get("idioma"),
        "regiao": i.get("regiao"),
    }
    if i.get("tambem_em"):
        out["tambem_em"] = sorted({e.get("autor") if e.get("fonte") == "X" else e.get("fonte")
                                   for e in i["tambem_em"]} - {None})
    return {k: v for k, v in out.items() if v not in (None, "", [])}


def _partes(itens: list, max_itens: int, max_chars: int) -> list[list]:
    partes, atual, tam = [], [], 0
    for it in itens:
        n = len(json.dumps(it, ensure_ascii=False)) + 1
        if atual and (len(atual) >= max_itens or tam + n > max_chars):
            partes.append(atual)
            atual, tam = [], 0
        atual.append(it)
        tam += n
    if atual:
        partes.append(atual)
    return partes


def enviar_webhooks(sessao, cfg: dict, estado: dict, agora: int, tz, conjuntos: dict) -> dict:
    status = {}
    est = estado.setdefault("webhooks", {})
    rel = Relevancia(cfg.get("relevancia"))
    for w in cfg.get("webhooks") or []:
        nome = str(w.get("nome") or "webhook")
        conteudo = str(w.get("conteudo") or "novos")
        e = est.setdefault(nome, {})
        url = os.environ.get(str(w.get("segredo_url") or ""), "").strip()
        chave = os.environ.get(str(w.get("segredo_chave") or ""), "").strip()
        if not url:
            status[nome] = {"ok": True, "observacao": f"desligado: segredo {w.get('segredo_url')} vazio"}
            continue
        if not dentro_do_horario(w.get("horario"), agora, tz):
            e["ultimo_envio_ts"] = agora     # fora do horário: não acumula para depois
            e["enviados_ids"] = []
            status[nome] = {"ok": True, "observacao": f"fora do horário ({w.get('horario')})"}
            continue

        intervalo = int(w.get("a_cada_minutos", 5)) * 60
        ultimo_lote = e.get("ultimo_lote_ts") or e.get("ultimo_ok_ts")
        hora_do_lote = not ultimo_lote or agora - ultimo_lote >= intervalo - 60
        contas_urg = {str(c).lstrip("@").lower() for c in w.get("urgentes_contas") or []}
        fontes_urg = {str(f) for f in w.get("urgentes_fontes") or []}

        def urgente(i):
            return ((i.get("tipo") == "x" and str(i.get("autor", "")).lstrip("@").lower() in contas_urg)
                    or i.get("fonte") in fontes_urg)

        cursor = e.get("ultimo_envio_ts")
        ja = set(e.get("enviados_ids") or [])
        pendentes = [i for i in conjuntos.get(conteudo, [])
                     if (cursor is None or i.get("visto_ts", 0) > cursor) and i["id"] not in ja]
        candidatos = pendentes if hora_do_lote else [i for i in pendentes if urgente(i)]
        tipo = "lote" if hora_do_lote else "urgentes"
        filtrar = w.get("filtrar", True)
        lote = [i for i in candidatos if not filtrar or rel.relevante(i, sempre=urgente(i))]
        descartados = len(candidatos) - len(lote)
        # as melhores primeiro: urgente, tier 1, confirmada por outras fontes, termos de mercado
        lote.sort(key=lambda i: (-rel.pontos(i, urgente(i)), -i["publicado_ts"]))
        lote = lote[: int(w.get("max_itens_por_lote", 10))]

        if not lote:
            if hora_do_lote:
                e["ultimo_envio_ts"], e["ultimo_lote_ts"], e["enviados_ids"] = agora, agora, []
            elif candidatos:
                e["enviados_ids"] = sorted(ja | {i["id"] for i in candidatos})   # urgentes irrelevantes
            obs = ("nada relevante: lote não enviado" if candidatos else "nada novo") if hora_do_lote \
                else "aguardando o próximo lote (nenhuma urgente relevante)"
            status[nome] = {"ok": True, "enviados": 0, "descartados_pelo_filtro": descartados, "observacao": obs}
            continue
        max_texto = int(w.get("max_caracteres_texto", 500))
        enxutos = [(i["id"], item_enxuto(i, tz, max_texto, urgente(i))) for i in lote]
        partes = _partes(enxutos, int(w.get("max_itens", 25)), int(w.get("max_caracteres_por_envio", 8000)))
        cab = {"Content-Type": "application/json"}
        if chave:
            cab["Authorization"] = f"Bearer {chave}"

        enviados, erro = 0, ""
        for n, parte in enumerate(partes, 1):
            corpo = {"conteudo": conteudo, "tipo": tipo, "gerado_em": formatar_data(agora, tz),
                     "parte": f"{n}/{len(partes)}", "total": len(parte), "itens": [x for _, x in parte]}
            try:
                r = sessao.post(url, json=corpo, headers=cab, timeout=20)
                codigo, detalhe = r.status_code, r.text[:200]
            except Exception as ex:  # noqa: BLE001
                codigo, detalhe = None, type(ex).__name__
            if codigo != 200:
                erro = f"HTTP {codigo}: {detalhe}"
                break
            ja.update(i for i, _ in parte)     # entregue: não manda de novo
            enviados += len(parte)

        if erro:
            e["enviados_ids"] = sorted(ja)    # o que faltou vai na próxima rodada
            status[nome] = {"ok": False, "tipo": tipo, "enviados": enviados, "erros": [erro]}
            continue
        if hora_do_lote:
            e["ultimo_envio_ts"], e["ultimo_lote_ts"], e["enviados_ids"] = agora, agora, []
        else:   # urgentes: as que ficaram fora do top também não voltam no lote
            e["enviados_ids"] = sorted(ja | {i["id"] for i in candidatos})
        e["ultimo_ok_ts"] = agora
        status[nome] = {"ok": True, "tipo": tipo, "enviados": enviados, "descartados_pelo_filtro": descartados,
                        "fora_do_top": max(0, len(candidatos) - descartados - enviados),
                        "partes": len(partes), "http": 200}
    return status
