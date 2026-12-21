#!/usr/bin/env python3
"""
PeixeVision — montagem da base de imagens a partir de fontes públicas (iNaturalist).

Dois modos:

  --modo amplo (padrão)
      Descobre AUTOMATICAMENTE todas as espécies de peixes (Actinopterygii + raias de água doce)
      com fotos na região amazônica, mantém só as que constam na base científica Amazon Fish
      (Jézéquel et al., 2020) e cria uma classe para cada espécie com fotos suficientes.
      Espécies raras (poucas fotos) viram o conjunto "fora do escopo", usado só na avaliação.

  --modo comercial
      Usa só as ~20 espécies/gêneros comerciais descritos em dados/especies.json.

Em ambos:
  * só observações "research grade" (identificação confirmada pela comunidade);
  * só fotos com licença Creative Commons; autor e licença ficam em dados/creditos.csv;
  * divisão treino/validação/teste POR OBSERVAÇÃO (sem vazamento);
  * registra pontos de ocorrência e locais de cada espécie (para o mapa e o dossiê);
  * gera dados/catalogo.json — a lista de classes usada pelo treino e pelos dossiês.

Uso:
    python treinamento/baixar_dataset.py                                   # modo amplo
    python treinamento/baixar_dataset.py --min-fotos 60 --max-classes 80   # menos classes, mais fotos por classe
    python treinamento/baixar_dataset.py --modo comercial
    python treinamento/baixar_dataset.py --so-proprias                     # só organiza dados/proprias

Usa só a biblioteca padrão + Pillow.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import math
import re
import shutil
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

try:
    from PIL import Image
except ImportError:  # pragma: no cover
    print("Instale o Pillow: pip install pillow")
    sys.exit(1)

RAIZ = Path(__file__).resolve().parents[1]
API = "https://api.inaturalist.org/v1"
FIGSHARE_AMAZONFISH = "https://api.figshare.com/v2/articles/9923762"
USER_AGENT = "PeixeVision/2.0 (projeto academico - IFAM Campus Parintins)"
LICENCAS = "cc0,cc-by,cc-by-nc,cc-by-sa,cc-by-nc-sa,cc-by-nd,cc-by-nc-nd"
EXT_IMG = {".jpg", ".jpeg", ".png", ".webp"}
# Retângulo que envolve a bacia amazônica (sul, oeste, norte, leste)
REGIAO_AMAZONIA = {"swlat": -20.5, "swlng": -80.0, "nelat": 5.5, "nelng": -44.0}
PARINTINS = (-2.628, -56.736)
TAXONS_PEIXES = ["Actinopterygii", "Potamotrygonidae"]


# --------------------------------------------------------------------------- #
# Utilitários
# --------------------------------------------------------------------------- #
def http_get(url: str, tentativas: int = 4, espera: float = 2.0, timeout: int = 60) -> bytes:
    for i in range(tentativas):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.read()
        except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
            if i == tentativas - 1:
                raise
            codigo = getattr(e, "code", None)
            if codigo in (400, 404):
                raise
            pausa = espera * (2 ** i) * (3 if codigo == 429 else 1)
            print(f"   ! falha ({e}); nova tentativa em {pausa:.0f}s")
            time.sleep(pausa)
    raise RuntimeError("inalcançável")


class ApiINat:
    """Cliente mínimo da API do iNaturalist respeitando ~1 requisição/segundo."""

    def __init__(self, pausa: float = 1.0):
        self.pausa = pausa
        self._ultima = 0.0

    def get(self, caminho: str, params: dict) -> dict:
        espera = self.pausa - (time.time() - self._ultima)
        if espera > 0:
            time.sleep(espera)
        url = f"{API}{caminho}?{urllib.parse.urlencode(params)}"
        try:
            return json.loads(http_get(url))
        finally:
            self._ultima = time.time()

    def resolver_taxon(self, nome: str) -> dict | None:
        dados = self.get("/taxa", {"q": nome, "is_active": "true", "per_page": 30})
        for t in dados.get("results", []):
            if t.get("name", "").lower() == nome.lower():
                return t
        return None

    def observacoes(self, filtro: dict, limite: int):
        """Gera observações paginando por id_above (sem limite de página)."""
        id_acima, entregues = 0, 0
        while entregues < limite:
            params = {"quality_grade": "research", "photos": "true", "photo_license": LICENCAS,
                      "per_page": 200, "order_by": "id", "order": "asc", "id_above": id_acima, **filtro}
            res = self.get("/observations", params).get("results", [])
            if not res:
                break
            for obs in res:
                id_acima = max(id_acima, obs["id"])
                yield obs
                entregues += 1
                if entregues >= limite:
                    break

    def contagem_especies(self, filtro: dict, maximo_paginas: int = 20):
        """/observations/species_counts: espécies e nº de observações que atendem ao filtro."""
        for pagina in range(1, maximo_paginas + 1):
            params = {"quality_grade": "research", "photos": "true", "photo_license": LICENCAS,
                      "per_page": 500, "page": pagina, "locale": "pt-BR", **filtro}
            res = self.get("/observations/species_counts", params).get("results", [])
            if not res:
                break
            yield from res
            if len(res) < 500:
                break


def split_por_observacao(obs_id: str, semente: int, prop=(0.70, 0.15, 0.15)) -> str:
    h = int(hashlib.md5(f"{semente}-{obs_id}".encode()).hexdigest(), 16) % 10_000 / 10_000
    if h < prop[0]:
        return "train"
    if h < prop[0] + prop[1]:
        return "val"
    return "test"


def imagem_valida(caminho: Path, lado_min: int = 96) -> bool:
    try:
        with Image.open(caminho) as im:
            im.verify()
        with Image.open(caminho) as im:
            return min(im.size) >= lado_min
    except Exception:
        return False


def url_tamanho(url: str, tamanho: str) -> str:
    for t in ("square", "thumb", "small", "medium", "large", "original"):
        if f"/{t}." in url:
            return url.replace(f"/{t}.", f"/{tamanho}.")
    return url


def slug(texto: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "_", texto.lower()).strip("_")
    return s or "classe"


def distancia_km(a, b) -> float:
    la1, lo1, la2, lo2 = map(math.radians, (a[0], a[1], b[0], b[1]))
    h = math.sin((la2 - la1) / 2) ** 2 + math.cos(la1) * math.cos(la2) * math.sin((lo2 - lo1) / 2) ** 2
    return 6371 * 2 * math.asin(math.sqrt(h))


def coordenadas(obs: dict):
    g = obs.get("geojson") or {}
    c = g.get("coordinates")
    if c and len(c) == 2 and not obs.get("obscured"):
        return [round(c[1], 3), round(c[0], 3)]
    if obs.get("location") and not obs.get("obscured"):
        try:
            la, lo = (float(x) for x in obs["location"].split(","))
            return [round(la, 3), round(lo, 3)]
        except ValueError:
            pass
    return None


# --------------------------------------------------------------------------- #
# Amazon Fish (lista de espécies nativas da bacia amazônica)
# --------------------------------------------------------------------------- #
BINOMIO = re.compile(r"^([A-Z][a-z]+)[ _]([a-z][a-z-]+)")


def ler_lista_amazonfish(texto: str) -> set[str]:
    """Extrai os binômios das colunas de nome de espécie (ex.: Referent.Species.Name)."""
    sep = ";" if texto.count(";") > texto.count(",") else ","
    leitor = csv.DictReader(io.StringIO(texto), delimiter=sep)
    colunas = [c for c in (leitor.fieldnames or []) if "species" in c.lower() or "espec" in c.lower()]
    nomes = set()
    for linha in leitor:
        for c in colunas:
            m = BINOMIO.match((linha.get(c) or "").strip().strip('"'))
            if m:
                nomes.add(f"{m.group(1)} {m.group(2)}")
    return nomes


def carregar_amazonfish(cache: Path, csv_local: str | None = None) -> set[str]:
    """Lista de espécies da bacia amazônica (Amazon Fish, arquivo GeneralDistribution*.csv).

    Ordem: --amazonfish-csv (arquivo baixado à mão) > cache local > download do Figshare.
    Se nada funcionar, devolve conjunto vazio (quem chama decide o que fazer)."""
    if csv_local and Path(csv_local).exists():
        nomes = ler_lista_amazonfish(Path(csv_local).read_text(encoding="utf-8", errors="ignore"))
        print(f"   Amazon Fish (arquivo {Path(csv_local).name}): {len(nomes)} espécies")
        if len(nomes) > 1000:
            cache.write_text("\n".join(sorted(nomes)), encoding="utf-8")
            return nomes
    if cache.exists():
        nomes = {l.strip() for l in cache.read_text(encoding="utf-8").splitlines() if l.strip()}
        if len(nomes) > 1000:
            return nomes
    try:
        print("   baixando a lista de espécies do Amazon Fish (Figshare)...")
        artigo = json.loads(http_get(FIGSHARE_AMAZONFISH))
        arquivos = [f for f in artigo.get("files", [])
                    if f.get("name", "").lower().startswith("generaldistribution")]
        arquivos.sort(key=lambda f: ("2022" not in f["name"], f["name"]))  # prefere a versão mais nova
        for f in arquivos:
            nomes = ler_lista_amazonfish(http_get(f["download_url"], timeout=300).decode("utf-8", errors="ignore"))
            print(f"   Amazon Fish ({f['name']}): {len(nomes)} espécies")
            if len(nomes) > 1000:  # a base tem ~2.400 espécies válidas
                cache.write_text("\n".join(sorted(nomes)), encoding="utf-8")
                return nomes
    except Exception as e:
        print(f"   ! não foi possível baixar o Amazon Fish: {e}")
    return set()


AVISO_AMAZONFISH = """
ERRO: não consegui obter a lista de espécies do Amazon Fish, e sem ela entram espécies marinhas
(o retângulo da região inclui o litoral do Pacífico e do Atlântico).

Como resolver (uma vez só):
  1. No navegador, abra https://doi.org/10.6084/m9.figshare.9923762
  2. Baixe o arquivo GeneralDistribution2022_v2.csv
  3. Envie para o Google Drive em  Meu Drive/PeixeVision/dataset/
  4. Rode de novo (o notebook passa o arquivo com --amazonfish-csv)
Para ignorar o filtro mesmo assim, use --sem-amazonfish.
"""


# --------------------------------------------------------------------------- #
# Principal
# --------------------------------------------------------------------------- #
def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--modo", choices=["amplo", "comercial"], default="amplo")
    ap.add_argument("--especies", default=str(RAIZ / "dados" / "especies.json"))
    ap.add_argument("--saida", default=str(RAIZ / "dados" / "imagens"))
    ap.add_argument("--min-fotos", type=int, default=40, help="(amplo) mínimo de observações para virar classe")
    ap.add_argument("--max-classes", type=int, default=150, help="(amplo) máximo de classes")
    ap.add_argument("--max-por-classe", type=int, default=250, help="máximo de fotos por classe")
    ap.add_argument("--fotos-por-obs", type=int, default=2)
    ap.add_argument("--max-ood", type=int, default=400, help="fotos do conjunto fora do escopo")
    ap.add_argument("--qualidade", default="research", help="research ou research,needs_id (modo comercial)")
    ap.add_argument("--sem-amazonfish", action="store_true", help="(amplo) não filtrar pela lista Amazon Fish")
    ap.add_argument("--amazonfish-csv", help="(amplo) CSV local do Amazon Fish, se o download falhar")
    ap.add_argument("--tamanho", default="medium", choices=["small", "medium", "large"])
    ap.add_argument("--semente", type=int, default=42)
    ap.add_argument("--pausa", type=float, default=1.0, help="segundos entre chamadas à API")
    ap.add_argument("--paralelo", type=int, default=8, help="downloads de fotos em paralelo")
    ap.add_argument("--so-proprias", action="store_true", help="não baixa nada; só organiza dados/proprias")
    args = ap.parse_args()

    cfg = json.loads(Path(args.especies).read_text(encoding="utf-8"))
    saida = Path(args.saida)
    saida.mkdir(parents=True, exist_ok=True)
    pasta_dados = RAIZ / "dados"
    creditos_path = pasta_dados / "creditos.csv"
    catalogo_path = pasta_dados / "catalogo.json"
    api = ApiINat(args.pausa)

    creditos: list[dict] = []
    if creditos_path.exists():
        with creditos_path.open(encoding="utf-8") as f:
            creditos = list(csv.DictReader(f))
    ja_baixadas = {c["arquivo"] for c in creditos}
    obs_usadas: set[str] = {c["observacao_id"] for c in creditos if c.get("observacao_id")}
    catalogo = json.loads(catalogo_path.read_text(encoding="utf-8")) if catalogo_path.exists() else {"classes": []}
    por_classe = {c["id"]: c for c in catalogo.get("classes", [])}

    def registrar(arquivo: Path, classe: str, split: str, obs: dict | None, foto: dict | None, taxon: str, origem: str):
        rel = str(arquivo.relative_to(RAIZ))
        if rel in ja_baixadas:
            return
        ja_baixadas.add(rel)
        creditos.append({
            "arquivo": rel, "classe": classe, "split": split, "origem": origem, "taxon_consultado": taxon,
            "observacao_id": str(obs["id"]) if obs else "",
            "observacao_url": (obs.get("uri") or f"https://www.inaturalist.org/observations/{obs['id']}") if obs else "",
            "foto_id": str(foto["id"]) if foto else "",
            "licenca": (foto.get("license_code") or "") if foto else "propria",
            "atribuicao": (foto.get("attribution") or "") if foto else "Autoria própria",
            "nome_identificado": (obs.get("taxon") or {}).get("name", "") if obs else "",
        })

    def baixar_lote(tarefas):
        """tarefas: (destino, url, registro_args). Baixa em paralelo e registra as válidas."""
        def um(t):
            destino, url = t[0], t[1]
            if destino.exists():
                return t, True
            destino.parent.mkdir(parents=True, exist_ok=True)
            try:
                destino.write_bytes(http_get(url, tentativas=3))
            except Exception:
                return t, False
            if not imagem_valida(destino):
                destino.unlink(missing_ok=True)
                return t, False
            return t, True
        ok = 0
        with ThreadPoolExecutor(max_workers=args.paralelo) as ex:
            for t, sucesso in ex.map(um, tarefas):
                if sucesso:
                    registrar(t[0], *t[2])
                    ok += 1
        return ok

    def coletar_classe(classe_id: str, filtros: list[tuple[str, dict]], info: dict):
        """Percorre observações dos filtros, agenda fotos e registra ocorrências."""
        n_existentes = sum(1 for c in creditos if c["classe"] == classe_id and c["origem"] == "inaturalist")
        tarefas, pontos, locais = [], info.get("ocorrencias", []), Counter(dict(info.get("locais", [])))
        n = n_existentes
        for rotulo, filtro in filtros:
            if n >= args.max_por_classe:
                break
            for qualidade in args.qualidade.split(",") if args.modo == "comercial" else ["research"]:
                try:
                    for obs in api.observacoes({**filtro, "quality_grade": qualidade}, args.max_por_classe * 2):
                        if n >= args.max_por_classe:
                            break
                        oid = str(obs["id"])
                        if oid in obs_usadas:
                            continue
                        obs_usadas.add(oid)
                        xy = coordenadas(obs)
                        if xy and len(pontos) < 400:
                            pontos.append(xy)
                        if obs.get("place_guess"):
                            locais[obs["place_guess"].split(",")[0].strip()[:60]] += 1
                        split = split_por_observacao(oid, args.semente)
                        for foto in obs.get("photos", [])[: args.fotos_por_obs]:
                            if not foto.get("url") or not foto.get("license_code"):
                                continue
                            destino = saida / split / classe_id / f"inat_{foto['id']}.jpg"
                            tarefas.append((destino, url_tamanho(foto["url"], args.tamanho),
                                            (classe_id, split, obs, foto, rotulo, "inaturalist")))
                            n += 1
                except Exception as e:
                    print(f"   ! erro consultando {rotulo}: {e}")
        baixadas = baixar_lote(tarefas)
        info["ocorrencias"] = pontos
        info["locais"] = locais.most_common(12)
        info["registros_perto_de_parintins"] = sum(1 for p in pontos if distancia_km(p, PARINTINS) <= 200)
        info["n_fotos"] = n_existentes + baixadas
        return baixadas

    # ================================================================== modo amplo
    if not args.so_proprias and args.modo == "amplo":
        print("== Modo amplo: descobrindo espécies de peixes com fotos na região amazônica")
        ids_taxon = []
        for nome in TAXONS_PEIXES:
            t = api.resolver_taxon(nome)
            if t:
                ids_taxon.append(str(t["id"]))
                print(f"   táxon {nome}: id {t['id']}")
        if not ids_taxon:
            raise SystemExit("Não foi possível consultar o iNaturalist (verifique a internet).")
        filtro_regiao = {"taxon_id": ",".join(ids_taxon), **REGIAO_AMAZONIA}
        contagens = [r for r in api.contagem_especies(filtro_regiao)
                     if (r.get("taxon") or {}).get("rank") == "species"]
        print(f"   {len(contagens)} espécies com fotos na região")

        nativas = set() if args.sem_amazonfish else carregar_amazonfish(pasta_dados / "amazonfish_especies.txt",
                                                                         args.amazonfish_csv)
        if not nativas and not args.sem_amazonfish:
            raise SystemExit(AVISO_AMAZONFISH)
        if nativas:
            antes = len(contagens)
            contagens = [r for r in contagens if r["taxon"]["name"] in nativas]
            print(f"   {len(contagens)} de {antes} constam no Amazon Fish (espécies da bacia amazônica)")

        contagens.sort(key=lambda r: -r["count"])
        classes = [r for r in contagens if r["count"] >= args.min_fotos][: args.max_classes]
        raras = [r for r in contagens if r not in classes and r["count"] >= 3]
        print(f"   {len(classes)} espécies viram classes (≥ {args.min_fotos} observações); "
              f"{len(raras)} espécies raras ficam para o conjunto fora do escopo")

        for i, r in enumerate(classes, 1):
            t = r["taxon"]
            cid = slug(t["name"])
            info = por_classe.setdefault(cid, {"id": cid})
            info.update({"nome_cientifico": t["name"], "taxon_id": t["id"], "genero": t["name"].split()[0],
                         "nome_popular": t.get("preferred_common_name") or info.get("nome_popular") or t["name"],
                         "observacoes_disponiveis": r["count"]})
            print(f"[{i}/{len(classes)}] {t['name']} ({info['nome_popular']}) — {r['count']} obs.")
            # fotos de qualquer lugar (mesma espécie), mas o mapa de ocorrência usa todas as observações
            coletar_classe(cid, [(t["name"], {"taxon_id": t["id"]})], info)
            print(f"      fotos: {info['n_fotos']}")

        # fora do escopo: 1 foto de cada espécie rara (espécies que o modelo não conhece)
        if args.max_ood > 0 and raras:
            print("\n== Conjunto fora do escopo (espécies raras, só para avaliação)")
            tarefas = []
            passo = max(1, len(raras) // args.max_ood)
            for r in raras[::passo][: args.max_ood]:
                try:
                    for obs in api.observacoes({"taxon_id": r["taxon"]["id"], **REGIAO_AMAZONIA}, 3):
                        oid = str(obs["id"])
                        if oid in obs_usadas or not obs.get("photos"):
                            continue
                        obs_usadas.add(oid)
                        foto = obs["photos"][0]
                        if foto.get("license_code"):
                            tarefas.append((saida / "ood" / f"inat_{foto['id']}.jpg", url_tamanho(foto["url"], args.tamanho),
                                            ("ood", "ood", obs, foto, r["taxon"]["name"], "inaturalist")))
                        break
                except Exception as e:
                    print(f"   ! {r['taxon']['name']}: {e}")
            print(f"   {baixar_lote(tarefas)} fotos fora do escopo")
        catalogo.update({"modo": "amplo", "regiao": REGIAO_AMAZONIA,
                         "filtro_amazonfish": bool(nativas), "min_fotos": args.min_fotos})
        catalogo["classes"] = [por_classe[slug(r["taxon"]["name"])] for r in classes]

    # ================================================================== modo comercial
    elif not args.so_proprias:
        print("== Modo comercial: espécies de dados/especies.json")
        for esp in cfg["especies"]:
            info = por_classe.setdefault(esp["id"], {"id": esp["id"]})
            info.update({"nome_cientifico": esp["nome_cientifico"], "nome_popular": esp["nome_popular"],
                         "genero": esp["nome_cientifico"].split()[0], "familia": esp.get("familia"),
                         "dossie_curado": esp["id"]})
            print(f"\n== {esp['nome_popular']} ({esp['id']})")
            coletar_classe(esp["id"], [(t, {"taxon_name": t}) for t in esp["taxons_inaturalist"]], info)
            print(f"   fotos: {info['n_fotos']}")
        print("\n== Conjunto fora do escopo (somente avaliação)")
        tarefas = []
        for taxon in cfg.get("fora_do_escopo_para_avaliacao", {}).get("taxons_inaturalist", []):
            n = 0
            try:
                for obs in api.observacoes({"taxon_name": taxon}, 60):
                    oid = str(obs["id"])
                    if oid in obs_usadas or not obs.get("photos") or not obs["photos"][0].get("license_code"):
                        continue
                    obs_usadas.add(oid)
                    foto = obs["photos"][0]
                    tarefas.append((saida / "ood" / f"inat_{foto['id']}.jpg", url_tamanho(foto["url"], args.tamanho),
                                    ("ood", "ood", obs, foto, taxon, "inaturalist")))
                    n += 1
                    if n >= 40:
                        break
            except Exception as e:
                print(f"   ! {taxon}: {e}")
        print(f"   {baixar_lote(tarefas)} fotos fora do escopo")
        catalogo.update({"modo": "comercial"})
        catalogo["classes"] = [por_classe[e["id"]] for e in cfg["especies"]]

    # ------------------------------------------------------------------ fotos próprias (opcional)
    proprias = pasta_dados / "proprias"
    if proprias.exists():
        ids_validos = {c["id"] for c in catalogo.get("classes", [])} | {"ood"}
        for pasta in sorted(p for p in proprias.iterdir() if p.is_dir()):
            if pasta.name not in ids_validos:
                print(f"   ! pasta própria ignorada (classe desconhecida): {pasta.name}")
                continue
            for arq in sorted(pasta.iterdir()):
                if arq.suffix.lower() not in EXT_IMG or not imagem_valida(arq):
                    continue
                h = hashlib.md5(arq.read_bytes()).hexdigest()[:16]
                if pasta.name == "ood":
                    split, destino = "ood", saida / "ood" / f"prop_{h}{arq.suffix.lower()}"
                else:
                    grupo = arq.stem.rsplit("_", 1)[0] if "_" in arq.stem else arq.stem
                    split = split_por_observacao(f"prop-{pasta.name}-{grupo}", args.semente)
                    destino = saida / split / pasta.name / f"prop_{h}{arq.suffix.lower()}"
                if not destino.exists():
                    destino.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(arq, destino)
                registrar(destino, pasta.name, split, None, None, "-", "propria")

    # ------------------------------------------------------------------ créditos, catálogo e resumo
    campos = ["arquivo", "classe", "split", "origem", "taxon_consultado", "observacao_id",
              "observacao_url", "foto_id", "licenca", "atribuicao", "nome_identificado"]
    creditos = [c for c in creditos if (RAIZ / c["arquivo"]).exists()]
    with creditos_path.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=campos)
        w.writeheader()
        w.writerows(creditos)

    contagem = defaultdict(lambda: defaultdict(int))
    for c in creditos:
        contagem[c["classe"]][c["split"]] += 1
    for c in catalogo.get("classes", []):
        c["n_fotos"] = sum(contagem[c["id"]].values())
    catalogo["gerado_em"] = datetime.now().isoformat(timespec="seconds")
    catalogo_path.write_text(json.dumps(catalogo, ensure_ascii=False, indent=1), encoding="utf-8")

    print(f"\nResumo da base ({len(catalogo.get('classes', []))} classes)")
    print(f"{'classe':<34}{'train':>7}{'val':>6}{'test':>6}{'total':>7}")
    for classe in sorted(contagem, key=lambda k: -sum(contagem[k].values())):
        s = contagem[classe]
        print(f"{classe[:33]:<34}{s.get('train',0):>7}{s.get('val',0):>6}{s.get('test',0):>6}{sum(s.values()):>7}")
    pouco = [c for c in contagem if c != "ood" and contagem[c].get("test", 0) < 3]
    if pouco:
        print("\nATENÇÃO: classes com menos de 3 fotos de teste (métrica pouco confiável):", ", ".join(pouco[:20]))
    print(f"\nCréditos: {creditos_path}\nCatálogo: {catalogo_path}")


if __name__ == "__main__":
    main()
