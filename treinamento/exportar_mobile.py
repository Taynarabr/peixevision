#!/usr/bin/env python3
"""
Prepara o "pacote do modelo" para rodar NO CELULAR (SDK React Native) e no SDK Python.

Gera, a partir da pasta do modelo treinado (backend/modelo):
  * modelo_mobile.json — classes, pré-processamento, temperatura, limiares, centróides,
    pesos da camada final (para o CAM), base de espécies e resumo das métricas;
  * copia peixevision.onnx e modelo_mobile.json para app/assets/modelo/;
  * copia dados/especies.json para a pasta do modelo (o SDK Python usa essa cópia).

Uso:
    python treinamento/exportar_mobile.py                       # padrões do repositório
    python treinamento/exportar_mobile.py --modelo backend/modelo --app app/assets/modelo

É chamado automaticamente no final de treinar.py. Não precisa de PyTorch.
"""
from __future__ import annotations

import argparse
import json
import shutil
from pathlib import Path

import numpy as np

RAIZ = Path(__file__).resolve().parents[1]


def _arredondar(matriz: np.ndarray, casas: int = 5) -> list:
    return np.round(matriz.astype(np.float64), casas).tolist()


def exportar(pasta_modelo: Path, arquivo_especies: Path, destino_app: Path | None) -> Path:
    pasta_modelo = Path(pasta_modelo)
    config = json.loads((pasta_modelo / "config.json").read_text(encoding="utf-8"))
    centroides = np.load(pasta_modelo / "centroides.npy")
    pesos = np.load(pasta_modelo / "pesos_fc.npy")
    especies = json.loads(Path(arquivo_especies).read_text(encoding="utf-8"))
    especies.pop("fora_do_escopo_para_avaliacao", None)
    for e in especies["especies"]:
        e.pop("taxons_inaturalist", None)
    especies_mobile = json.loads(json.dumps(especies))
    for e in especies_mobile["especies"]:
        e["ocorrencias"] = e.get("ocorrencias", [])[:150]  # menos pontos no celular

    metricas = None
    if (pasta_modelo / "metricas.json").exists():
        m = json.loads((pasta_modelo / "metricas.json").read_text(encoding="utf-8"))
        metricas = {k: m.get(k) for k in ("data", "arquitetura", "n_imagens", "geral", "por_classe",
                                           "calibracao", "limiares", "comparativo")}
        if m.get("fora_do_escopo"):
            metricas["fora_do_escopo"] = {k: m["fora_do_escopo"][k] for k in
                                          ("n_imagens", "auroc", "decisao_teste", "decisao_ood",
                                           "acuracia_identificados")}

    pacote = {
        "formato": "peixevision-mobile/1",
        "config": config,
        "centroides": _arredondar(centroides),
        "pesos_fc": _arredondar(pesos),
        "especies": especies_mobile,
        "metricas": metricas,
    }
    saida = pasta_modelo / "modelo_mobile.json"
    saida.write_text(json.dumps(pacote, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    (pasta_modelo / "especies.json").write_text(json.dumps(especies, ensure_ascii=False, indent=1), encoding="utf-8")
    # fotos de referência (créditos no dossiê de cada espécie)
    fotos_origem = Path(arquivo_especies).parent / "fotos_ref"
    fotos = sorted(fotos_origem.glob("*.jpg")) if fotos_origem.exists() else []
    if fotos:
        destino_fotos = pasta_modelo / "fotos_ref"
        destino_fotos.mkdir(exist_ok=True)
        for f in fotos:
            shutil.copy2(f, destino_fotos / f.name)
    print(f"modelo_mobile.json gerado ({saida.stat().st_size / 1024:.0f} KB)")

    if destino_app:
        destino_app = Path(destino_app)
        destino_app.mkdir(parents=True, exist_ok=True)
        shutil.copy2(pasta_modelo / "peixevision.onnx", destino_app / "peixevision.onnx")
        shutil.copy2(saida, destino_app / "modelo_mobile.json")
        # fotos no app: o Metro só empacota imagens com require() estático, então geramos um índice
        pasta_app_fotos = destino_app / "fotos"
        if pasta_app_fotos.exists():
            shutil.rmtree(pasta_app_fotos)
        pasta_app_fotos.mkdir()
        linhas = ["// Gerado por treinamento/exportar_mobile.py — não edite à mão.", "export default {"]
        for f in fotos:
            shutil.copy2(f, pasta_app_fotos / f.name)
            linhas.append(f"  {json.dumps(f.stem)}: require('./{f.name}'),")
        linhas.append("};")
        (pasta_app_fotos / "index.js").write_text("\n".join(linhas) + "\n", encoding="utf-8")
        tam = (destino_app / "peixevision.onnx").stat().st_size / 1e6
        print(f"Modelo copiado para o app: {destino_app} (peixevision.onnx = {tam:.1f} MB)")
    return saida


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--modelo", default=str(RAIZ / "backend" / "modelo"))
    padrao = RAIZ / "dados" / "dossies.json"
    ap.add_argument("--especies", default=str(padrao if padrao.exists() else RAIZ / "dados" / "especies.json"),
                    help="dossiês (dados/dossies.json) ou, na falta, dados/especies.json")
    ap.add_argument("--app", default=str(RAIZ / "app" / "assets" / "modelo"),
                    help="pasta de assets do app (use '' para não copiar)")
    a = ap.parse_args()
    exportar(Path(a.modelo), Path(a.especies), Path(a.app) if a.app else None)


if __name__ == "__main__":
    main()
