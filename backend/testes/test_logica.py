"""Testes da lógica do backend sem precisar do modelo treinado.
Executar: cd backend && python -m pytest testes  (ou: python testes/test_logica.py)
"""
import io
import json
import sys
import tempfile
from datetime import date
from pathlib import Path

import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "sdk" / "python"))
from app.banco import Banco  # noqa: E402
from peixevision import FORA_DO_ESCOPO, GENERO, IDENTIFICADO, INCERTO, BaseEspecies, Classificador, PeixeVision  # noqa: E402
from peixevision import situacao_defeso  # noqa: E402

ESPECIES = Path(__file__).resolve().parents[2] / "dados" / "especies.json"


class SessaoFalsa:
    """Imita o onnxruntime.InferenceSession com saídas controladas."""

    def __init__(self, logits, emb):
        self.logits, self.emb = np.array(logits, np.float32), np.array(emb, np.float32)

    def run(self, nomes, entradas):
        x = entradas["imagem"]
        assert x.shape[1:] == (3, 224, 224) and x.dtype == np.float32
        b = x.shape[0]
        return [np.tile(self.logits, (b, 1)), np.ones((b, 4, 7, 7), np.float32), np.tile(self.emb, (b, 1))]


def _classificador(pasta, logits, emb):
    cfg = {"classes": ["a", "b", "c"], "temperatura": 1.0, "limiares": {"confianca": 0.6, "similaridade": 0.5}}
    (pasta / "config.json").write_text(json.dumps(cfg))
    np.save(pasta / "centroides.npy", np.eye(3, 4, dtype=np.float32))
    np.save(pasta / "pesos_fc.npy", np.ones((3, 4), np.float32))
    return Classificador(pasta, sessao=SessaoFalsa(logits, emb))


def test_decisoes():
    img = Image.new("RGB", (500, 300), (100, 140, 90))
    with tempfile.TemporaryDirectory() as d:
        d = Path(d)
        assert _classificador(d, [5, 0, 0], [1, 0, 0, 0]).classificar(img)["decisao"] == IDENTIFICADO
        assert _classificador(d, [5, 0, 0], [0, 1, 0, 0]).classificar(img)["decisao"] == INCERTO
        assert _classificador(d, [0.2, 0, 0], [0, 0, 0, 1]).classificar(img)["decisao"] == FORA_DO_ESCOPO
        r = _classificador(d, [5, 0, 0], [1, 0, 0, 0]).classificar(img)
        assert abs(sum(r["probabilidades"].values()) - 1) < 1e-5
        assert r["mapa_atencao"].startswith("data:image/jpeg;base64,")


def test_sdk_identificar():
    img = Image.new("RGB", (500, 300), (100, 140, 90))
    with tempfile.TemporaryDirectory() as d:
        d = Path(d)
        cfg = {"classes": ["tambaqui", "pirapitinga", "pacu"], "temperatura": 1.0,
               "limiares": {"confianca": 0.6, "similaridade": 0.5}}
        (d / "config.json").write_text(json.dumps(cfg))
        np.save(d / "centroides.npy", np.eye(3, 4, dtype=np.float32))
        np.save(d / "pesos_fc.npy", np.ones((3, 4), np.float32))
        pv = PeixeVision(d, sessao=SessaoFalsa([5, 1, 0], [1, 0, 0, 0]))
        r = pv.identificar(img, hoje=date(2026, 11, 7))
        assert r["decisao"] == IDENTIFICADO and r["especie"]["id"] == "tambaqui"
        assert r["top3"][1]["id"] == "pirapitinga"
        assert any(a["tipo"] == "defeso" for a in r["alertas"])
        buf = io.BytesIO()
        img.save(buf, "JPEG")
        assert pv.identificar(buf.getvalue())["decisao"] == IDENTIFICADO
        pv2 = PeixeVision(d, sessao=SessaoFalsa([0.1, 0, 0], [0, 0, 0, 1]))
        r2 = pv2.identificar(img)
        assert r2["decisao"] == FORA_DO_ESCOPO and r2["especie"] is None and r2["alertas"] == []


def test_nivel_genero():
    """Duas espécies do mesmo gênero dividem a probabilidade: a espécie fica incerta, o gênero não."""
    img = Image.new("RGB", (400, 400), (100, 140, 90))
    with tempfile.TemporaryDirectory() as d:
        d = Path(d)
        cfg = {"classes": ["tambaqui", "pacu", "tucunare"], "temperatura": 1.0,
               "limiares": {"confianca": 0.7, "similaridade": 0.5},
               "taxonomia": {"genero": ["Colossoma", "Colossoma", "Cichla"]}}
        (d / "config.json").write_text(json.dumps(cfg))
        np.save(d / "centroides.npy", np.array([[1, 0, 0, 0], [0.9, 0.1, 0, 0], [0, 0, 1, 0]], np.float32))
        np.save(d / "pesos_fc.npy", np.ones((3, 4), np.float32))
        pv = PeixeVision(d, sessao=SessaoFalsa([3, 3, 0], [1, 0, 0, 0]))
        r = pv.identificar(img, hoje=date(2026, 11, 7))
        assert r["decisao"] == GENERO and r["grupo"]["nome"] == "Colossoma", r["decisao"]
        assert r["especie"] is None and len(r["grupo"]["especies"]) == 2
        assert any("Tambaqui" in a["texto"] for a in r["alertas"])  # tambaqui em defeso em novembro


def test_copia_especies_sincronizada():
    raiz = Path(__file__).resolve().parents[2]
    assert (raiz / "dados" / "especies.json").read_text() == \
        (raiz / "sdk" / "python" / "peixevision" / "dados" / "especies.json").read_text(), \
        "rode: cp dados/especies.json sdk/python/peixevision/dados/"


def test_recorte_igual_torchvision():
    with tempfile.TemporaryDirectory() as d:
        c = _classificador(Path(d), [1, 0, 0], [1, 0, 0, 0])
        assert c.recortar(Image.new("RGB", (640, 480))).size == (224, 224)
        assert c.recortar(Image.new("RGB", (300, 900))).size == (224, 224)


def test_defeso_atravessa_ano():
    regra = {"defeso": {"inicio": "10-01", "fim": "03-31"}}
    assert situacao_defeso(regra, date(2026, 11, 7))["em_defeso"]
    assert situacao_defeso(regra, date(2027, 3, 31))["em_defeso"]
    assert not situacao_defeso(regra, date(2026, 4, 1))["em_defeso"]
    assert not situacao_defeso({"defeso": None}, date(2026, 1, 1))["tem_defeso"]


def test_base_especies():
    b = BaseEspecies(ESPECIES)
    assert len(b.por_id) == 20
    for e in b.por_id.values():
        for campo in ("nome_popular", "nome_cientifico", "familia", "caracteristicas", "habitat", "regras"):
            assert e.get(campo) is not None, (e["id"], campo)
        for c in e.get("confundivel_com", []):
            assert c in b.por_id


def test_banco():
    with tempfile.TemporaryDirectory() as d:
        db = Banco(Path(d) / "h.db")
        i = db.inserir("tambaqui", IDENTIFICADO, 0.9, 0.8, [], [], "Parintins", "v1", 50.0)
        db.inserir(None, FORA_DO_ESCOPO, 0.2, 0.1, [], [], None, "v1", 40.0)
        assert db.feedback(i, False, "pirapitinga")
        e = db.estatisticas()
        assert e["total"] == 2 and e["feedback"]["avaliadas"] == 1 and e["feedback"]["acuracia_em_campo"] == 0
        assert db.para_retreino() == [{"id": i, "rotulo": "pirapitinga"}]


if __name__ == "__main__":
    for nome, f in list(globals().items()):
        if nome.startswith("test_"):
            f()
            print("ok", nome)
