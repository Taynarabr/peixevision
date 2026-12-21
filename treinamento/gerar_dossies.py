#!/usr/bin/env python3
"""
PeixeVision — gera o DOSSIÊ de cada espécie do catálogo (dados/dossies.json).

Para cada classe do modelo junta:
  1. o dossiê curado de dados/especies.json (descrição, comportamento, reprodução, regras de pesca,
     culinária e receitas), quando a espécie ou o seu gênero está entre as ~20 espécies comerciais;
  2. dados públicos do iNaturalist: nome popular em português, família, ordem, status IUCN e link;
  3. o resumo da Wikipédia em português (ou o do iNaturalist, quando não houver);
  4. pontos de ocorrência e locais de registro (coletados pelo baixar_dataset.py),
     com destaque para registros perto de Parintins;
  5. uma foto de referência com licença Creative Commons (crédito ao autor).

Uso:
    python treinamento/gerar_dossies.py
    python treinamento/gerar_dossies.py --sem-internet     # só dossiês curados + catálogo
"""
from __future__ import annotations

import argparse
import csv
import html
import json
import re
import sys
import time
import urllib.parse
from datetime import date
from pathlib import Path

from PIL import Image, ImageOps

sys.path.insert(0, str(Path(__file__).resolve().parent))
from baixar_dataset import ApiINat, http_get  # noqa: E402

RAIZ = Path(__file__).resolve().parents[1]
IUCN = {"LC": "Pouco preocupante (LC)", "NT": "Quase ameaçada (NT)", "VU": "Vulnerável (VU)",
        "EN": "Em perigo (EN)", "CR": "Criticamente em perigo (CR)", "DD": "Dados insuficientes (DD)",
        "EW": "Extinta na natureza (EW)", "EX": "Extinta (EX)", "NE": "Não avaliada (NE)"}
FAMILIAS_COURO = {"Pimelidae", "Pimelodidae", "Loricariidae", "Doradidae", "Callichthyidae", "Auchenipteridae",
                  "Heptapteridae", "Trichomycteridae", "Cetopsidae", "Aspredinidae", "Ariidae"}


def limpar_html(texto: str) -> str:
    t = re.sub(r"<[^>]+>", "", texto or "")
    return re.sub(r"\s+", " ", html.unescape(t)).strip()


def wikipedia_pt(titulo: str) -> dict | None:
    url = "https://pt.wikipedia.org/api/rest_v1/page/summary/" + urllib.parse.quote(titulo.replace(" ", "_"))
    try:
        d = json.loads(http_get(url, tentativas=2))
    except Exception:
        return None
    if d.get("type") == "disambiguation" or not d.get("extract"):
        return None
    return {"texto": d["extract"], "url": (d.get("content_urls") or {}).get("desktop", {}).get("page")}


def indice_curados(curados: list[dict]):
    por_especie, por_genero = {}, {}
    for e in curados:
        nomes = list(e.get("taxons_inaturalist", [])) + [e["nome_cientifico"]]
        for n in nomes:
            n = n.replace(" spp.", "").strip()
            partes = n.split()
            if len(partes) >= 2 and partes[1][0].islower() and partes[1] != "spp.":
                por_especie[" ".join(partes[:2])] = e
            elif partes:
                por_genero.setdefault(partes[0], e)
    return por_especie, por_genero


def foto_referencia(classe: str, creditos: list[dict], destino: Path) -> dict | None:
    candidatos = [c for c in creditos if c["classe"] == classe and c["split"] == "train"]
    for c in candidatos[:5]:
        arq = RAIZ / c["arquivo"]
        if not arq.exists():
            continue
        try:
            im = ImageOps.exif_transpose(Image.open(arq)).convert("RGB")
            im.thumbnail((360, 360))
            destino.parent.mkdir(parents=True, exist_ok=True)
            im.save(destino, "JPEG", quality=82)
            return {"arquivo": f"fotos_ref/{destino.name}", "atribuicao": c.get("atribuicao", ""),
                    "licenca": c.get("licenca", ""), "observacao_url": c.get("observacao_url", "")}
        except Exception:
            continue
    return None


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--catalogo", default=str(RAIZ / "dados" / "catalogo.json"))
    ap.add_argument("--especies", default=str(RAIZ / "dados" / "especies.json"))
    ap.add_argument("--saida", default=str(RAIZ / "dados" / "dossies.json"))
    ap.add_argument("--sem-internet", action="store_true")
    ap.add_argument("--pausa", type=float, default=1.0)
    args = ap.parse_args()

    base = json.loads(Path(args.especies).read_text(encoding="utf-8"))
    catalogo = json.loads(Path(args.catalogo).read_text(encoding="utf-8"))
    curados = base["especies"]
    curado_por_id = {e["id"]: e for e in curados}
    por_especie, por_genero = indice_curados(curados)
    creditos = []
    if (RAIZ / "dados" / "creditos.csv").exists():
        with (RAIZ / "dados" / "creditos.csv").open(encoding="utf-8") as f:
            creditos = list(csv.DictReader(f))
    pasta_fotos = RAIZ / "dados" / "fotos_ref"
    api = ApiINat(args.pausa)

    # ---------------------------------------------------- dados do iNaturalist em lotes de 30
    taxa = {}
    ids = [c["taxon_id"] for c in catalogo["classes"] if c.get("taxon_id")]
    if ids and not args.sem_internet:
        print(f"Consultando o iNaturalist para {len(ids)} táxons...")
        for i in range(0, len(ids), 30):
            lote = ",".join(str(x) for x in ids[i:i + 30])
            try:
                for t in api.get(f"/taxa/{lote}", {"locale": "pt-BR"}).get("results", []):
                    taxa[t["id"]] = t
            except Exception as e:
                print(f"   ! falha no lote {i // 30 + 1}: {e}")

    dossies, usados_curados = [], set()
    for n, c in enumerate(catalogo["classes"], 1):
        nome_cient = c.get("nome_cientifico", c["id"])
        binomio = " ".join(nome_cient.split()[:2])
        genero = c.get("genero") or nome_cient.split()[0]
        curado, nivel_curado = None, None
        if c.get("dossie_curado") in curado_por_id:
            curado, nivel_curado = curado_por_id[c["dossie_curado"]], "espécie"
        elif binomio in por_especie:
            curado, nivel_curado = por_especie[binomio], "espécie"
        elif genero in por_genero:
            curado, nivel_curado = por_genero[genero], "gênero"

        t = taxa.get(c.get("taxon_id"), {})
        anc = {a.get("rank"): a.get("name") for a in t.get("ancestors", [])}
        d = {}
        if curado:
            usados_curados.add(curado["id"])
            d.update({k: v for k, v in curado.items() if k not in ("taxons_inaturalist", "id")})
            if nivel_curado == "gênero":
                d["dossie_do_grupo"] = f"{curado['nome_popular']} ({curado['nome_cientifico']})"
        d["id"] = c["id"]
        d["nome_cientifico"] = nome_cient if c.get("taxon_id") or not curado else curado["nome_cientifico"]
        popular_inat = t.get("preferred_common_name")
        if curado and nivel_curado == "espécie":
            d["nome_popular"] = curado["nome_popular"]
        elif curado:  # mesma "família comercial", espécie diferente: ex. Tucunaré-açu
            d["nome_popular"] = (popular_inat or c.get("nome_popular") or nome_cient)
            if d["nome_popular"] == nome_cient:
                d["nome_popular"] = f"{curado['nome_popular']} ({nome_cient})"
        else:
            d["nome_popular"] = popular_inat or c.get("nome_popular") or nome_cient
        d["nivel_identificacao"] = "espécie" if c.get("taxon_id") else (curado or {}).get("nivel_identificacao", "espécie")
        d["familia"] = anc.get("family") or d.get("familia") or c.get("familia") or "—"
        d["ordem"] = anc.get("order") or d.get("ordem") or "—"
        d["genero"] = genero

        # descrição: curada (espécie) > Wikipédia pt > resumo do iNaturalist
        if not (curado and nivel_curado == "espécie" and d.get("descricao")):
            wiki = None if args.sem_internet else (wikipedia_pt(binomio) or (popular_inat and wikipedia_pt(popular_inat)))
            if wiki:
                d["descricao"], d["fonte_descricao"] = wiki["texto"], f"Wikipédia (pt): {wiki['url']}"
            elif t.get("wikipedia_summary"):
                d["descricao"] = limpar_html(t["wikipedia_summary"])
                d["fonte_descricao"] = f"Wikipédia via iNaturalist: {t.get('wikipedia_url', '')}"
            elif not d.get("descricao"):
                d["descricao"] = f"Peixe da família {d['familia']} registrado na bacia amazônica."
        else:
            d["fonte_descricao"] = "Dossiê curado do PeixeVision (ver fontes gerais)"

        cs = t.get("conservation_status") or {}
        if cs.get("status") or cs.get("iucn"):
            codigo = (cs.get("status") or "").upper()
            d["conservacao_iucn"] = {"status": IUCN.get(codigo, codigo or str(cs.get("iucn"))),
                                     "fonte": cs.get("authority") or "IUCN via iNaturalist"}
        if not d.get("conservacao"):
            d["conservacao"] = d.get("conservacao_iucn") or {"status": "Sem avaliação cadastrada", "fonte": "—"}
        if not d.get("regras"):
            d["regras"] = {"defeso": None, "tamanho_minimo_cm": None,
                           "observacao": "Sem regra de pesca específica cadastrada nesta base; consulte o IPAAM/IBAMA.",
                           "fonte": "—"}
        if not d.get("culinaria"):
            couro = d["familia"] in FAMILIAS_COURO
            d["culinaria"] = {
                "preparo": ("Peixe de couro (sem escamas): retire a pele ou escalde e raspe; corte em postas."
                            if couro else "Peixe de escamas: escame, retire vísceras e guelras; peixes com espinhas em Y devem ser ticados."),
                "observacao": "Sem receitas específicas cadastradas para esta espécie. Muitas espécies amazônicas são "
                              "pequenas ou ornamentais e não são consumidas; veja as dicas gerais de preparo.",
                "receitas": []}
        d["ocorrencias"] = c.get("ocorrencias", [])
        d["locais_registro"] = c.get("locais", [])
        d["registros_perto_de_parintins"] = c.get("registros_perto_de_parintins", 0)
        d["fotos_treino"] = c.get("n_fotos", 0)
        d["links"] = {k: v for k, v in {
            "inaturalist": f"https://www.inaturalist.org/taxa/{c['taxon_id']}" if c.get("taxon_id") else None,
            "fishbase": f"https://www.fishbase.se/summary/{binomio.replace(' ', '-')}.html" if len(binomio.split()) == 2 and "spp" not in binomio else None,
            "wikipedia": t.get("wikipedia_url"),
        }.items() if v}
        ref = foto_referencia(c["id"], creditos, pasta_fotos / f"{c['id']}.jpg")
        if ref:
            d["foto_referencia"] = ref
        d.setdefault("confundivel_com", [])
        dossies.append(d)
        if n % 20 == 0:
            print(f"   {n}/{len(catalogo['classes'])} dossiês")

    ids_classes = {d["id"] for d in dossies}
    # confundivel_com dos curados usa ids curados; traduz para ids do catálogo quando possível
    curado_para_classe = {}
    for d, c in zip(dossies, catalogo["classes"]):
        for cid, e in curado_por_id.items():
            if c.get("dossie_curado") == cid or d.get("nome_cientifico", "").startswith(e["nome_cientifico"].split()[0]):
                curado_para_classe.setdefault(cid, d["id"])
    for d in dossies:
        d["confundivel_com"] = [x for x in (curado_para_classe.get(x, x) for x in d.get("confundivel_com", []))
                                if x in ids_classes and x != d["id"]]
    # espécies curadas que não viraram classe continuam no catálogo de consulta (fora do modelo)
    for e in curados:
        if e["id"] not in usados_curados and e["id"] not in ids_classes:
            extra = {k: v for k, v in e.items() if k != "taxons_inaturalist"}
            extra["confundivel_com"] = [x for x in e.get("confundivel_com", []) if x in ids_classes]
            dossies.append(extra)

    saida = {
        "versao": "dossies-1",
        "atualizado_em": date.today().isoformat(),
        "aviso": base.get("aviso", ""),
        "fontes_gerais": base.get("fontes_gerais", []) + [
            "iNaturalist (www.inaturalist.org) — nomes, taxonomia, status de conservação e fotos CC.",
            "Wikipédia em português — resumos das espécies sem dossiê curado.",
            "JÉZÉQUEL, C. et al. A database of freshwater fish species of the Amazon Basin. Scientific Data, 7, 96, 2020."],
        "culinaria_geral": base.get("culinaria_geral", {}),
        "especies": dossies,
    }
    Path(args.saida).write_text(json.dumps(saida, ensure_ascii=False, indent=1), encoding="utf-8")
    com_curado = sum(1 for d in dossies if d.get("culinaria", {}).get("receitas"))
    print(f"\n{len(dossies)} dossiês salvos em {args.saida} ({com_curado} com receitas; "
          f"{sum(1 for d in dossies if d.get('foto_referencia'))} com foto de referência)")


if __name__ == "__main__":
    t0 = time.time()
    main()
    print(f"({time.time() - t0:.0f}s)")
