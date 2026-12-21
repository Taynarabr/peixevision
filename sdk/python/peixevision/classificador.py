"""Inferência do PeixeVision com ONNX Runtime.

Reproduz exatamente o pré-processamento usado na avaliação do treino
(treinamento/treinar.py): redimensiona o menor lado, recorta o centro,
normaliza com média/desvio do ImageNet e faz TTA com espelhamento.

Também calcula:
  * a confiança calibrada (softmax(logits / T));
  * a similaridade de cosseno do embedding com o centróide da classe;
  * a decisão identificado / incerto / fora do escopo;
  * o mapa de ativação de classe (CAM) para explicar a decisão.
"""
from __future__ import annotations

import base64
import io
import json
from pathlib import Path

import numpy as np
from PIL import Image, ImageOps

IDENTIFICADO, INCERTO, FORA_DO_ESCOPO = "identificado", "incerto", "fora_do_escopo"
GENERO = "genero"  # espécie incerta, mas o gênero é provável


def abrir_imagem(dados: bytes) -> Image.Image:
    img = Image.open(io.BytesIO(dados))
    img = ImageOps.exif_transpose(img)  # fotos de celular vêm "deitadas" sem isso
    return img.convert("RGB")


def _softmax(z: np.ndarray) -> np.ndarray:
    z = z - z.max()
    e = np.exp(z)
    return e / e.sum()


def _colormap_jet(x: np.ndarray) -> np.ndarray:
    """x em [0,1] -> RGB uint8 (aproximação do colormap 'jet')."""
    r = np.clip(1.5 - np.abs(4 * x - 3), 0, 1)
    g = np.clip(1.5 - np.abs(4 * x - 2), 0, 1)
    b = np.clip(1.5 - np.abs(4 * x - 1), 0, 1)
    return (np.stack([r, g, b], -1) * 255).astype(np.uint8)


def avaliar_qualidade(img: Image.Image) -> list[str]:
    """Verificações simples da foto, para orientar o usuário."""
    avisos = []
    if min(img.size) < 160:
        avisos.append("Imagem com resolução baixa; aproxime a câmera do peixe.")
    cinza = img.convert("L")
    cinza.thumbnail((512, 512))
    g = np.asarray(cinza, dtype=np.float32)
    brilho = float(g.mean())
    if brilho < 45:
        avisos.append("Foto muito escura; procure um lugar mais iluminado.")
    elif brilho > 215:
        avisos.append("Foto muito clara/estourada; evite luz direta do sol ou flash.")
    if g.shape[0] > 3 and g.shape[1] > 3:
        lap = (-4 * g[1:-1, 1:-1] + g[:-2, 1:-1] + g[2:, 1:-1] + g[1:-1, :-2] + g[1:-1, 2:])
        if float(lap.var()) < 40:
            avisos.append("A foto pode estar desfocada; segure firme e toque na tela para focar.")
    return avisos


class Classificador:
    def __init__(self, pasta: Path, sessao=None):
        self.pasta = Path(pasta)
        self.erro: str | None = None
        self.sessao = sessao
        self.config: dict = {}
        try:
            self.config = json.loads((self.pasta / "config.json").read_text(encoding="utf-8"))
            self.centroides = np.load(self.pasta / "centroides.npy").astype(np.float32)
            self.pesos_fc = np.load(self.pasta / "pesos_fc.npy").astype(np.float32)
            if self.sessao is None:
                import onnxruntime as ort
                opcoes = ort.SessionOptions()
                opcoes.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL
                self.sessao = ort.InferenceSession(str(self.pasta / "peixevision.onnx"), opcoes,
                                                   providers=["CPUExecutionProvider"])
        except FileNotFoundError as e:
            self.erro = (f"Modelo não encontrado ({Path(e.filename).name if e.filename else e}). "
                         "Treine com treinamento/treinar.py ou copie a pasta 'modelo' gerada no Colab "
                         "para backend/modelo/.")
        except Exception as e:  # pragma: no cover
            self.erro = f"Falha ao carregar o modelo: {e}"

    # ------------------------------------------------------------------ propriedades
    @property
    def disponivel(self) -> bool:
        return self.erro is None and self.sessao is not None

    @property
    def classes(self) -> list[str]:
        return self.config.get("classes", [])

    @property
    def versao(self) -> str:
        return self.config.get("versao_modelo", "-")

    # ------------------------------------------------------------------ pré-processamento
    def recortar(self, img: Image.Image) -> Image.Image:
        """Redimensiona o menor lado e recorta o centro (igual ao torchvision)."""
        alvo = int(self.config.get("redimensionar_para", 256))
        tam = int(self.config.get("tamanho_entrada", 224))
        w, h = img.size
        if w <= h:
            nw, nh = alvo, int(alvo * h / w)
        else:
            nw, nh = int(alvo * w / h), alvo
        img = img.resize((nw, nh), Image.BILINEAR)
        topo = int(round((nh - tam) / 2.0))
        esq = int(round((nw - tam) / 2.0))
        return img.crop((esq, topo, esq + tam, topo + tam))

    def tensor(self, recorte: Image.Image) -> np.ndarray:
        x = np.asarray(recorte, dtype=np.float32) / 255.0
        media = np.array(self.config.get("media", [0.485, 0.456, 0.406]), dtype=np.float32)
        desvio = np.array(self.config.get("desvio", [0.229, 0.224, 0.225]), dtype=np.float32)
        x = (x - media) / desvio
        return x.transpose(2, 0, 1)[None].astype(np.float32)  # 1 x 3 x H x W

    # ------------------------------------------------------------------ inferência
    def classificar(self, img: Image.Image, top_k: int = 3) -> dict:
        if not self.disponivel:
            raise RuntimeError(self.erro or "Modelo indisponível")
        recorte = self.recortar(img)
        x = self.tensor(recorte)
        if self.config.get("tta_espelhamento", True):
            x = np.concatenate([x, x[..., ::-1]], axis=0).copy()
        logits, mapas, emb = self.sessao.run(["logits", "mapas", "embedding"], {"imagem": x})
        T = float(self.config.get("temperatura", 1.0))
        logits_m = logits.mean(0)
        emb_m = emb.mean(0)

        prob = _softmax(logits_m / T)
        ordem = np.argsort(-prob)
        k = int(ordem[0])

        emb_n = emb_m / (np.linalg.norm(emb_m) + 1e-8)
        sims = self.centroides @ emb_n
        sim = float(sims[k])

        lim = self.config.get("limiares", {})
        lim_c = float(lim.get("confianca", 0.5))
        lim_s = float(lim.get("similaridade", 0.5))
        ok_c, ok_s = float(prob[k]) >= lim_c, sim >= lim_s
        if ok_c and ok_s:
            decisao = IDENTIFICADO
        elif ok_c or ok_s:
            decisao = INCERTO
        else:
            decisao = FORA_DO_ESCOPO

        grupo = None
        generos = (self.config.get("taxonomia") or {}).get("genero")
        if generos and decisao != IDENTIFICADO:
            soma, membros = {}, {}
            for i, g in enumerate(generos):
                soma[g] = soma.get(g, 0.0) + float(prob[i])
                membros.setdefault(g, []).append(i)
            g = max(soma, key=soma.get)
            lim_g = float(lim.get("genero", lim_c))
            if len(membros[g]) > 1 and soma[g] >= lim_g and float(sims[membros[g]].max()) >= lim_s * 0.85:
                decisao = GENERO
                grupo = {"genero": g, "confianca": soma[g],
                         "classes": [self.classes[i] for i in sorted(membros[g], key=lambda i: -prob[i])]}

        cam = self.mapa_ativacao(mapas[0], k)
        return {
            "decisao": decisao,
            "grupo": grupo,
            "indice": k,
            "classe": self.classes[k],
            "confianca": float(prob[k]),
            "similaridade": sim,
            "criterios": {"confianca_ok": ok_c, "similaridade_ok": ok_s,
                          "limiar_confianca": lim_c, "limiar_similaridade": lim_s},
            "top": [{"classe": self.classes[int(i)], "confianca": float(prob[int(i)]),
                     "similaridade": float(sims[int(i)])} for i in ordem[:top_k]],
            "probabilidades": {self.classes[i]: float(p) for i, p in enumerate(prob)},
            "mapa_atencao": self.sobrepor(recorte, cam),
        }

    # ------------------------------------------------------------------ explicabilidade
    def mapa_ativacao(self, mapas: np.ndarray, classe: int) -> np.ndarray:
        """CAM (Zhou et al., 2016): soma dos mapas da última convolução ponderada
        pelos pesos da camada linear para a classe prevista."""
        cam = np.tensordot(self.pesos_fc[classe], mapas, axes=([0], [0]))  # h x w
        cam = np.maximum(cam, 0)
        if cam.max() > 0:
            cam = cam / cam.max()
        return cam.astype(np.float32)

    @staticmethod
    def sobrepor(recorte: Image.Image, cam: np.ndarray, alfa: float = 0.55) -> str:
        cam_img = Image.fromarray((cam * 255).astype(np.uint8)).resize(recorte.size, Image.BICUBIC)
        c = np.asarray(cam_img, dtype=np.float32) / 255.0
        cor = _colormap_jet(c).astype(np.float32)
        base = np.asarray(recorte, dtype=np.float32)
        peso = (alfa * c)[..., None]
        out = (base * (1 - peso) + cor * peso).clip(0, 255).astype(np.uint8)
        buf = io.BytesIO()
        Image.fromarray(out).resize((336, 336), Image.BICUBIC).save(buf, "JPEG", quality=85)
        return "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode()
