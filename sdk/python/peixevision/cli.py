"""Linha de comando do SDK PeixeVision.

    peixevision identificar foto.jpg --modelo backend/modelo
    peixevision identificar pasta_de_fotos/ --modelo backend/modelo --csv resultados.csv
    peixevision especies
    peixevision especie tambaqui
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import sys
from pathlib import Path

from .sdk import PeixeVision, salvar_mapa

EXT = {".jpg", ".jpeg", ".png", ".webp"}


def _modelo_padrao() -> str:
    return os.getenv("PEIXEVISION_MODELO", "modelo")


def main(argv=None):
    ap = argparse.ArgumentParser(prog="peixevision", description="Identificação de peixes amazônicos (offline)")
    sub = ap.add_subparsers(dest="cmd", required=True)

    a = sub.add_parser("identificar", help="identifica uma foto ou todas as fotos de uma pasta")
    a.add_argument("entrada")
    a.add_argument("--modelo", default=_modelo_padrao(), help="pasta do modelo (padrão: $PEIXEVISION_MODELO ou ./modelo)")
    a.add_argument("--json", action="store_true", help="imprime o resultado completo em JSON")
    a.add_argument("--csv", help="salva os resultados de uma pasta em CSV")
    a.add_argument("--mapa", help="salva o mapa de atenção (CAM) neste arquivo .jpg (só para uma foto)")

    b = sub.add_parser("especies", help="lista as espécies")
    b.add_argument("--modelo", default=_modelo_padrao())
    c = sub.add_parser("especie", help="ficha de uma espécie")
    c.add_argument("id")
    c.add_argument("--modelo", default=_modelo_padrao())

    args = ap.parse_args(argv)
    pv = PeixeVision(args.modelo)

    if args.cmd == "especies":
        for e in pv.listar_especies():
            marca = "" if e["contemplada_pelo_modelo"] else "  (fora do modelo)"
            defeso = "  [EM DEFESO]" if e["em_defeso"] else ""
            print(f"{e['id']:<14}{e['nome_popular']:<22}{e['nome_cientifico']}{defeso}{marca}")
        return 0
    if args.cmd == "especie":
        f = pv.ficha(args.id)
        if f is None:
            print("Espécie não encontrada", file=sys.stderr)
            return 1
        print(json.dumps(f, ensure_ascii=False, indent=2))
        return 0

    if not pv.disponivel:
        print(pv.erro, file=sys.stderr)
        return 2
    entrada = Path(args.entrada)
    fotos = sorted(p for p in entrada.rglob("*") if p.suffix.lower() in EXT) if entrada.is_dir() else [entrada]
    linhas = []
    for foto in fotos:
        r = pv.identificar(foto, com_mapa=bool(args.mapa) or args.json)
        nome = r["especie"]["nome_popular"] if r["especie"] else "—"
        linhas.append({"arquivo": str(foto), "decisao": r["decisao"], "especie": nome,
                       "confianca": r["confianca"], "similaridade": r["similaridade"],
                       "top3": " | ".join(f"{t['nome_popular']} {t['confianca']:.0%}" for t in r["top3"])})
        if args.json:
            print(json.dumps(r, ensure_ascii=False, indent=2))
        else:
            print(f"{foto.name}: {r['decisao'].upper()} — {nome} ({r['confianca']:.1%}) · {r['mensagem']}")
            for al in r["alertas"]:
                print(f"   ! {al['texto']}")
            for av in r["avisos_imagem"]:
                print(f"   ~ {av}")
        if args.mapa and len(fotos) == 1:
            print("Mapa de atenção salvo em", salvar_mapa(r["mapa_atencao"], args.mapa))
    if args.csv:
        with open(args.csv, "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=list(linhas[0].keys()))
            w.writeheader()
            w.writerows(linhas)
        print("Resultados salvos em", args.csv)
    return 0


if __name__ == "__main__":
    sys.exit(main())
