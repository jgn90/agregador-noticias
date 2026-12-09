"""Filtro de relevância e ranking das notícias enviadas ao robô de IA.

Entra: mercado, economia, política do Brasil e dos EUA, geopolítica,
tecnologia e cripto. Sai: regional, institucional, celebridade e esporte.
As palavras extras ficam no config.yaml (bloco "relevancia").
"""
from __future__ import annotations

import re

from .util import sem_acentos

INCLUIR = [
    # mercado e economia (pt)
    "mercado", "bolsa", "ibovespa", "b3", "acoes", "dolar", "cambio", "juros", "selic", "copom",
    "inflac", "ipca", "igp", "pib", "recessao", "desemprego", "emprego", "caged", "banco central",
    "tesouro", "divida", "fiscal", "arcabouco", "orcamento", "imposto", "tribut", "reforma",
    "petroleo", "petrobras", "mineradora", "minerio", "commodit", "ouro", "soja", "agronegocio",
    "exporta", "importa", "tarifa", "balanca comercial", "investid", "credito", "bancos", "lucro",
    "balanco", "dividend", "fusao", "aquisic", "privatiz", "estatal", "economia", "economic",
    "energ", "gas natural", "natural gas", "precos", "prices", "fundos", "fii", "investir",
    "investimento", "big tech", "frete",
    # política Brasil e EUA (pt)
    "congresso", "camara dos deputados", "senado", "stf", "supremo", "planalto", "governo federal",
    "presidente", "ministro", "ministerio", "pec", "projeto de lei", "votac", "eleic",
    "trump", "casa branca", "estados unidos", "eua",
    # geopolítica (pt)
    "china", "russia", "ucrania", "israel", "irania", "teera", "gaza", "guerra", "otan", "sancoes", "geopolit",
    "opep", "venezuela", "argentina", "mexico",
    # tecnologia e cripto (pt)
    "tecnolog", "inteligencia artificial", "semicondut", "chip", "chips", "nvidia", "apple", "microsoft",
    "google", "alphabet", "amazon", "meta", "tesla", "openai", "anthropic", "cripto", "bitcoin",
    "btc", "ethereum", "stablecoin", "blockchain", "etf",
    # inglês
    "market", "stock", "shares", "s&p", "nasdaq", "dow jones", "treasur", "yield", "bond", "bonds", "rate", "rates",
    "fed", "federal reserve", "fomc", "powell", "inflation", "cpi", "ppi", "pce", "gdp", "jobs", "payroll",
    "unemployment", "earnings", "revenue", "guidance", "ipo", "merger", "acquisition", "oil",
    "crude", "opec", "gold", "dollar", "yen", "euro", "yuan", "tariff", "trade", "sanction",
    "ukraine", "iran", "war", "nato", "white house", "congress", "senate", "election", "tech", "technolog",
    "artificial intelligence", "semiconductor", "crypto", "ecb", "boj", "pboc", "bank", "banks", "banking", "economy", "debt", "deficit",
    "brazil", "latin america",
]

EXCLUIR = [
    # esporte
    "futebol", "campeonato", "brasileirao", "libertadores", "copa do mundo", "selecao brasileira",
    "jogador", "escalacao", "torcida", "nba", "nfl", "mlb", "formula 1", "olimpiad", "tenista",
    "ufc", "soccer", "basketball", "baseball", "super bowl", "world cup", "olympic",
    # celebridade e entretenimento
    "celebridade", "famos", "bbb", "big brother", "novela", "cantor", "cantora", "atriz", "ator", "atores",
    "festival", "carnaval", "reality", "influenciador", "celebrity", "actor", "actress", "singer",
    "box office", "grammy", "oscar", "kardashian",
    # regional
    "prefeitura", "prefeito", "prefeita", "vereador", "camara municipal", "assembleia legislativa",
    "deputado estadual", "deputada estadual", "secretaria municipal", "transito",
    # institucional
    "concurso publico", "inscricoes abertas", "abre inscric", "seminario", "palestra", "homenagem",
    "sessao solene", "workshop", "premiacao", "rota turistica", "turismo",
    "vacinacao", "campanha de conscientizacao", "horoscopo",
    # crime e polícia locais
    "misdemeanor", "felony", "stabbing", "homicid", "assassinato", "preso em flagrante",
    "policia militar", "boletim de ocorrencia",
]

FORTES = [
    "juros", "selic", "copom", "fed", "fomc", "powell", "inflac", "inflation", "ipca", "cpi",
    "payroll", "pib", "gdp", "dolar", "dollar", "ibovespa", "tarifa", "tariff", "petroleo", "oil",
    "opec", "opep", "bitcoin", "guerra", "war", "sancoes", "sanction", "recessao", "recession",
]


def _padrao(termos) -> re.Pattern | None:
    termos = [sem_acentos(str(t)).lower() for t in termos if str(t).strip()]
    if not termos:
        return None
    # termos curtos (até 4 letras) só valem como palavra inteira: "war" não pega "warning"
    partes = [re.escape(t) + (r"(?![a-z0-9])" if len(t) <= 4 else "") for t in (x.strip() for x in termos)]
    return re.compile(r"(?<![a-z0-9])(" + "|".join(partes) + ")")


class Relevancia:
    def __init__(self, cfg_rel: dict | None):
        cfg_rel = cfg_rel or {}
        self.incluir = _padrao(INCLUIR + list(cfg_rel.get("incluir_extra") or []))
        self.excluir = _padrao(EXCLUIR + list(cfg_rel.get("excluir_extra") or []))
        self.fortes = _padrao(FORTES)

    @staticmethod
    def _texto(i: dict) -> str:
        return " " + sem_acentos(f"{i.get('titulo', '')} {i.get('texto', '')}").lower() + " "

    def relevante(self, i: dict, sempre: bool = False) -> bool:
        t = self._texto(i)
        if self.excluir and self.excluir.search(t):
            return False
        return sempre or bool(self.incluir and self.incluir.search(t))

    def pontos(self, i: dict, urgente: bool) -> float:
        t = self._texto(i)
        fortes = len(set(self.fortes.findall(t))) if self.fortes else 0
        return ((3 if urgente else 0) + (2 if i.get("tier") == 1 else 0)
                + min(3, len(i.get("tambem_em") or [])) + min(3, fortes))
