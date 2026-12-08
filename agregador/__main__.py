"""Ponto de entrada: python -m agregador --config config.yaml --saida public"""
from __future__ import annotations

import argparse
import os
import re
import sys
import time
from zoneinfo import ZoneInfo

import yaml

from .dedup import Deduplicador
from .fontes_rss import coletar_google, coletar_sites
from .fontes_x import coletar_x
from .saida import gravar_indice, gravar_json_feed, gravar_rss
from .webhooks import enviar_webhooks
from .util import agora_ts, formatar_data, gravar_json, ler_json, nova_sessao, sem_acentos

# itens que chegaram atrasados (ex.: Google Notícias indexou tarde) também entram no
# arquivo de 2 h, desde que publicados há no máximo este tempo
ATRASO_MAX_RECENTES_H = 12


def url_base() -> str:
    """URL do GitHub Pages, deduzida do repositório (ou da variável FEED_BASE_URL)."""
    if os.environ.get("FEED_BASE_URL"):
        return os.environ["FEED_BASE_URL"].rstrip("/") + "/"
    repo = os.environ.get("GITHUB_REPOSITORY", "")
    if "/" not in repo:
        return ""
    dono, nome = repo.split("/", 1)
    if nome.lower() == f"{dono.lower()}.github.io":
        return f"https://{dono.lower()}.github.io/"
    return f"https://{dono.lower()}.github.io/{nome}/"


def filtro_edicao(ed: dict):
    """Item entra se a fonte é de uma das regiões OU se o texto cita uma das palavras."""
    tiers = set(ed.get("tiers") or [1, 2])
    regioes = set(ed.get("regioes") or [])
    palavras = [sem_acentos(str(p)).lower() for p in ed.get("palavras") or [] if p]
    padrao = re.compile(r"\b(" + "|".join(re.escape(p) for p in palavras) + r")\b") if palavras else None

    def passa(i: dict) -> bool:
        if i.get("tier", 2) not in tiers:
            return False
        if i.get("regiao") in regioes:
            return True
        if padrao:
            texto = sem_acentos(f"{i.get('titulo', '')} {i.get('texto', '')}").lower()
            return bool(padrao.search(texto))
        return False
    return passa


def executar(caminho_config: str, pasta: str, sem_x: bool = False) -> dict:
    inicio = time.time()
    with open(caminho_config, encoding="utf-8") as f:
        cfg = yaml.safe_load(f) or {}
    g = cfg.setdefault("geral", {})
    tz = ZoneInfo(g.get("fuso_horario", "America/Sao_Paulo"))
    manter = int(g.get("manter_horas", 48)) * 3600
    recentes_h = float(g.get("recentes_horas", 2))
    os.makedirs(pasta, exist_ok=True)

    agora = agora_ts()
    limite = agora - manter
    estado = ler_json(os.path.join(pasta, "estado.json"), {})
    anterior = ler_json(os.path.join(pasta, "feed.json"), {}).get("itens", [])
    primeira_execucao = not anterior

    dedup = Deduplicador(int(g.get("similaridade_titulo", 90)), float(g.get("janela_dedup_horas", 12)))
    for it in sorted(anterior, key=lambda i: i.get("publicado_ts", 0)):
        if it.get("publicado_ts", 0) >= limite and it.get("id"):
            it.setdefault("visto_ts", it["publicado_ts"])
            dedup.carregar_existente(it)

    # ------------------------------------------------------------- coleta
    sessao = nova_sessao()
    itens_sites, st_sites = coletar_sites(sessao, cfg, agora)
    itens_google, st_google = coletar_google(sessao, cfg, agora)
    if sem_x:
        itens_x, st_x = [], {"tipo": "x", "ok": True, "observacao": "pulado (--sem-x)"}
    else:
        itens_x, st_x = coletar_x(sessao, cfg, estado, agora)

    # ------------------------------------------------------------- junção
    incluir_t2 = bool(g.get("incluir_tier2", True))
    coletados = [i for i in itens_x + itens_sites + itens_google
                 if i["publicado_ts"] >= limite and (incluir_t2 or i.get("tier", 2) == 1)]
    # RSS e X primeiro (link original); Google Notícias por último. Dentro de cada grupo,
    # o mais antigo primeiro: quando há duplicado, fica a versão publicada antes.
    coletados.sort(key=lambda i: (i["tipo"] == "google_noticias", i["publicado_ts"]))
    novos = 0
    for it in coletados:
        it["visto_ts"] = agora
        if dedup.adicionar(it):
            novos += 1

    itens = [i for i in dedup.itens
             if i["publicado_ts"] >= limite and (incluir_t2 or i.get("tier", 2) == 1)]
    itens.sort(key=lambda i: (i["publicado_ts"], i.get("visto_ts", 0)), reverse=True)

    corte_rec = agora - int(recentes_h * 3600)
    corte_atraso = agora - ATRASO_MAX_RECENTES_H * 3600
    recentes = [
        i for i in itens
        if i["publicado_ts"] >= corte_rec
        or (not primeira_execucao and i.get("visto_ts", 0) >= corte_rec and i["publicado_ts"] >= corte_atraso)
    ]

    # ------------------------------------------------------------- saída
    base = url_base()
    meta = {
        "titulo": g.get("titulo_feed", "Agregador de Notícias"),
        "descricao": "Feed único (X, sites e Google Notícias), sem duplicados, mais novo primeiro.",
        "site": base,
        "gerado_em": formatar_data(agora, tz),
        "gerado_ts": agora,
        "fuso_horario": str(tz),
        "janela_horas": manter // 3600,
    }
    gravar_json_feed(os.path.join(pasta, "feed.json"), itens, meta, tz)
    gravar_rss(os.path.join(pasta, "feed.xml"), itens, meta, tz, base + "feed.xml" if base else "")
    meta2 = {**meta, "janela_horas": recentes_h,
             "titulo": meta["titulo"] + f" — últimas {recentes_h:g} h"}
    gravar_json_feed(os.path.join(pasta, "ultimas-2h.json"), recentes, meta2, tz)
    gravar_rss(os.path.join(pasta, "ultimas-2h.xml"), recentes, meta2, tz, base + "ultimas-2h.xml" if base else "")
    tier1 = [i for i in recentes if i.get("tier", 2) == 1]
    meta3 = {**meta, "janela_horas": recentes_h,
             "titulo": meta["titulo"] + f" — tier 1, últimas {recentes_h:g} h"}
    gravar_json_feed(os.path.join(pasta, "tier1.json"), tier1, meta3, tz)
    gravar_rss(os.path.join(pasta, "tier1.xml"), tier1, meta3, tz, base + "tier1.xml" if base else "")
    # novos.json: só o tier 1 que entrou nesta rodada. A IA lê só isto (barato).
    anterior_ts = estado.get("ultima_execucao_ts")
    novos_t1 = [i for i in tier1 if i.get("visto_ts") == agora]
    meta_n = {**meta, "titulo": meta["titulo"] + " — novos nesta rodada",
              "execucao_anterior_ts": anterior_ts,
              "execucao_anterior_em": formatar_data(anterior_ts, tz) if anterior_ts else None}
    gravar_json_feed(os.path.join(pasta, "novos.json"), novos_t1, meta_n, tz)

    # edições (recortes por região/palavra), ex.: latam -> latam.json, latam.xml, latam-novos.json
    extras, resumo_ed = [], {}
    conjuntos = {"novos": tier1}
    for ed in cfg.get("edicoes") or []:
        nome = re.sub(r"[^a-z0-9_-]", "", str(ed.get("nome", "")).lower())
        if not nome:
            continue
        passa = filtro_edicao(ed)
        rec_ed = [i for i in recentes if passa(i)]
        nov_ed = [i for i in rec_ed if i.get("visto_ts") == agora]
        meta_e = {**meta, "janela_horas": recentes_h,
                  "titulo": meta["titulo"] + f" — {ed.get('descricao') or nome}"}
        gravar_json_feed(os.path.join(pasta, f"{nome}.json"), rec_ed, meta_e, tz)
        gravar_rss(os.path.join(pasta, f"{nome}.xml"), rec_ed, meta_e, tz, base + f"{nome}.xml" if base else "")
        gravar_json_feed(os.path.join(pasta, f"{nome}-novos.json"), nov_ed,
                         {**meta_n, "titulo": meta_e["titulo"] + " — novos nesta rodada"}, tz)
        extras += [(f"{nome}.json", f"edição {nome}, últimas 2 h ({len(rec_ed)} itens)"),
                   (f"{nome}-novos.json", f"edição {nome}, só o que entrou na última rodada ({len(nov_ed)} itens)")]
        resumo_ed[nome] = {"ultimas_2h": len(rec_ed), "novos": len(nov_ed)}
        conjuntos[nome] = rec_ed

    # envia só o que é novo para os robôs de IA (ex.: Grok Bot), se houver webhook configurado
    st_webhooks = enviar_webhooks(sessao, cfg, estado, agora, tz, conjuntos)

    gravar_indice(os.path.join(pasta, "index.html"), meta,
                  {"total": len(itens), "recentes": len(recentes), "tier1": len(tier1), "novos": len(novos_t1)},
                  "", extras)
    open(os.path.join(pasta, ".nojekyll"), "w").close()

    fontes = {"X": st_x, **dict(sorted(st_sites.items())), **dict(sorted(st_google.items()))}
    resumo = {
        "gerado_em": meta["gerado_em"],
        "gerado_ts": agora,
        "segundos": round(time.time() - inicio, 1),
        "itens_no_feed": len(itens),
        "itens_ultimas_2h": len(recentes),
        "itens_tier1_ultimas_2h": len(tier1),
        "novos_tier1_nesta_rodada": len(novos_t1),
        "edicoes": resumo_ed,
        "webhooks": st_webhooks,
        "novos_nesta_execucao": novos,
        "fontes_com_erro": sorted(n for n, s in fontes.items() if not s.get("ok")),
        "fontes": fontes,
    }
    gravar_json(os.path.join(pasta, "status.json"), resumo, compacto=False)
    estado["ultima_execucao_ts"] = agora
    estado["execucoes"] = estado.get("execucoes", 0) + 1
    gravar_json(os.path.join(pasta, "estado.json"), estado, compacto=False)
    return resumo


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description="Agregador de notícias -> feed JSON/RSS")
    p.add_argument("--config", default="config.yaml")
    p.add_argument("--saida", default="public", help="pasta onde ficam os arquivos publicados")
    p.add_argument("--sem-x", action="store_true", help="não lê o X (útil para testar sem chave)")
    a = p.parse_args(argv)
    r = executar(a.config, a.saida, a.sem_x)
    print(f"[ok] {r['itens_no_feed']} itens no feed, {r['novos_nesta_execucao']} novos, "
          f"{r['itens_ultimas_2h']} nas últimas 2 h, {r['segundos']} s")
    x = r["fontes"].get("X", {})
    if x.get("custo_execucao_usd") is not None:
        print(f"[X] {x.get('itens_lidos', 0)} posts, {x.get('chamadas', 0)} chamadas, "
              f"US$ {x['custo_execucao_usd']:.4f} nesta execução, ~US$ {x.get('custo_mes_estimado_usd', 0):.2f} no mês")
    for nome in r["fontes_com_erro"]:
        print(f"[aviso] {nome}: {'; '.join(r['fontes'][nome].get('erros', []))[:300]}")
    # Só falha a execução se nada funcionou (evita apagar o feed por um problema geral)
    if r["itens_no_feed"] == 0 and len(r["fontes_com_erro"]) == len(r["fontes"]):
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
