"""API de alto nível do SDK PeixeVision.

Exemplo:
    from peixevision import PeixeVision

    pv = PeixeVision("backend/modelo")          # pasta gerada pelo treino
    r = pv.identificar("foto_do_peixe.jpg")
    print(r["decisao"], r["especie"]["nome_popular"], r["confianca"])

Roda 100% local (CPU), sem servidor e sem internet.
"""
from __future__ import annotations

import time
from datetime import date
from pathlib import Path
from typing import Union

from PIL import Image, ImageOps

from .classificador import FORA_DO_ESCOPO, GENERO, IDENTIFICADO, INCERTO, Classificador, abrir_imagem, avaliar_qualidade
from .especies import BaseEspecies, hoje_local

Entrada = Union[str, Path, bytes, Image.Image]
ESPECIES_PADRAO = Path(__file__).with_name("dados") / "especies.json"


def carregar_imagem(entrada: Entrada) -> Image.Image:
    """Aceita caminho, bytes ou PIL.Image e devolve RGB com a orientação EXIF corrigida."""
    if isinstance(entrada, Image.Image):
        return ImageOps.exif_transpose(entrada).convert("RGB")
    if isinstance(entrada, (bytes, bytearray)):
        return abrir_imagem(bytes(entrada))
    return abrir_imagem(Path(entrada).read_bytes())


class PeixeVision:
    """Identificador de peixes amazônicos.

    Parâmetros
    ----------
    pasta_modelo : pasta com peixevision.onnx, config.json, centroides.npy e pesos_fc.npy
    arquivo_especies : base de conhecimento; por padrão usa <pasta_modelo>/especies.json
        e, se não existir, a cópia que acompanha o SDK.
    sessao : (opcional) sessão ONNX já criada — usado em testes.
    """

    def __init__(self, pasta_modelo: Union[str, Path], arquivo_especies: Union[str, Path, None] = None, sessao=None):
        pasta_modelo = Path(pasta_modelo)
        if arquivo_especies is None:
            candidato = pasta_modelo / "especies.json"
            arquivo_especies = candidato if candidato.exists() else ESPECIES_PADRAO
        self.classificador = Classificador(pasta_modelo, sessao=sessao)
        self.especies = BaseEspecies(Path(arquivo_especies))
        self.pasta_especies = Path(arquivo_especies).parent

    # ------------------------------------------------------------------ informações
    @property
    def disponivel(self) -> bool:
        return self.classificador.disponivel

    @property
    def erro(self):
        return self.classificador.erro

    @property
    def classes(self) -> list[str]:
        return self.classificador.classes

    @property
    def versao(self) -> str:
        return self.classificador.versao

    def listar_especies(self) -> list[dict]:
        c = self.classes if self.disponivel else None
        return [self.especies.resumo(i, c) for i in self.especies.por_id]

    def caminho_foto(self, id_especie: str) -> Path | None:
        """Arquivo da foto de referência da espécie (licença CC; crédito em ficha['foto_referencia'])."""
        ref = (self.especies.por_id.get(id_especie) or {}).get("foto_referencia")
        if not ref:
            return None
        arq = self.pasta_especies / ref["arquivo"]
        return arq if arq.exists() else None

    @property
    def culinaria_geral(self) -> dict:
        return self.especies.dados.get("culinaria_geral", {})

    def ficha(self, id_especie: str, hoje: date | None = None) -> dict | None:
        hoje = hoje or hoje_local()
        f = self.especies.ficha(id_especie, self.classes if self.disponivel else None, hoje)
        if f is not None:
            f["alertas"] = self.especies.alertas(id_especie, hoje)
        return f

    # ------------------------------------------------------------------ identificação
    def identificar(self, imagem: Entrada, hoje: date | None = None, top_k: int = 3,
                    com_mapa: bool = True) -> dict:
        """Classifica a foto e devolve um dicionário pronto para exibir.

        Campos: decisao (identificado | incerto | fora_do_escopo), mensagem, especie (ficha ou None),
        confianca, similaridade, criterios, top3, mapa_atencao (data URL JPEG), avisos_imagem,
        alertas, versao_modelo, tempo_ms.
        """
        if not self.disponivel:
            raise RuntimeError(self.erro or "Modelo indisponível")
        img = carregar_imagem(imagem)
        t0 = time.perf_counter()
        r = self.classificador.classificar(img, top_k=top_k)
        tempo_ms = (time.perf_counter() - t0) * 1000
        hoje = hoje or hoje_local()

        top = [{"id": t["classe"], "nome_popular": self.especies.nome(t["classe"]),
                "nome_cientifico": self.especies.por_id.get(t["classe"], {}).get("nome_cientifico", ""),
                "confianca": round(t["confianca"], 4), "similaridade": round(t["similaridade"], 4)}
               for t in r["top"]]
        especie_id = r["classe"] if r["decisao"] in (IDENTIFICADO, INCERTO) else None
        grupo, alertas = None, self.especies.alertas(r["classe"], hoje) if especie_id else []
        if r["decisao"] == GENERO:
            membros = r["grupo"]["classes"]
            grupo = {"nivel": "gênero", "nome": r["grupo"]["genero"], "confianca": round(r["grupo"]["confianca"], 4),
                     "especies": [{"id": c, "nome_popular": self.especies.nome(c),
                                   "confianca": round(r["probabilidades"].get(c, 0.0), 4)} for c in membros]}
            for c in membros:
                for a in self.especies.alertas(c, hoje):
                    if a["tipo"] == "defeso" and a["nivel"] == "alto":
                        alertas.append({**a, "texto": f"{self.especies.nome(c)}: {a['texto']}"})
        return {
            "decisao": r["decisao"],
            "grupo": grupo,
            "mensagem": self.mensagem(r["decisao"], top, grupo),
            "especie": self.especies.ficha(r["classe"], self.classes, hoje) if especie_id else None,
            "confianca": round(r["confianca"], 4),
            "similaridade": round(r["similaridade"], 4),
            "criterios": r["criterios"],
            "top3": top,
            "probabilidades": r["probabilidades"],
            "mapa_atencao": r["mapa_atencao"] if com_mapa else None,
            "avisos_imagem": avaliar_qualidade(img),
            "alertas": alertas,
            "versao_modelo": self.versao,
            "tempo_ms": round(tempo_ms, 1),
        }

    @staticmethod
    def mensagem(decisao: str, top: list[dict], grupo: dict | None = None) -> str:
        nome1 = top[0]["nome_popular"] if top else ""
        if decisao == GENERO and grupo:
            nomes = ", ".join(e["nome_popular"] for e in grupo["especies"][:3])
            return (f"Não deu para separar a espécie, mas o peixe é provavelmente do gênero {grupo['nome']} "
                    f"({grupo['confianca']:.0%}). Espécies possíveis: {nomes}.")
        if decisao == IDENTIFICADO:
            return f"Espécie identificada: {nome1}."
        if decisao == INCERTO:
            nome2 = top[1]["nome_popular"] if len(top) > 1 else ""
            return (f"Resultado incerto: o mais provável é {nome1}"
                    + (f", mas pode ser {nome2}" if nome2 else "")
                    + ". Tente outra foto com o peixe inteiro, de lado e bem iluminado.")
        return ("Este peixe não parece ser uma das espécies contempladas pelo modelo. "
                "Veja as mais parecidas, mas não as considere uma identificação.")


def salvar_mapa(data_url: str, destino: Union[str, Path]) -> Path:
    """Grava o mapa de atenção (data URL) num arquivo JPEG."""
    import base64
    destino = Path(destino)
    destino.write_bytes(base64.b64decode(data_url.split(",", 1)[1]))
    return destino


__all__ = ["PeixeVision", "carregar_imagem", "salvar_mapa", "IDENTIFICADO", "INCERTO", "FORA_DO_ESCOPO", "GENERO"]
