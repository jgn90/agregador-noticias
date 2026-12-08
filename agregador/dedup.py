"""Remoção de duplicados: mesmo id, mesmo link ou manchete quase igual."""
from __future__ import annotations

from rapidfuzz import fuzz, process

from .util import normalizar_link, normalizar_titulo, numeros

MIN_PALAVRAS_FUZZY = 6      # textos curtos só são comparados de forma exata
MAX_TAMBEM_EM = 10


class Deduplicador:
    def __init__(self, similaridade: int = 90, janela_horas: float = 12):
        self.similaridade = similaridade
        self.janela = int(janela_horas * 3600)
        self.itens: list[dict] = []
        self.por_id: dict[str, dict] = {}
        self.por_link: dict[str, dict] = {}
        self.por_titulo: dict[str, dict] = {}
        # índice para comparação aproximada
        self._textos: list[str] = []
        self._refs: list[tuple[dict, frozenset, str]] = []

    # ------------------------------------------------------------ índice
    def _indexar(self, item: dict) -> None:
        self.por_id[item["id"]] = item
        lk = normalizar_link(item.get("link", ""))
        if lk:
            self.por_link.setdefault(lk, item)
        for extra in item.get("tambem_em", []):
            if extra.get("id"):
                self.por_id.setdefault(extra["id"], item)
            lk2 = normalizar_link(extra.get("link", ""))
            if lk2:
                self.por_link.setdefault(lk2, item)
        norm = normalizar_titulo(item.get("titulo") or item.get("texto", ""))
        if len(norm.split()) >= 3:
            self.por_titulo.setdefault(norm, item)
        if len(norm.split()) >= MIN_PALAVRAS_FUZZY:
            self._textos.append(norm)
            self._refs.append((item, numeros(norm), item.get("autor", "")))

    def carregar_existente(self, item: dict) -> None:
        """Item que já estava no feed (já deduplicado em execuções anteriores)."""
        self.itens.append(item)
        self._indexar(item)

    # ------------------------------------------------------------ busca
    def _achar_duplicado(self, item: dict) -> dict | None:
        if item["id"] in self.por_id:
            return self.por_id[item["id"]]
        lk = normalizar_link(item.get("link", ""))
        if lk and lk in self.por_link:
            return self.por_link[lk]
        norm = normalizar_titulo(item.get("titulo") or item.get("texto", ""))
        if len(norm.split()) >= 3 and norm in self.por_titulo:
            alvo = self.por_titulo[norm]
            if self._pode_fundir(item, alvo, numeros(norm), numeros(norm)):
                return alvo
        if len(norm.split()) < MIN_PALAVRAS_FUZZY or not self._textos:
            return None
        nums = numeros(norm)
        candidatos = process.extract(
            norm, self._textos, scorer=fuzz.token_sort_ratio,
            score_cutoff=self.similaridade, limit=10,
        )
        for texto, _score, idx in candidatos:
            alvo, nums_alvo, _ = self._refs[idx]
            proporcao = len(norm) / max(1, len(texto))
            if not 0.75 <= proporcao <= 1.33:
                continue
            if self._pode_fundir(item, alvo, nums, nums_alvo):
                return alvo
        return None

    def _pode_fundir(self, item: dict, alvo: dict, nums: frozenset, nums_alvo: frozenset) -> bool:
        # números diferentes = notícias diferentes (ex.: "CPI 0,3%" x "núcleo do CPI 0,2%")
        if nums != nums_alvo:
            return False
        if abs(item["publicado_ts"] - alvo["publicado_ts"]) > self.janela:
            return False
        # posts de uma mesma conta do X são mantidos: a conta escolheu publicar os dois
        if item.get("tipo") == "x" and alvo.get("tipo") == "x" and item.get("autor") == alvo.get("autor"):
            return False
        return True

    # ------------------------------------------------------------ inclusão
    def adicionar(self, item: dict) -> bool:
        """Devolve True se o item é novo; False se for duplicado (e anota no original)."""
        alvo = self._achar_duplicado(item)
        if alvo is None:
            self.itens.append(item)
            self._indexar(item)
            return True
        if alvo is not item and alvo["id"] != item["id"]:
            extras = alvo.setdefault("tambem_em", [])
            links = {normalizar_link(e.get("link", "")) for e in extras}
            links.add(normalizar_link(alvo.get("link", "")))
            lk = normalizar_link(item.get("link", ""))
            if lk not in links and len(extras) < MAX_TAMBEM_EM:
                extras.append({"id": item["id"], "fonte": item["fonte"],
                               "autor": item.get("autor", ""), "link": item.get("link", "")})
            self.por_id.setdefault(item["id"], alvo)
            if lk:
                self.por_link.setdefault(lk, alvo)
            if not alvo.get("imagem") and item.get("imagem"):
                alvo["imagem"] = item["imagem"]
            if item.get("tier", 2) < alvo.get("tier", 2):
                alvo["tier"] = item["tier"]
            if item.get("regiao") and not alvo.get("regiao"):
                alvo["regiao"] = item["regiao"]
        return False
