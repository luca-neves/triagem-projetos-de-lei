"""Baixa da API da Câmara os projetos de lei de 2019 a 2026 com os temas que os servidores marcaram.

    python -m triagem.coletar

A API não devolve o tema na lista, mas aceita tema como filtro: um pedido por tema, ano e página monta a base inteira.
"""
import json
import re
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime

import httpx
import pandas as pd
import truststore
from pydantic import BaseModel, Field

from triagem import DADOS, PROJETOS

truststore.inject_into_ssl()
API = "https://dadosabertos.camara.leg.br/api/v2/"
ANOS = range(2019, 2027)
PAGINAS = DADOS / "paginas"


class Projeto(BaseModel):
    id: int
    ano: int = Field(ge=1980, le=2026)
    ementa: str = Field(min_length=15)
    dataApresentacao: datetime


def pedir(cliente, caminho, **parametros):
    for tentativa in range(5):
        try:
            r = cliente.get(API + caminho, params=parametros)
            r.raise_for_status()
            return r
        except httpx.HTTPError as erro:
            ultimo = erro
            time.sleep(2 ** tentativa)
    raise RuntimeError(f"{caminho} {parametros}: {ultimo!r}")


def do_tema(cliente, tema, ano):
    """Todas as páginas de um tema num ano, conferidas contra o total que a API informa. Fica em disco para retomar."""
    arquivo = PAGINAS / f"{ano}_{tema}.json"
    if arquivo.exists():
        return json.loads(arquivo.read_text(encoding="utf-8"))
    linhas, pagina, total = [], 1, None
    while total is None or len(linhas) < total:
        r = pedir(cliente, "proposicoes", siglaTipo="PL", ano=ano, codTema=tema, itens=100, pagina=pagina, ordem="ASC", ordenarPor="id")
        total, novas = int(r.headers["x-total-count"]), r.json()["dados"]
        linhas += novas
        pagina += 1
        if not novas:
            break
    if len(linhas) != total:
        raise RuntimeError(f"tema {tema} em {ano}: vieram {len(linhas)} de {total}")
    linhas = [{c: l[c] for c in ("id", "ano", "ementa", "dataApresentacao")} for l in linhas]
    arquivo.write_text(json.dumps(linhas, ensure_ascii=False), encoding="utf-8")
    return linhas


def limpar(ementa):
    """Fica a ementa da apresentação: a "NOVA EMENTA" é escrita depois, quando o projeto já foi classificado."""
    texto = re.split(r"\s*NOVA EMENTA\s*:", ementa or "", flags=re.I)[0]
    return re.sub(r"\s+", " ", texto).strip()


def main():
    PAGINAS.mkdir(parents=True, exist_ok=True)
    with httpx.Client(timeout=60, headers={"Accept": "application/json"}) as cliente:
        temas = {int(t["cod"]): t["nome"] for t in pedir(cliente, "referencias/proposicoes/codTema").json()["dados"]}
        tarefas = [(t, a) for t in temas for a in ANOS]
        with ThreadPoolExecutor(4) as fila:
            partes = list(fila.map(lambda x: do_tema(cliente, *x), tarefas))
    projetos, marcas, rejeitadas = {}, {}, 0
    for (tema, _), linhas in zip(tarefas, partes):
        for l in linhas:
            try:
                p = Projeto.model_validate(l | {"ementa": limpar(l["ementa"])})
            except ValueError:
                rejeitadas += 1
                continue
            projetos[p.id] = p
            marcas.setdefault(p.id, set()).add(temas[tema])
    t = pd.DataFrame([{"id": p.id, "data": p.dataApresentacao, "ementa": p.ementa, "temas": sorted(marcas[p.id])} for p in projetos.values()])
    t = t[t["data"] >= "2019-01-01"].sort_values(["data", "id"]).reset_index(drop=True)
    t.to_parquet(PROJETOS, index=False)
    print(f"{len(t)} projetos, {t['temas'].str.len().sum()} marcações, {rejeitadas} linhas fora do contrato, de {t['data'].min():%d/%m/%Y} a {t['data'].max():%d/%m/%Y}")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
