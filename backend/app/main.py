"""PeixeVision — API (FastAPI).

Executar:   cd backend && uvicorn app.main:app --host 0.0.0.0 --port 8000
Documentação interativa: http://localhost:8000/docs
Interface web:           http://localhost:8000/
"""
from __future__ import annotations

import base64
import binascii
import io
import json
import os
import sys
import zipfile
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

BACKEND = Path(__file__).resolve().parents[1]
RAIZ = BACKEND.parent
try:  # SDK instalado com `pip install -e ../sdk/python` (requirements.txt)
    import peixevision  # noqa: F401
except ImportError:  # fallback: usa o SDK direto do repositório
    sys.path.insert(0, str(RAIZ / "sdk" / "python"))

from peixevision import PeixeVision, hoje_local  # noqa: E402
from peixevision.classificador import abrir_imagem  # noqa: E402

from .banco import Banco  # noqa: E402
PASTA_MODELO = Path(os.getenv("PEIXEVISION_MODELO", BACKEND / "modelo"))
PASTA_DADOS = Path(os.getenv("PEIXEVISION_DADOS", BACKEND / "dados_app"))
def _arquivo_especies() -> Path:
    """Dossiês: os exportados com o modelo > dados/dossies.json > dados/especies.json (curados)."""
    if os.getenv("PEIXEVISION_ESPECIES"):
        return Path(os.environ["PEIXEVISION_ESPECIES"])
    for c in (PASTA_MODELO / "especies.json", RAIZ / "dados" / "dossies.json", RAIZ / "dados" / "especies.json"):
        if c.exists():
            return c
    return RAIZ / "dados" / "especies.json"


ARQ_ESPECIES = _arquivo_especies()
PASTA_FOTOS = PASTA_DADOS / "fotos"
PASTA_FOTOS.mkdir(parents=True, exist_ok=True)
TAMANHO_MAX = 12 * 1024 * 1024  # 12 MB

app = FastAPI(
    title="PeixeVision API",
    description="Identificação de espécies de peixes amazônicos por Visão Computacional — IFAM Parintins",
    version="1.0.0",
)
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])

pv = PeixeVision(PASTA_MODELO, ARQ_ESPECIES)  # SDK: toda a lógica de IA fica em sdk/python
classificador = pv.classificador
especies = pv.especies
banco = Banco(PASTA_DADOS / "historico.db")


def contempladas() -> list[str] | None:
    return classificador.classes if classificador.disponivel else None


# =========================================================================== #
# Sistema
# =========================================================================== #
@app.get("/api/saude", tags=["sistema"])
def saude():
    return {"status": "ok", "modelo_carregado": classificador.disponivel, "erro_modelo": classificador.erro,
            "versao_modelo": classificador.versao, "arquitetura": classificador.config.get("arquitetura"),
            "classes": classificador.classes, "data_local": hoje_local().isoformat()}


# =========================================================================== #
# Espécies
# =========================================================================== #
@app.get("/api/especies", tags=["espécies"])
def listar_especies():
    """Espécies cadastradas e se fazem parte do modelo atual."""
    c = contempladas()
    return {"aviso": especies.aviso, "fontes": especies.fontes, "culinaria_geral": pv.culinaria_geral,
            "especies": [especies.resumo(i, c) for i in especies.por_id]}


@app.get("/api/especies/{id_}", tags=["espécies"])
def obter_especie(id_: str):
    f = especies.ficha(id_, contempladas(), hoje_local())
    if f is None:
        raise HTTPException(404, "Espécie não encontrada")
    f["alertas"] = especies.alertas(id_, hoje_local())
    return f


@app.get("/api/especies/{id_}/foto", tags=["espécies"])
def foto_especie(id_: str):
    """Foto de referência (licença Creative Commons; autor em ficha['foto_referencia'])."""
    arq = pv.caminho_foto(id_)
    if not arq:
        raise HTTPException(404, "Sem foto de referência")
    return FileResponse(arq, media_type="image/jpeg")


# =========================================================================== #
# Identificação
# =========================================================================== #
async def _ler_imagem(request: Request) -> tuple[bytes, str | None]:
    tipo = request.headers.get("content-type", "")
    if tipo.startswith("multipart/form-data"):
        form = await request.form()
        arquivo = form.get("arquivo") or form.get("file") or form.get("imagem")
        if arquivo is None or not hasattr(arquivo, "read"):
            raise HTTPException(400, "Envie a foto no campo 'arquivo'.")
        return await arquivo.read(), (form.get("local") or None)
    try:
        corpo = await request.json()
    except json.JSONDecodeError:
        raise HTTPException(400, "Envie JSON {'imagem': '<base64>'} ou multipart com o campo 'arquivo'.")
    b64 = corpo.get("imagem") or corpo.get("image") or ""
    if "," in b64[:100]:
        b64 = b64.split(",", 1)[1]  # aceita data URL
    try:
        return base64.b64decode(b64, validate=False), corpo.get("local")
    except (binascii.Error, ValueError):
        raise HTTPException(400, "Base64 inválido.")


@app.post("/api/identificar", tags=["identificação"])
async def identificar(request: Request):
    """Recebe uma foto e retorna a espécie mais provável, a confiança calibrada,
    o top-3, o mapa de atenção (CAM), avisos sobre a foto e alertas de pesca.

    Aceita `multipart/form-data` (campo `arquivo`) ou JSON `{"imagem": "<base64>"}`.
    """
    if not classificador.disponivel:
        raise HTTPException(503, classificador.erro)
    dados, local = await _ler_imagem(request)
    if not dados:
        raise HTTPException(400, "Imagem vazia.")
    if len(dados) > TAMANHO_MAX:
        raise HTTPException(413, "Imagem muito grande (máx. 12 MB).")
    try:
        img = abrir_imagem(dados)
    except Exception:
        raise HTTPException(400, "Não foi possível abrir a imagem. Use JPG ou PNG.")

    r = pv.identificar(img)
    r.pop("probabilidades", None)
    especie_id = r["especie"]["id"] if r["especie"] else None
    id_registro = banco.inserir(especie_id, r["decisao"], r["confianca"], r["similaridade"], r["top3"],
                                r["avisos_imagem"], local, r["versao_modelo"], r["tempo_ms"])
    # guarda a foto (reduzida) para o histórico e para um eventual retreino
    copia = img.copy()
    copia.thumbnail((1024, 1024))
    copia.save(PASTA_FOTOS / f"{id_registro}.jpg", "JPEG", quality=88)
    mini = img.copy()
    mini.thumbnail((256, 256))
    mini.save(PASTA_FOTOS / f"{id_registro}_mini.jpg", "JPEG", quality=80)
    return {"id": id_registro, **r}


# =========================================================================== #
# Histórico e feedback
# =========================================================================== #
def _com_nome(reg: dict) -> dict:
    reg["nome_popular"] = especies.nome(reg["especie_id"]) if reg["especie_id"] else None
    if reg["decisao"] == "genero" and reg.get("top3"):
        reg["nome_popular"] = f"Gênero provável · {reg['top3'][0].get('nome_popular', '')}"
    reg["miniatura_url"] = f"/api/historico/{reg['id']}/imagem?miniatura=true"
    reg["imagem_url"] = f"/api/historico/{reg['id']}/imagem"
    return reg


@app.get("/api/historico", tags=["histórico"])
def historico(limite: int = 50, deslocamento: int = 0, especie: str | None = None):
    limite = max(1, min(limite, 200))
    return {"itens": [_com_nome(r) for r in banco.listar(limite, deslocamento, especie)]}


@app.get("/api/historico/{id_}", tags=["histórico"])
def historico_item(id_: int):
    r = banco.obter(id_)
    if not r:
        raise HTTPException(404, "Registro não encontrado")
    return _com_nome(r)


@app.get("/api/historico/{id_}/imagem", tags=["histórico"])
def historico_imagem(id_: int, miniatura: bool = False):
    arq = PASTA_FOTOS / (f"{id_}_mini.jpg" if miniatura else f"{id_}.jpg")
    if not arq.exists():
        raise HTTPException(404, "Imagem não encontrada")
    return FileResponse(arq, media_type="image/jpeg")


class Feedback(BaseModel):
    correto: bool
    especie_correta: str | None = None  # id da espécie, ou "outra" se não for nenhuma das cadastradas


@app.post("/api/historico/{id_}/feedback", tags=["histórico"])
def enviar_feedback(id_: int, fb: Feedback):
    """O usuário confirma ou corrige a identificação. Isso gera a métrica de
    acurácia em campo e alimenta o retreino do modelo."""
    if fb.especie_correta and fb.especie_correta != "outra" and fb.especie_correta not in especies.por_id:
        raise HTTPException(400, "Espécie desconhecida")
    if not banco.feedback(id_, fb.correto, None if fb.correto else fb.especie_correta):
        raise HTTPException(404, "Registro não encontrado")
    return {"ok": True}


@app.delete("/api/historico/{id_}", tags=["histórico"])
def apagar(id_: int):
    if not banco.apagar(id_):
        raise HTTPException(404, "Registro não encontrado")
    for nome in (f"{id_}.jpg", f"{id_}_mini.jpg"):
        (PASTA_FOTOS / nome).unlink(missing_ok=True)
    return {"ok": True}


@app.get("/api/estatisticas", tags=["histórico"])
def estatisticas():
    e = banco.estatisticas()
    e["por_especie"] = [{"id": k, "nome_popular": especies.nome(k), "total": v} for k, v in e["por_especie"].items()]
    for c in e["feedback"]["confusoes_mais_comuns"]:
        c["predita_nome"] = especies.nome(c["predita"]) if c["predita"] else "—"
        c["correta_nome"] = "Outra espécie" if c["correta"] == "outra" else especies.nome(c["correta"])
    return e


@app.get("/api/retreino/exportar", tags=["histórico"])
def exportar_retreino():
    """ZIP com as fotos rotuladas pelos usuários, no formato proprias/<classe>/,
    pronto para ser colocado em dados/ e usado em um novo treino."""
    buf = io.BytesIO()
    n = 0
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for item in banco.para_retreino():
            arq = PASTA_FOTOS / f"{item['id']}.jpg"
            if arq.exists():
                pasta = "ood" if item["rotulo"] == "outra" else item["rotulo"]
                z.write(arq, f"proprias/{pasta}/app_{item['id']}.jpg")
                n += 1
        z.writestr("LEIA-ME.txt", f"{n} fotos rotuladas pelos usuários do PeixeVision.\n"
                                  "Descompacte dentro da pasta dados/ e rode:\n"
                                  "python treinamento/baixar_dataset.py --so-proprias\n")
    buf.seek(0)
    return StreamingResponse(buf, media_type="application/zip",
                             headers={"Content-Disposition": "attachment; filename=peixevision_retreino.zip"})


# =========================================================================== #
# Modelo (transparência)
# =========================================================================== #
@app.get("/api/modelo", tags=["modelo"])
def info_modelo():
    """Configuração e métricas reais do modelo carregado (geradas no treino)."""
    met_arq = PASTA_MODELO / "metricas.json"
    metricas = json.loads(met_arq.read_text(encoding="utf-8")) if met_arq.exists() else None
    figuras = sorted(p.name for p in (PASTA_MODELO / "figuras").glob("*.png")) if (PASTA_MODELO / "figuras").exists() else []
    return {
        "carregado": classificador.disponivel,
        "erro": classificador.erro,
        "config": classificador.config,
        "especies_contempladas": [{"id": c, "nome_popular": especies.nome(c)} for c in classificador.classes],
        "metricas": metricas,
        "figuras": [{"nome": f, "url": f"/api/modelo/figuras/{f}"} for f in figuras],
    }


@app.get("/api/modelo/figuras/{nome}", tags=["modelo"])
def figura(nome: str):
    arq = (PASTA_MODELO / "figuras" / nome).resolve()
    if arq.parent != (PASTA_MODELO / "figuras").resolve() or not arq.exists():
        raise HTTPException(404, "Figura não encontrada")
    return FileResponse(arq)


# =========================================================================== #
# Interface web
# =========================================================================== #
app.mount("/", StaticFiles(directory=BACKEND / "static", html=True), name="web")
