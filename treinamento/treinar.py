#!/usr/bin/env python3
"""
PeixeVision — treino, avaliação e exportação do classificador de peixes amazônicos.

Técnica: transferência de aprendizado (transfer learning). Uma CNN pré-treinada no
ImageNet (EfficientNet-B0 por padrão) tem a "cabeça" trocada por uma camada linear
com as espécies do projeto e é ajustada (fine-tuning) em duas fases:
  fase 1 — só a cabeça é treinada (extrator congelado);
  fase 2 — a rede inteira é ajustada com taxa de aprendizado menor.

Além da acurácia, o script produz o que torna o sistema confiável na prática:
  * calibração por Temperature Scaling (Guo et al., 2017): a "confiança" exibida
    passa a refletir a probabilidade real de acerto;
  * detecção de "fora do escopo" (peixes que o modelo não conhece) combinando
    a probabilidade máxima (MSP) e a similaridade de cosseno com o centróide da
    classe no espaço de embeddings; avaliada com AUROC num conjunto separado;
  * mapa de ativação de classe (CAM, Zhou et al., 2016) — exportado junto com o
    modelo para o backend mostrar ONDE a rede "olhou";
  * comparação entre arquiteturas (ex.: EfficientNet-B0 × MobileNetV3 × ResNet-50).

Saídas (pasta --saida e cópia em --exportar-para):
  peixevision.onnx, config.json, centroides.npy, pesos_fc.npy, metricas.json,
  historico_treino.csv, predicoes_teste.csv, RESULTADOS.md e figuras/*.png

Uso:
  python treinamento/treinar.py                                   # EfficientNet-B0
  python treinamento/treinar.py --arquiteturas efficientnet_b0 mobilenet_v3_large resnet50
"""
from __future__ import annotations

import argparse
import copy
import csv
import json
import math
import random
import shutil
import time
from datetime import datetime
from pathlib import Path

import numpy as np
import torch
import torch.nn as nn
import torch.nn.functional as F
from PIL import Image, ImageOps
from torch.utils.data import DataLoader, Dataset
from torchvision import models, transforms

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from sklearn.metrics import (  # noqa: E402
    accuracy_score,
    confusion_matrix,
    precision_recall_fscore_support,
    roc_auc_score,
    top_k_accuracy_score,
)

RAIZ = Path(__file__).resolve().parents[1]
MEDIA = [0.485, 0.456, 0.406]
DESVIO = [0.229, 0.224, 0.225]
EXT_IMG = {".jpg", ".jpeg", ".png", ".webp"}


# =========================================================================== #
# Dados
# =========================================================================== #
def abrir_rgb(caminho) -> Image.Image:
    im = Image.open(caminho)
    im = ImageOps.exif_transpose(im)  # respeita a orientação da câmera do celular
    return im.convert("RGB")


class ImagensPeixe(Dataset):
    def __init__(self, itens: list[tuple[Path, int]], transform):
        self.itens = itens
        self.transform = transform

    def __len__(self):
        return len(self.itens)

    def __getitem__(self, i):
        caminho, rotulo = self.itens[i]
        return self.transform(abrir_rgb(caminho)), rotulo, i


def listar(pasta: Path, classes: list[str]) -> list[tuple[Path, int]]:
    itens = []
    for idx, c in enumerate(classes):
        d = pasta / c
        if d.exists():
            itens += [(p, idx) for p in sorted(d.iterdir()) if p.suffix.lower() in EXT_IMG]
    return itens


def transformacoes(tam: int):
    treino = transforms.Compose([
        transforms.RandomResizedCrop(tam, scale=(0.55, 1.0), ratio=(0.6, 1.66)),
        transforms.RandomHorizontalFlip(),
        transforms.RandomRotation(15),
        transforms.TrivialAugmentWide(),
        transforms.ToTensor(),
        transforms.Normalize(MEDIA, DESVIO),
        transforms.RandomErasing(p=0.2, scale=(0.02, 0.12)),
    ])
    avaliacao = transforms.Compose([
        # Mesmo pré-processamento do backend (backend/app/modelo.py)
        transforms.Resize(int(round(tam * 256 / 224))),
        transforms.CenterCrop(tam),
        transforms.ToTensor(),
        transforms.Normalize(MEDIA, DESVIO),
    ])
    return treino, avaliacao


# =========================================================================== #
# Modelo
# =========================================================================== #
class PeixeNet(nn.Module):
    """Extrator convolucional + pooling global + camada linear.

    Esse formato (GAP + Linear) permite calcular o CAM exatamente:
    CAM_c = sum_k w_ck * A_k, em que A_k são os mapas da última convolução.
    """

    def __init__(self, extrator: nn.Module, canais: int, n_classes: int, dropout: float = 0.3):
        super().__init__()
        self.features = extrator
        self.pool = nn.AdaptiveAvgPool2d(1)
        self.dropout = nn.Dropout(dropout)
        self.fc = nn.Linear(canais, n_classes)

    def forward(self, x, tudo: bool = False):
        mapas = self.features(x)
        emb = self.pool(mapas).flatten(1)
        logits = self.fc(self.dropout(emb))
        if tudo:
            return logits, mapas, emb
        return logits


class ParaExportar(nn.Module):
    def __init__(self, m: PeixeNet):
        super().__init__()
        self.m = m

    def forward(self, imagem):
        return self.m(imagem, tudo=True)


def construir(arq: str, n_classes: int) -> PeixeNet:
    base = models.get_model(arq, weights="DEFAULT")  # pesos pré-treinados no ImageNet
    if arq.startswith("efficientnet") or arq.startswith("mobilenet"):
        extrator = base.features
    elif arq.startswith("resnet") or arq.startswith("resnext"):
        extrator = nn.Sequential(base.conv1, base.bn1, base.relu, base.maxpool,
                                 base.layer1, base.layer2, base.layer3, base.layer4)
    elif arq.startswith("convnext"):
        # ConvNeXt usa LayerNorm antes da cabeça; mantemos só o extrator
        extrator = base.features
    else:
        raise ValueError(f"Arquitetura não suportada: {arq}")
    with torch.no_grad():
        canais = extrator(torch.zeros(1, 3, 224, 224)).shape[1]
    return PeixeNet(extrator, canais, n_classes)


# =========================================================================== #
# Treino
# =========================================================================== #
def uma_epoca(modelo, loader, criterio, otimizador, dispositivo, scaler, treinar: bool):
    modelo.train(treinar)
    perda_total, acertos, n = 0.0, 0, 0
    todos_y, todos_p = [], []
    contexto = torch.enable_grad() if treinar else torch.no_grad()
    with contexto:
        for x, y, _ in loader:
            x, y = x.to(dispositivo, non_blocking=True), y.to(dispositivo, non_blocking=True)
            with torch.autocast(device_type=dispositivo.type, enabled=dispositivo.type == "cuda"):
                logits = modelo(x)
                perda = criterio(logits, y)
            if treinar:
                otimizador.zero_grad(set_to_none=True)
                scaler.scale(perda).backward()
                scaler.unscale_(otimizador)
                nn.utils.clip_grad_norm_(modelo.parameters(), 2.0)
                scaler.step(otimizador)
                scaler.update()
            pred = logits.argmax(1)
            perda_total += perda.item() * y.size(0)
            acertos += (pred == y).sum().item()
            n += y.size(0)
            todos_y.append(y.cpu())
            todos_p.append(pred.cpu())
    y = torch.cat(todos_y).numpy()
    p = torch.cat(todos_p).numpy()
    f1 = precision_recall_fscore_support(y, p, average="macro", zero_division=0)[2]
    return perda_total / max(n, 1), acertos / max(n, 1), float(f1)


def treinar(arq, classes, itens_treino, itens_val, args, dispositivo, pasta_saida: Path):
    t_treino, t_aval = transformacoes(args.tam)
    dl_tr = DataLoader(ImagensPeixe(itens_treino, t_treino), batch_size=args.lote, shuffle=True,
                       num_workers=args.workers, pin_memory=True, drop_last=len(itens_treino) > args.lote)
    dl_va = DataLoader(ImagensPeixe(itens_val, t_aval), batch_size=args.lote, shuffle=False,
                       num_workers=args.workers, pin_memory=True)

    modelo = construir(arq, len(classes)).to(dispositivo)

    # Pesos por classe (base desbalanceada): inverso da frequência, normalizado
    freq = np.bincount([y for _, y in itens_treino], minlength=len(classes)).astype(float)
    pesos = torch.tensor(freq.sum() / (len(classes) * np.maximum(freq, 1)), dtype=torch.float32, device=dispositivo)
    criterio = nn.CrossEntropyLoss(weight=pesos, label_smoothing=0.1)
    criterio_val = nn.CrossEntropyLoss()
    scaler = torch.amp.GradScaler("cuda", enabled=dispositivo.type == "cuda")

    historico = []
    melhor_f1, melhor_estado, sem_melhora = -1.0, None, 0

    fases = [("cabeca", args.epocas_cabeca), ("ajuste_fino", args.epocas)]
    ckpt = pasta_saida / f"melhor_{arq}.pt"
    try:
        for fase, n_ep in fases:
            if n_ep <= 0:
                continue
            congelar = fase == "cabeca"
            for p in modelo.features.parameters():
                p.requires_grad = not congelar
            if congelar:
                otim = torch.optim.AdamW(modelo.fc.parameters(), lr=args.lr * 10, weight_decay=1e-4)
            else:
                otim = torch.optim.AdamW([
                    {"params": modelo.features.parameters(), "lr": args.lr},
                    {"params": modelo.fc.parameters(), "lr": args.lr * 10},
                ], weight_decay=1e-4)
            agendador = torch.optim.lr_scheduler.CosineAnnealingLR(otim, T_max=n_ep)
            sem_melhora = 0
            for ep in range(1, n_ep + 1):
                t0 = time.time()
                lt, at, ft = uma_epoca(modelo, dl_tr, criterio, otim, dispositivo, scaler, True)
                lv, av, fv = uma_epoca(modelo, dl_va, criterio_val, None, dispositivo, scaler, False)
                agendador.step()
                historico.append({"arquitetura": arq, "fase": fase, "epoca": len(historico) + 1,
                                  "perda_treino": lt, "acc_treino": at, "f1_treino": ft,
                                  "perda_val": lv, "acc_val": av, "f1_val": fv,
                                  "lr": otim.param_groups[0]["lr"], "segundos": time.time() - t0})
                marca = ""
                if fv > melhor_f1:
                    melhor_f1, melhor_estado, sem_melhora, marca = fv, copy.deepcopy(modelo.state_dict()), 0, " *"
                    torch.save({"arquitetura": arq, "classes": classes, "estado": melhor_estado}, ckpt)
                else:
                    sem_melhora += 1
                print(f"[{arq}] {fase:<11} ép {ep:>2}/{n_ep}  perda {lt:.3f}/{lv:.3f}  "
                      f"acc {at:.3f}/{av:.3f}  F1val {fv:.3f}  ({time.time()-t0:.0f}s){marca}")
                if fase == "ajuste_fino" and sem_melhora >= args.paciencia:
                    print(f"[{arq}] parada antecipada (sem melhora em {args.paciencia} épocas)")
                    break
    except (KeyboardInterrupt, RuntimeError) as e:
        # Interrupção ou erro da GPU no meio do treino: segue com os melhores pesos já obtidos
        if melhor_estado is None:
            raise
        print(f"\n[{arq}] treino interrompido ({type(e).__name__}: {str(e)[:200]}).")
        print(f"[{arq}] continuando com os melhores pesos até aqui (F1 val {melhor_f1:.3f}).\n")

    modelo.load_state_dict(melhor_estado)
    torch.save({"arquitetura": arq, "classes": classes, "estado": melhor_estado},
               pasta_saida / f"melhor_{arq}.pt")
    return modelo, historico, melhor_f1


# =========================================================================== #
# Inferência / avaliação
# =========================================================================== #
@torch.no_grad()
def inferir(modelo, itens, args, dispositivo, tta: bool = True):
    """Retorna logits, embeddings e rótulos. TTA = média com a imagem espelhada
    (o backend faz exatamente o mesmo)."""
    _, t_aval = transformacoes(args.tam)
    dl = DataLoader(ImagensPeixe(itens, t_aval), batch_size=args.lote, shuffle=False,
                    num_workers=args.workers)
    modelo.eval()
    L, E, Y = [], [], []
    for x, y, _ in dl:
        x = x.to(dispositivo)
        logits, _, emb = modelo(x, tudo=True)
        if tta:
            l2, _, e2 = modelo(torch.flip(x, dims=[3]), tudo=True)
            logits, emb = (logits + l2) / 2, (emb + e2) / 2
        L.append(logits.float().cpu())
        E.append(emb.float().cpu())
        Y.append(y)
    if not L:
        return np.zeros((0, len(modelo.fc.weight))), np.zeros((0, modelo.fc.in_features)), np.zeros(0, int)
    return torch.cat(L).numpy(), torch.cat(E).numpy(), torch.cat(Y).numpy()


def softmax(z, T=1.0):
    z = z / T
    z = z - z.max(1, keepdims=True)
    e = np.exp(z)
    return e / e.sum(1, keepdims=True)


def ajustar_temperatura(logits: np.ndarray, y: np.ndarray) -> float:
    lg = torch.tensor(logits, dtype=torch.float32)
    yt = torch.tensor(y, dtype=torch.long)
    log_t = torch.zeros(1, requires_grad=True)
    otim = torch.optim.LBFGS([log_t], lr=0.05, max_iter=300)

    def fechamento():
        otim.zero_grad()
        perda = F.cross_entropy(lg / log_t.exp(), yt)
        perda.backward()
        return perda

    otim.step(fechamento)
    return float(log_t.exp().item())


def ece(probs, y, n_bins=15):
    conf = probs.max(1)
    acerto = probs.argmax(1) == y
    bordas = np.linspace(0, 1, n_bins + 1)
    total, bins = 0.0, []
    for a, b in zip(bordas[:-1], bordas[1:]):
        m = (conf > a) & (conf <= b)
        if m.sum():
            total += m.mean() * abs(acerto[m].mean() - conf[m].mean())
            bins.append(((a + b) / 2, acerto[m].mean(), conf[m].mean(), int(m.sum())))
        else:
            bins.append(((a + b) / 2, np.nan, np.nan, 0))
    return float(total), bins


def normalizar(v):
    return v / (np.linalg.norm(v, axis=1, keepdims=True) + 1e-8)


def centroides(emb, y, n):
    en = normalizar(emb)
    c = np.stack([en[y == i].mean(0) if (y == i).any() else np.zeros(en.shape[1]) for i in range(n)])
    return normalizar(c).astype(np.float32)


def decidir(prob, sim, lim_conf, lim_sim):
    """0 = identificado, 1 = incerto, 2 = fora do escopo (mesma regra do backend)."""
    ok_c = prob.max(1) >= lim_conf
    ok_s = sim >= lim_sim
    return np.where(ok_c & ok_s, 0, np.where(ok_c | ok_s, 1, 2))


def medir_latencia(modelo, args, dispositivo_cpu=True, n=20):
    m = copy.deepcopy(modelo).cpu().eval()
    x = torch.randn(2, 3, args.tam, args.tam)  # 2 = imagem + espelhada (TTA)
    with torch.no_grad():
        for _ in range(3):
            m(x, tudo=True)
        t0 = time.perf_counter()
        for _ in range(n):
            m(x, tudo=True)
    return (time.perf_counter() - t0) / n * 1000


# =========================================================================== #
# Figuras
# =========================================================================== #
def fig_curvas(hist, caminho):
    ep = [h["epoca"] for h in hist]
    fig, ax = plt.subplots(1, 3, figsize=(15, 4))
    ax[0].plot(ep, [h["perda_treino"] for h in hist], label="treino")
    ax[0].plot(ep, [h["perda_val"] for h in hist], label="validação")
    ax[0].set_title("Perda")
    ax[1].plot(ep, [h["acc_treino"] for h in hist], label="treino")
    ax[1].plot(ep, [h["acc_val"] for h in hist], label="validação")
    ax[1].set_title("Acurácia")
    ax[2].plot(ep, [h["f1_treino"] for h in hist], label="treino")
    ax[2].plot(ep, [h["f1_val"] for h in hist], label="validação")
    ax[2].set_title("F1 macro")
    troca = next((h["epoca"] for h in hist if h["fase"] == "ajuste_fino"), None)
    for a in ax:
        a.set_xlabel("época")
        a.grid(alpha=0.3)
        a.legend()
        if troca:
            a.axvline(troca - 0.5, color="gray", ls="--", lw=1)
    fig.tight_layout()
    fig.savefig(caminho, dpi=130)
    plt.close(fig)


def fig_confusao(cm, nomes, caminho):
    cmn = cm / np.maximum(cm.sum(1, keepdims=True), 1)
    n = len(nomes)
    lado = 1.0 + 0.75 * n if n <= 25 else min(40, 4 + 0.28 * n)
    fig, ax = plt.subplots(figsize=(lado, lado * 0.92))
    im = ax.imshow(cmn, cmap="Blues", vmin=0, vmax=1)
    fonte = 9 if n <= 25 else max(4, 9 - n // 25)
    ax.set_xticks(range(n), nomes, rotation=90 if n > 25 else 45, ha="right" if n <= 25 else "center", fontsize=fonte)
    ax.set_yticks(range(n), nomes, fontsize=fonte)
    for i in range(n if n <= 25 else 0):
        for j in range(n):
            if cm[i, j]:
                ax.text(j, i, f"{cmn[i, j]:.2f}\n({cm[i, j]})", ha="center", va="center", fontsize=7,
                        color="white" if cmn[i, j] > 0.5 else "black")
    ax.set_xlabel("Predito")
    ax.set_ylabel("Real")
    ax.set_title("Matriz de confusão (teste) — normalizada por linha")
    fig.colorbar(im, ax=ax, fraction=0.046)
    fig.tight_layout()
    fig.savefig(caminho, dpi=130)
    plt.close(fig)


def fig_f1(nomes, prec, rec, f1, caminho):
    if len(nomes) > 25:  # muitas classes: barras horizontais do F1, ordenadas
        ordem = np.argsort(f1)
        fig, ax = plt.subplots(figsize=(8, max(6, 0.22 * len(nomes))))
        ax.barh(np.arange(len(nomes)), np.array(f1)[ordem], color="#2f7d4f")
        ax.set_yticks(np.arange(len(nomes)), [nomes[i] for i in ordem], fontsize=7)
        ax.set_xlim(0, 1)
        ax.set_xlabel("F1 (teste)")
        ax.grid(axis="x", alpha=0.3)
        ax.set_title("F1 por espécie (teste)")
        fig.tight_layout()
        fig.savefig(caminho, dpi=130)
        plt.close(fig)
        return
    x = np.arange(len(nomes))
    fig, ax = plt.subplots(figsize=(max(8, len(nomes) * 0.9), 4))
    ax.bar(x - 0.27, prec, 0.27, label="precisão")
    ax.bar(x, rec, 0.27, label="recall")
    ax.bar(x + 0.27, f1, 0.27, label="F1")
    ax.set_xticks(x, nomes, rotation=45, ha="right")
    ax.set_ylim(0, 1.05)
    ax.grid(axis="y", alpha=0.3)
    ax.legend()
    ax.set_title("Métricas por espécie (teste)")
    fig.tight_layout()
    fig.savefig(caminho, dpi=130)
    plt.close(fig)


def fig_confiabilidade(bins_antes, bins_depois, ece_a, ece_d, caminho):
    fig, ax = plt.subplots(1, 2, figsize=(10, 4.5))
    for a, bins, titulo, e in ((ax[0], bins_antes, "Antes da calibração", ece_a),
                              (ax[1], bins_depois, "Depois (Temperature Scaling)", ece_d)):
        centros = [b[0] for b in bins]
        acc = [0 if np.isnan(b[1]) else b[1] for b in bins]
        a.bar(centros, acc, width=1 / len(bins), edgecolor="k", alpha=0.7, label="acurácia observada")
        a.plot([0, 1], [0, 1], "r--", label="calibração perfeita")
        a.set_xlabel("confiança prevista")
        a.set_ylabel("acurácia")
        a.set_title(f"{titulo}\nECE = {e:.3f}")
        a.legend(loc="upper left")
    fig.tight_layout()
    fig.savefig(caminho, dpi=130)
    plt.close(fig)


def fig_ood(msp_in, msp_ood, sim_in, sim_ood, lim_c, lim_s, caminho):
    fig, ax = plt.subplots(1, 2, figsize=(11, 4))
    bins = np.linspace(0, 1, 30)
    ax[0].hist(msp_in, bins, alpha=0.6, density=True, label="espécies do modelo (teste)")
    ax[0].hist(msp_ood, bins, alpha=0.6, density=True, label="fora do escopo")
    ax[0].axvline(lim_c, color="k", ls="--", label=f"limiar {lim_c:.2f}")
    ax[0].set_title("Confiança calibrada (MSP)")
    ax[0].legend()
    b2 = np.linspace(min(sim_in.min(initial=0), sim_ood.min(initial=0)), 1, 30)
    ax[1].hist(sim_in, b2, alpha=0.6, density=True, label="espécies do modelo (teste)")
    ax[1].hist(sim_ood, b2, alpha=0.6, density=True, label="fora do escopo")
    ax[1].axvline(lim_s, color="k", ls="--", label=f"limiar {lim_s:.2f}")
    ax[1].set_title("Similaridade de cosseno com o centróide")
    ax[1].legend()
    fig.tight_layout()
    fig.savefig(caminho, dpi=130)
    plt.close(fig)


def fig_cobertura(prob, y, caminho):
    conf = prob.max(1)
    acerto = prob.argmax(1) == y
    ordem = np.argsort(-conf)
    cob = np.arange(1, len(y) + 1) / len(y)
    acc = np.cumsum(acerto[ordem]) / np.arange(1, len(y) + 1)
    fig, ax = plt.subplots(figsize=(6, 4))
    ax.plot(cob, acc)
    ax.set_xlabel("cobertura (fração de fotos respondidas)")
    ax.set_ylabel("acurácia nas fotos respondidas")
    ax.set_title("Cobertura × acurácia (rejeitando as menos confiantes)")
    ax.grid(alpha=0.3)
    fig.tight_layout()
    fig.savefig(caminho, dpi=130)
    plt.close(fig)


def fig_tsne(emb, y, nomes, caminho):
    from sklearn.manifold import TSNE
    if len(y) < 10:
        return
    z = TSNE(n_components=2, init="pca", perplexity=min(30, len(y) - 1), random_state=0).fit_transform(normalizar(emb))
    fig, ax = plt.subplots(figsize=(8, 7))
    cmap = plt.get_cmap("tab20")
    for i, n in enumerate(nomes):
        m = y == i
        ax.scatter(z[m, 0], z[m, 1], s=12, color=cmap(i % 20), label=n)
    if len(nomes) <= 20:
        ax.legend(markerscale=2, fontsize=8, loc="best")
    ax.set_title("t-SNE dos embeddings (teste)")
    ax.set_xticks([])
    ax.set_yticks([])
    fig.tight_layout()
    fig.savefig(caminho, dpi=130)
    plt.close(fig)


def fig_erros(itens, y, pred, conf, nomes, caminho, maximo=16):
    idx = np.where(y != pred)[0][:maximo]
    if len(idx) == 0:
        return
    cols = 4
    linhas = math.ceil(len(idx) / cols)
    fig, axs = plt.subplots(linhas, cols, figsize=(cols * 3, linhas * 3.2))
    axs = np.array(axs).reshape(-1)
    for a in axs:
        a.axis("off")
    for a, i in zip(axs, idx):
        im = abrir_rgb(itens[i][0])
        im.thumbnail((256, 256))
        a.imshow(im)
        a.set_title(f"real: {nomes[y[i]]}\npred: {nomes[pred[i]]} ({conf[i]:.0%})", fontsize=8)
    fig.suptitle("Exemplos de erros no teste")
    fig.tight_layout()
    fig.savefig(caminho, dpi=110)
    plt.close(fig)


def fig_comparativo(linhas, caminho):
    fig, ax = plt.subplots(1, 2, figsize=(11, 4))
    nomes = [l["arquitetura"] for l in linhas]
    ax[0].bar(nomes, [l["f1_macro_teste"] for l in linhas], color="#2e7d32")
    ax[0].set_title("F1 macro (teste)")
    ax[0].set_ylim(0, 1)
    ax[1].bar(nomes, [l["latencia_cpu_ms"] for l in linhas], color="#1565c0")
    ax[1].set_title("Latência CPU por foto (ms, com TTA)")
    for a in ax:
        a.tick_params(axis="x", rotation=20)
        a.grid(axis="y", alpha=0.3)
    fig.tight_layout()
    fig.savefig(caminho, dpi=130)
    plt.close(fig)


# =========================================================================== #
# Exportação
# =========================================================================== #
def exportar_onnx(modelo, caminho: Path, tam: int):
    m = ParaExportar(copy.deepcopy(modelo).cpu().eval())
    x = torch.randn(1, 3, tam, tam)
    kwargs = dict(input_names=["imagem"], output_names=["logits", "mapas", "embedding"],
                  dynamic_axes={"imagem": {0: "lote"}, "logits": {0: "lote"},
                                "mapas": {0: "lote"}, "embedding": {0: "lote"}},
                  opset_version=17)
    try:
        torch.onnx.export(m, x, str(caminho), dynamo=False, **kwargs)
    except TypeError:  # versões antigas do PyTorch não têm o parâmetro "dynamo"
        torch.onnx.export(m, x, str(caminho), **kwargs)
    # Verificação: ONNX Runtime deve reproduzir o PyTorch
    try:
        import onnxruntime as ort
        s = ort.InferenceSession(str(caminho), providers=["CPUExecutionProvider"])
        out = s.run(None, {"imagem": x.numpy()})
        with torch.no_grad():
            ref = m(x)
        dif = max(float(np.abs(out[i] - ref[i].numpy()).max()) for i in range(3))
        print(f"ONNX verificado com onnxruntime — diferença máxima: {dif:.2e}")
    except ImportError:
        print("onnxruntime não instalado; verificação do ONNX pulada (pip install onnxruntime)")


def escrever_resultados_md(met, caminho: Path):
    L = []
    L.append("# PeixeVision — Resultados do modelo\n")
    L.append(f"Gerado automaticamente por `treinamento/treinar.py` em {met['data']}.\n")
    L.append("## Base de dados\n")
    L.append("| Conjunto | Imagens |\n|---|---|")
    for k, v in met["n_imagens"].items():
        L.append(f"| {k} | {v} |")
    L.append("\n## Desempenho geral (conjunto de teste)\n")
    g = met["geral"]
    L.append("| Métrica | Valor |\n|---|---|")
    L.append(f"| Acurácia | {g['acuracia']:.2%} |")
    L.append(f"| Acurácia top-3 | {g['acuracia_top3']:.2%} |")
    L.append(f"| Acurácia top-5 | {g['acuracia_top5']:.2%} |")
    L.append(f"| Acurácia no nível de gênero | {g['acuracia_genero']:.2%} |")
    L.append(f"| Precisão (macro) | {g['precisao_macro']:.2%} |")
    L.append(f"| Recall (macro) | {g['recall_macro']:.2%} |")
    L.append(f"| F1-score (macro) | {g['f1_macro']:.2%} |")
    L.append(f"| F1-score (ponderado) | {g['f1_ponderado']:.2%} |")
    c = met["calibracao"]
    L.append(f"| ECE antes da calibração | {c['ece_antes']:.3f} |")
    L.append(f"| ECE depois (T = {c['temperatura']:.2f}) | {c['ece_depois']:.3f} |")
    L.append("\n## Por espécie\n")
    L.append("| Espécie | Precisão | Recall | F1 | Nº teste |\n|---|---|---|---|---|")
    for nome, v in met["por_classe"].items():
        L.append(f"| {nome} | {v['precisao']:.2%} | {v['recall']:.2%} | {v['f1']:.2%} | {v['suporte']} |")
    o = met.get("fora_do_escopo")
    if o:
        L.append("\n## Rejeição de peixes fora do escopo\n")
        L.append(f"Avaliado com {o['n_imagens']} fotos de peixes amazônicos que **não** são classes do modelo.\n")
        L.append("| Critério | AUROC |\n|---|---|")
        for k, v in o["auroc"].items():
            L.append(f"| {k} | {v:.3f} |")
        L.append("\n| Situação | Espécies do modelo (teste) | Fora do escopo |\n|---|---|---|")
        r_in, r_ood = o["decisao_teste"], o["decisao_ood"]
        for k in ("identificado", "incerto", "fora_do_escopo"):
            L.append(f"| {k} | {r_in[k]:.1%} | {r_ood[k]:.1%} |")
        L.append(f"\nAcurácia nas fotos marcadas como **identificado**: {o['acuracia_identificados']:.2%}")
    if met.get("comparativo"):
        L.append("\n## Comparação de arquiteturas\n")
        L.append("| Arquitetura | Parâmetros | F1 macro val | Acurácia teste | F1 macro teste | Latência CPU (ms) |\n|---|---|---|---|---|---|")
        for l in met["comparativo"]:
            L.append(f"| {l['arquitetura']} | {l['parametros']/1e6:.1f} M | {l['f1_macro_val']:.2%} | "
                     f"{l['acuracia_teste']:.2%} | {l['f1_macro_teste']:.2%} | {l['latencia_cpu_ms']:.0f} |")
    L.append("\n## Figuras\n")
    for f in met["figuras"]:
        L.append(f"![{f}](figuras/{f})")
    caminho.write_text("\n".join(L) + "\n", encoding="utf-8")


# =========================================================================== #
# Principal
# =========================================================================== #
def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dados", default=str(RAIZ / "dados" / "imagens"))
    ap.add_argument("--especies", default=str(RAIZ / "dados" / "especies.json"),
                    help="dossiês curados (usado se não houver catálogo)")
    ap.add_argument("--catalogo", default=str(RAIZ / "dados" / "catalogo.json"),
                    help="classes geradas por baixar_dataset.py")
    ap.add_argument("--dossies", default=str(RAIZ / "dados" / "dossies.json"),
                    help="dossiês gerados por gerar_dossies.py")
    ap.add_argument("--saida", default=str(RAIZ / "treinamento" / "saida"))
    ap.add_argument("--exportar-para", default=str(RAIZ / "backend" / "modelo"))
    ap.add_argument("--app-assets", default=str(RAIZ / "app" / "assets" / "modelo"),
                    help="onde copiar o modelo para rodar no celular ('' para não copiar)")
    ap.add_argument("--arquiteturas", nargs="+", default=["efficientnet_b0"],
                    help="ex.: efficientnet_b0 mobilenet_v3_large resnet50 efficientnet_v2_s convnext_tiny")
    ap.add_argument("--tam", type=int, default=224)
    ap.add_argument("--lote", type=int, default=32)
    ap.add_argument("--epocas-cabeca", type=int, default=3)
    ap.add_argument("--epocas", type=int, default=20)
    ap.add_argument("--lr", type=float, default=2e-4)
    ap.add_argument("--paciencia", type=int, default=5)
    ap.add_argument("--workers", type=int, default=2)
    ap.add_argument("--semente", type=int, default=42)
    ap.add_argument("--pular-treino", action="store_true",
                    help="reaproveita os pesos já treinados (saida/melhor_<arq>.pt) e só avalia/exporta")
    ap.add_argument("--retencao", type=float, default=0.95,
                    help="fração das fotos de validação que cada limiar deve aceitar")
    args = ap.parse_args()

    random.seed(args.semente)
    np.random.seed(args.semente)
    torch.manual_seed(args.semente)
    dispositivo = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    print("Dispositivo:", dispositivo)

    dados = Path(args.dados)
    arq_dossies = Path(args.dossies) if Path(args.dossies).exists() else Path(args.especies)
    cfg = json.loads(arq_dossies.read_text(encoding="utf-8"))
    info_dossie = {e["id"]: e for e in cfg["especies"]}
    if Path(args.catalogo).exists():
        candidatas = json.loads(Path(args.catalogo).read_text(encoding="utf-8"))["classes"]
    else:
        candidatas = [{"id": e["id"], "nome_cientifico": e["nome_cientifico"]} for e in cfg["especies"]]
    classes = [c["id"] for c in candidatas if listar(dados / "train", [c["id"]])]
    info_classe = {c["id"]: c for c in candidatas}
    nomes = {c: (info_dossie.get(c) or info_classe[c]).get("nome_popular") or info_classe[c].get("nome_cientifico", c)
             for c in classes}
    rotulos = [nomes[c] for c in classes]
    repetidos = {r for r in rotulos if rotulos.count(r) > 1}
    rotulos = [f"{r} ({info_classe[c].get('nome_cientifico', c)})" if r in repetidos else r for r, c in zip(rotulos, classes)]
    nomes = dict(zip(classes, rotulos))
    generos = [(info_classe[c].get("genero") or info_classe[c].get("nome_cientifico", c).split()[0]) for c in classes]
    familias = [(info_dossie.get(c) or {}).get("familia") or info_classe[c].get("familia") or "—" for c in classes]
    ausentes = [c["id"] for c in candidatas if c["id"] not in classes]
    if ausentes:
        print(f"{len(ausentes)} classes sem imagens de treino (ignoradas):", ausentes[:15])
    print(f"{len(classes)} classes; {len(set(generos))} gêneros; {len(set(familias))} famílias")
    if len(classes) < 2:
        raise SystemExit("São necessárias pelo menos 2 classes com imagens em dados/imagens/train/")

    tr, va, te = (listar(dados / s, classes) for s in ("train", "val", "test"))
    ood = [(p, -1) for p in sorted((dados / "ood").glob("*")) if p.suffix.lower() in EXT_IMG]
    print(f"Imagens — treino {len(tr)}, validação {len(va)}, teste {len(te)}, fora do escopo {len(ood)}")

    saida = Path(args.saida)
    figs = saida / "figuras"
    figs.mkdir(parents=True, exist_ok=True)

    # ---------------------------------------------------------- treino + comparação
    comparativo, historico_total = [], []
    melhor = None
    for arq in args.arquiteturas:
        ckpt = saida / f"melhor_{arq}.pt"
        if args.pular_treino and ckpt.exists():
            print(f"[{arq}] reaproveitando pesos de {ckpt}")
            dados_ckpt = torch.load(ckpt, map_location="cpu")
            if dados_ckpt.get("classes") != classes:
                raise SystemExit(f"As classes de {ckpt} são diferentes das atuais; treine de novo sem --pular-treino.")
            modelo = construir(arq, len(classes))
            modelo.load_state_dict(dados_ckpt["estado"])
            modelo = modelo.to(dispositivo)
            lg_va0, _, y_va0 = inferir(modelo, va, args, dispositivo, tta=False)
            f1_val = float(precision_recall_fscore_support(y_va0, lg_va0.argmax(1), average="macro", zero_division=0)[2])
            hist = []
            if (saida / "historico_treino.csv").exists():
                with (saida / "historico_treino.csv").open(encoding="utf-8") as f:
                    for h in csv.DictReader(f):
                        if h["arquitetura"] == arq:
                            hist.append({k: (v if k in ("arquitetura", "fase") else float(v)) for k, v in h.items()})
                for h in hist:
                    h["epoca"] = int(h["epoca"])
        else:
            if args.pular_treino:
                print(f"[{arq}] sem pesos salvos em {ckpt}; treinando")
            modelo, hist, f1_val = treinar(arq, classes, tr, va, args, dispositivo, saida)
        historico_total += hist
        lg_te, _, y_te = inferir(modelo, te, args, dispositivo)
        pred = lg_te.argmax(1)
        linha = {
            "arquitetura": arq,
            "parametros": sum(p.numel() for p in modelo.parameters()),
            "f1_macro_val": f1_val,
            "acuracia_teste": float(accuracy_score(y_te, pred)),
            "f1_macro_teste": float(precision_recall_fscore_support(y_te, pred, average="macro", zero_division=0)[2]),
            "latencia_cpu_ms": medir_latencia(modelo, args),
        }
        comparativo.append(linha)
        print("Resultado:", linha)
        # A escolha usa a VALIDAÇÃO (o teste fica só para relatar o resultado final)
        if melhor is None or f1_val > melhor[2]:
            melhor = (arq, modelo.cpu(), f1_val, hist)
        else:
            del modelo
        if dispositivo.type == "cuda":
            torch.cuda.empty_cache()

    arq, modelo, _, hist = melhor
    modelo = modelo.to(dispositivo)
    print(f"\nArquitetura escolhida: {arq}")

    if not historico_total:
        historico_total = [{"arquitetura": arq, "fase": "-", "epoca": 0}]
    if not hist:
        hist = [{"arquitetura": arq, "fase": "ajuste_fino", "epoca": 1, "perda_treino": 0, "perda_val": 0,
                 "acc_treino": 0, "acc_val": 0, "f1_treino": 0, "f1_val": 0}]
    with (saida / "historico_treino.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(historico_total[0].keys()))
        w.writeheader()
        w.writerows(historico_total)

    # ---------------------------------------------------------- calibração e centróides
    lg_tr, emb_tr, y_tr = inferir(modelo, tr, args, dispositivo)
    lg_va, emb_va, y_va = inferir(modelo, va, args, dispositivo)
    lg_te, emb_te, y_te = inferir(modelo, te, args, dispositivo)

    T = ajustar_temperatura(lg_va, y_va)
    cent = centroides(emb_tr, y_tr, len(classes))
    print(f"Temperatura ajustada: {T:.3f}")

    def sim_pred(emb, logits):
        return (normalizar(emb) * cent[logits.argmax(1)]).sum(1)

    p_va = softmax(lg_va, T)
    s_va = sim_pred(emb_va, lg_va)
    q = 1 - args.retencao
    lim_conf = float(np.quantile(p_va.max(1), q))
    lim_sim = float(np.quantile(s_va, q))
    print(f"Limiares: confiança ≥ {lim_conf:.3f} | similaridade ≥ {lim_sim:.3f}")

    # ---------------------------------------------------------- métricas de teste
    p_te_raw = softmax(lg_te, 1.0)
    p_te = softmax(lg_te, T)
    pred = p_te.argmax(1)
    prec, rec, f1, sup = precision_recall_fscore_support(y_te, pred, labels=range(len(classes)), zero_division=0)
    pm, rm, fm, _ = precision_recall_fscore_support(y_te, pred, average="macro", zero_division=0)
    fw = precision_recall_fscore_support(y_te, pred, average="weighted", zero_division=0)[2]
    cm = confusion_matrix(y_te, pred, labels=range(len(classes)))
    top3 = top_k_accuracy_score(y_te, p_te, k=min(3, len(classes)), labels=range(len(classes)))
    top5 = top_k_accuracy_score(y_te, p_te, k=min(5, len(classes)), labels=range(len(classes)))
    gen_arr = np.array(generos)
    acc_genero = float((gen_arr[pred] == gen_arr[y_te]).mean()) if len(y_te) else 0.0
    ece_a, bins_a = ece(p_te_raw, y_te)
    ece_d, bins_d = ece(p_te, y_te)

    met = {
        "data": datetime.now().strftime("%Y-%m-%d %H:%M"),
        "arquitetura": arq,
        "classes": classes,
        "n_imagens": {"treino": len(tr), "validação": len(va), "teste": len(te), "fora do escopo": len(ood)},
        "imagens_por_classe": {nomes[c]: {"treino": int((y_tr == i).sum()), "validação": int((y_va == i).sum()),
                                          "teste": int((y_te == i).sum())} for i, c in enumerate(classes)},
        "geral": {"acuracia": float(accuracy_score(y_te, pred)), "acuracia_top3": float(top3),
                  "acuracia_top5": float(top5), "acuracia_genero": acc_genero,
                  "precisao_macro": float(pm), "recall_macro": float(rm), "f1_macro": float(fm),
                  "f1_ponderado": float(fw)},
        "por_classe": {rotulos[i]: {"precisao": float(prec[i]), "recall": float(rec[i]), "f1": float(f1[i]),
                                    "suporte": int(sup[i])} for i in range(len(classes))},
        "matriz_confusao": {"rotulos": rotulos, "valores": cm.tolist()},
        "calibracao": {"temperatura": T, "ece_antes": ece_a, "ece_depois": ece_d},
        "limiares": {"confianca": lim_conf, "similaridade": lim_sim, "retencao_validacao": args.retencao},
        "comparativo": comparativo,
        "figuras": [],
    }

    # ---------------------------------------------------------- fora do escopo
    s_te = sim_pred(emb_te, lg_te)
    d_te = decidir(p_te, s_te, lim_conf, lim_sim)
    nomes_dec = ["identificado", "incerto", "fora_do_escopo"]
    if ood:
        lg_o, emb_o, _ = inferir(modelo, ood, args, dispositivo)
        p_o = softmax(lg_o, T)
        s_o = sim_pred(emb_o, lg_o)
        d_o = decidir(p_o, s_o, lim_conf, lim_sim)
        rot = np.r_[np.ones(len(p_te)), np.zeros(len(p_o))]

        def energia(lg):
            z = lg / T
            mx = z.max(1, keepdims=True)
            return (T * (mx[:, 0] + np.log(np.exp(z - mx).sum(1))))

        msp_all = np.r_[p_te.max(1), p_o.max(1)]
        sim_all = np.r_[s_te, s_o]
        en_all = np.r_[energia(lg_te), energia(lg_o)]
        comb = (msp_all - msp_all.mean()) / (msp_all.std() + 1e-8) + (sim_all - sim_all.mean()) / (sim_all.std() + 1e-8)
        ident = d_te == 0
        met["fora_do_escopo"] = {
            "n_imagens": len(ood),
            "auroc": {"Confiança (MSP)": float(roc_auc_score(rot, msp_all)),
                      "Energia (Liu et al., 2020)": float(roc_auc_score(rot, en_all)),
                      "Similaridade com centróide": float(roc_auc_score(rot, sim_all)),
                      "Combinado (MSP + similaridade)": float(roc_auc_score(rot, comb))},
            "decisao_teste": {n: float((d_te == i).mean()) for i, n in enumerate(nomes_dec)},
            "decisao_ood": {n: float((d_o == i).mean()) for i, n in enumerate(nomes_dec)},
            "acuracia_identificados": float((pred[ident] == y_te[ident]).mean()) if ident.any() else 0.0,
        }
        fig_ood(p_te.max(1), p_o.max(1), s_te, s_o, lim_conf, lim_sim, figs / "fora_do_escopo.png")
        met["figuras"].append("fora_do_escopo.png")
        print("Fora do escopo:", json.dumps(met["fora_do_escopo"], ensure_ascii=False, indent=1))

    # ---------------------------------------------------------- figuras
    fig_curvas(hist, figs / "curvas_treino.png")
    fig_confusao(cm, rotulos, figs / "matriz_confusao.png")
    fig_f1(rotulos, prec, rec, f1, figs / "metricas_por_especie.png")
    fig_confiabilidade(bins_a, bins_d, ece_a, ece_d, figs / "calibracao.png")
    fig_cobertura(p_te, y_te, figs / "cobertura_acuracia.png")
    fig_tsne(emb_te, y_te, rotulos, figs / "tsne_embeddings.png")
    fig_erros(te, y_te, pred, p_te.max(1), rotulos, figs / "exemplos_erros.png")
    met["figuras"] += ["curvas_treino.png", "matriz_confusao.png", "metricas_por_especie.png",
                       "calibracao.png", "cobertura_acuracia.png", "tsne_embeddings.png"]
    if (figs / "exemplos_erros.png").exists():
        met["figuras"].append("exemplos_erros.png")
    if len(comparativo) > 1:
        fig_comparativo(comparativo, figs / "comparativo_arquiteturas.png")
        met["figuras"].append("comparativo_arquiteturas.png")

    with (saida / "predicoes_teste.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["arquivo", "real", "predito", "confianca", "similaridade", "decisao"])
        for (p, _), yr, yp, c, s, d in zip(te, y_te, pred, p_te.max(1), s_te, d_te):
            w.writerow([str(Path(p).relative_to(RAIZ)) if str(p).startswith(str(RAIZ)) else str(p),
                        classes[yr], classes[yp], f"{c:.4f}", f"{s:.4f}", nomes_dec[d]])

    # ---------------------------------------------------------- exportação
    exportar_onnx(modelo, saida / "peixevision.onnx", args.tam)
    np.save(saida / "centroides.npy", cent)
    np.save(saida / "pesos_fc.npy", modelo.fc.weight.detach().cpu().numpy().astype(np.float32))
    config = {
        "versao_modelo": datetime.now().strftime("%Y%m%d-%H%M"),
        "arquitetura": arq,
        "classes": classes,
        "tamanho_entrada": args.tam,
        "redimensionar_para": int(round(args.tam * 256 / 224)),
        "media": MEDIA,
        "desvio": DESVIO,
        "temperatura": T,
        "limiares": {"confianca": lim_conf, "similaridade": lim_sim},
        "tta_espelhamento": True,
        "taxonomia": {"genero": generos, "familia": familias},
        "nomes": rotulos,
    }
    (saida / "config.json").write_text(json.dumps(config, ensure_ascii=False, indent=2), encoding="utf-8")
    (saida / "metricas.json").write_text(json.dumps(met, ensure_ascii=False, indent=2), encoding="utf-8")
    escrever_resultados_md(met, saida / "RESULTADOS.md")

    destino = Path(args.exportar_para)
    destino.mkdir(parents=True, exist_ok=True)
    for nome in ("peixevision.onnx", "config.json", "centroides.npy", "pesos_fc.npy", "metricas.json",
                 "RESULTADOS.md", "historico_treino.csv", "predicoes_teste.csv"):
        shutil.copy2(saida / nome, destino / nome)
    if (destino / "figuras").exists():
        shutil.rmtree(destino / "figuras")
    shutil.copytree(figs, destino / "figuras")
    # Pacote para o celular (SDK React Native) e cópia da base de espécies para o SDK Python
    from exportar_mobile import exportar as exportar_mobile
    app_assets = Path(args.app_assets) if args.app_assets else None
    exportar_mobile(destino, arq_dossies, app_assets)
    print(f"\nModelo e relatórios exportados para {destino}")
    print(json.dumps(met["geral"], indent=1))


if __name__ == "__main__":
    main()
