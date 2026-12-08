"""Envia as notícias novas para robôs de IA (ex.: Grok Bot) por webhook.

Cada webhook guarda um cursor (o maior visto_ts já entregue). Assim:
  - cada notícia é entregue uma vez só, mesmo que uma rodada falhe;
  - se não houver nada novo, o robô nem é acionado (não gasta uso).
"""
from __future__ import annotations

import os
from datetime import datetime, time as dtime

from .util import formatar_data

MAX_TEXTO = 600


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


def item_enxuto(i: dict, tz) -> dict:
    """Só o que a IA precisa (menos texto = menos custo)."""
    texto = i.get("texto") or ""
    if len(texto) > MAX_TEXTO:
        texto = texto[: MAX_TEXTO - 1] + "…"
    out = {
        "tier": i.get("tier", 2),
        "fonte": i.get("fonte"),
        "autor": i.get("autor"),
        "titulo": i.get("titulo"),
        "texto": texto,
        "link": i.get("link"),
        "publicado_em": formatar_data(i["publicado_ts"], tz),
        "idioma": i.get("idioma"),
    }
    if i.get("regiao"):
        out["regiao"] = i["regiao"]
    if i.get("tambem_em"):
        out["tambem_em"] = sorted({e.get("autor") if e.get("fonte") == "X" else e.get("fonte")
                                   for e in i["tambem_em"]} - {None})
    return {k: v for k, v in out.items() if v not in (None, "", [])}


def enviar_webhooks(sessao, cfg: dict, estado: dict, agora: int, tz, conjuntos: dict) -> dict:
    status = {}
    est = estado.setdefault("webhooks", {})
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
            status[nome] = {"ok": True, "observacao": f"fora do horário ({w.get('horario')})"}
            continue
        intervalo = int(w.get("a_cada_minutos", 5)) * 60
        ultimo_ok = e.get("ultimo_ok_ts")
        if ultimo_ok and agora - ultimo_ok < intervalo - 60:
            status[nome] = {"ok": True, "observacao": "aguardando o intervalo mínimo entre envios"}
            continue

        cursor = e.get("ultimo_envio_ts")
        itens = [i for i in conjuntos.get(conteudo, []) if cursor is None or i.get("visto_ts", 0) > cursor]
        if not itens:
            e["ultimo_envio_ts"] = agora
            status[nome] = {"ok": True, "enviados": 0, "observacao": "nada novo: robô não acionado"}
            continue
        itens = sorted(itens, key=lambda i: i["publicado_ts"], reverse=True)[: int(w.get("max_itens", 25))]
        corpo = {
            "conteudo": conteudo,
            "gerado_em": formatar_data(agora, tz),
            "total": len(itens),
            "itens": [item_enxuto(i, tz) for i in itens],
        }
        cab = {"Content-Type": "application/json"}
        if chave:
            cab["Authorization"] = f"Bearer {chave}"
        erro = ""
        try:
            r = sessao.post(url, json=corpo, headers=cab, timeout=20)
            codigo = r.status_code
        except Exception as ex:  # noqa: BLE001
            codigo, r = None, None
            erro = f"{type(ex).__name__}"
        if codigo == 200:
            e["ultimo_envio_ts"] = agora
            e["ultimo_ok_ts"] = agora
            status[nome] = {"ok": True, "enviados": len(itens), "http": 200}
        else:
            # não avança o cursor: a próxima rodada tenta de novo, sem perder nada
            detalhe = (r.text[:200] if r is not None else erro)
            status[nome] = {"ok": False, "enviados": 0, "http": codigo, "erros": [f"HTTP {codigo}: {detalhe}"]}
    return status
