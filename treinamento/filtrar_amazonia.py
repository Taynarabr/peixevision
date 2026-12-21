#!/usr/bin/env python3
"""
PeixeVision — limpa uma base JÁ BAIXADA, mantendo só espécies da bacia amazônica (Amazon Fish).

Use quando a base foi montada sem o filtro do Amazon Fish (aparecem espécies marinhas, como
salemas, bodiões e tainhas). Remove as classes e as fotos "fora do escopo" que não constam na
lista e atualiza dados/catalogo.json e dados/creditos.csv. Depois rode gerar_dossies.py.

Uso:
    python treinamento/filtrar_amazonia.py --amazonfish-csv GeneralDistribution2022_v2.csv
    python treinamento/filtrar_amazonia.py              # tenta baixar a lista do Figshare
"""
from __future__ import annotations

import argparse
import csv
import json
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from baixar_dataset import AVISO_AMAZONFISH, carregar_amazonfish  # noqa: E402

RAIZ = Path(__file__).resolve().parents[1]


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--amazonfish-csv")
    ap.add_argument("--simular", action="store_true", help="só mostra o que seria removido")
    args = ap.parse_args()

    dados = RAIZ / "dados"
    nativas = carregar_amazonfish(dados / "amazonfish_especies.txt", args.amazonfish_csv)
    if not nativas:
        raise SystemExit(AVISO_AMAZONFISH)

    cat = json.loads((dados / "catalogo.json").read_text(encoding="utf-8"))
    manter = [c for c in cat["classes"] if c.get("nome_cientifico") in nativas]
    remover = [c for c in cat["classes"] if c.get("nome_cientifico") not in nativas]
    print(f"\nClasses: {len(cat['classes'])} → {len(manter)} (removidas {len(remover)})")
    for c in remover:
        print(f"   ✖ {c.get('nome_cientifico')} ({c.get('nome_popular', '')})")

    with (dados / "creditos.csv").open(encoding="utf-8") as f:
        creditos = list(csv.DictReader(f))
        campos = list(creditos[0].keys()) if creditos else []
    ids_remover = {c["id"] for c in remover}
    ood_fora = [l for l in creditos if l["classe"] == "ood" and l["origem"] == "inaturalist"
                and l["taxon_consultado"] not in nativas]
    print(f"Fotos fora do escopo de espécies não amazônicas: {len(ood_fora)}")
    if args.simular:
        return

    for c in remover:
        for s in ("train", "val", "test"):
            shutil.rmtree(dados / "imagens" / s / c["id"], ignore_errors=True)
        (dados / "fotos_ref" / f"{c['id']}.jpg").unlink(missing_ok=True)
    for l in ood_fora:
        (RAIZ / l["arquivo"]).unlink(missing_ok=True)
    apagar = {id(l) for l in ood_fora}
    creditos = [l for l in creditos if l["classe"] not in ids_remover and id(l) not in apagar]
    with (dados / "creditos.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=campos)
        w.writeheader()
        w.writerows(creditos)

    cat["classes"] = manter
    cat["filtro_amazonfish"] = True
    (dados / "catalogo.json").write_text(json.dumps(cat, ensure_ascii=False, indent=1), encoding="utf-8")
    n_ood = sum(1 for l in creditos if l["classe"] == "ood")
    print(f"\nBase limpa: {len(manter)} classes, {n_ood} fotos fora do escopo. Agora rode gerar_dossies.py.")


if __name__ == "__main__":
    main()
