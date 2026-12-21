"""Base de conhecimento das espécies e regras de pesca (defeso)."""
from __future__ import annotations

import json
from datetime import date, timedelta
from pathlib import Path


def _data(md: str, ano: int) -> date:
    m, d = (int(x) for x in md.split("-"))
    return date(ano, m, d)


def situacao_defeso(regras: dict | None, hoje: date | None = None) -> dict:
    """Diz se a espécie está em defeso numa data. Lida com períodos que
    atravessam o ano (ex.: 01/10 a 31/03)."""
    hoje = hoje or date.today()
    defeso = (regras or {}).get("defeso")
    if not defeso:
        return {"tem_defeso": False, "em_defeso": False,
                "texto": "Sem período de defeso cadastrado para esta espécie."}
    for ano_ini in (hoje.year - 1, hoje.year):
        ini = _data(defeso["inicio"], ano_ini)
        fim = _data(defeso["fim"], ano_ini if defeso["fim"] >= defeso["inicio"] else ano_ini + 1)
        if ini <= hoje <= fim:
            faltam = (fim - hoje).days
            return {"tem_defeso": True, "em_defeso": True, "inicio": ini.isoformat(), "fim": fim.isoformat(),
                    "dias_restantes": faltam,
                    "texto": f"EM DEFESO até {fim:%d/%m/%Y} (faltam {faltam} dias). "
                             "A captura, o transporte e a venda são proibidos neste período."}
    prox = _data(defeso["inicio"], hoje.year)
    if prox < hoje:
        prox = _data(defeso["inicio"], hoje.year + 1)
    fim = _data(defeso["fim"], prox.year if defeso["fim"] >= defeso["inicio"] else prox.year + 1)
    return {"tem_defeso": True, "em_defeso": False, "inicio": prox.isoformat(), "fim": fim.isoformat(),
            "dias_ate_inicio": (prox - hoje).days,
            "texto": f"Fora do defeso. Próximo período: {prox:%d/%m/%Y} a {fim:%d/%m/%Y}."}


class BaseEspecies:
    def __init__(self, caminho: Path):
        self.caminho = Path(caminho)
        self.dados = json.loads(self.caminho.read_text(encoding="utf-8"))
        self.por_id = {e["id"]: e for e in self.dados["especies"]}

    @property
    def aviso(self) -> str:
        return self.dados.get("aviso", "")

    @property
    def fontes(self) -> list[str]:
        return self.dados.get("fontes_gerais", [])

    def nome(self, id_: str) -> str:
        return self.por_id.get(id_, {}).get("nome_popular", id_)

    def ficha(self, id_: str, contempladas: list[str] | None = None, hoje: date | None = None) -> dict | None:
        e = self.por_id.get(id_)
        if e is None:
            return None
        ficha = {k: v for k, v in e.items() if k != "taxons_inaturalist"}
        ficha["situacao_defeso"] = situacao_defeso(e.get("regras"), hoje)
        ficha["contemplada_pelo_modelo"] = contempladas is None or id_ in contempladas
        ficha["confundivel_com"] = [{"id": c, "nome_popular": self.nome(c)} for c in e.get("confundivel_com", [])]
        return ficha

    def resumo(self, id_: str, contempladas: list[str] | None = None) -> dict:
        e = self.por_id[id_]
        sd = situacao_defeso(e.get("regras"))
        return {"id": id_, "nome_popular": e.get("nome_popular", id_), "nome_cientifico": e.get("nome_cientifico", ""),
                "familia": e.get("familia", "—"), "nivel_identificacao": e.get("nivel_identificacao", "espécie"),
                "outros_nomes": e.get("outros_nomes", []),
                "em_defeso": sd["em_defeso"], "defeso": (e.get("regras") or {}).get("defeso"),
                "tem_receitas": bool((e.get("culinaria") or {}).get("receitas")),
                "dossie_curado": bool(e.get("caracteristicas")),
                "perto_de_parintins": e.get("registros_perto_de_parintins", 0) > 0,
                "tem_foto": bool(e.get("foto_referencia")),
                "contemplada_pelo_modelo": contempladas is None or id_ in contempladas}

    def alertas(self, id_: str, hoje: date | None = None) -> list[dict]:
        e = self.por_id.get(id_)
        if not e:
            return []
        out = []
        regras = e.get("regras") or {}
        sd = situacao_defeso(regras, hoje)
        if sd["em_defeso"]:
            out.append({"tipo": "defeso", "nivel": "alto", "texto": sd["texto"]})
        elif sd["tem_defeso"] and sd.get("dias_ate_inicio", 999) <= 30:
            out.append({"tipo": "defeso", "nivel": "medio",
                        "texto": f"O defeso começa em {sd['dias_ate_inicio']} dias ({sd['inicio'][8:10]}/{sd['inicio'][5:7]})."})
        if regras.get("tamanho_minimo_cm"):
            out.append({"tipo": "tamanho_minimo", "nivel": "medio",
                        "texto": f"Tamanho mínimo de captura: {regras['tamanho_minimo_cm']} cm. "
                                 "Peixes menores devem ser devolvidos à água."})
        status = (e.get("conservacao") or {}).get("status", "")
        if "Vulnerável" in status or "Em perigo" in status or "Criticamente" in status:
            out.append({"tipo": "conservacao", "nivel": "medio", "texto": f"Conservação: {status}."})
        if regras.get("observacao") and e["id"] == "pirarucu":
            out.append({"tipo": "regra", "nivel": "alto", "texto": regras["observacao"]})
        return out


def hoje_local() -> date:
    """Data no fuso do Amazonas (UTC-4), independentemente do servidor."""
    from datetime import datetime, timezone
    return (datetime.now(timezone.utc) - timedelta(hours=4)).date()
