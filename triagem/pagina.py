"""Grava site/dados.js: o modelo simples inteiro, as medidas e os 600 projetos da amostra. Rodar: python -m triagem.pagina"""
import json
import sys

import pandas as pd

from triagem import DADOS, RAIZ, REGISTRO

LLM = "claude-sonnet-5-6"


def main():
    modelo, medidas = (json.loads((REGISTRO / f"{n}.json").read_text(encoding="utf-8")) for n in ("classico", "avaliacao"))
    prova = pd.read_parquet(DADOS / "prova_classico.parquet").set_index("id")
    respostas = [json.loads(l) for l in (REGISTRO / "llm" / "prova" / f"{LLM}.jsonl").read_text(encoding="utf-8").splitlines()]
    amostra = [{"id": r["id"], "data": f"{prova.at[r['id'], 'data']:%d/%m/%Y}", "ementa": prova.at[r["id"], "ementa"],
                "camara": list(prova.at[r["id"], "temas"]), "llm": r["temas"]} for r in respostas]
    destino = RAIZ / "site" / "dados.js"
    destino.write_text("const D=" + json.dumps({"modelo": modelo, "medidas": medidas, "amostra": amostra}, ensure_ascii=False, separators=(",", ":")) + ";\n", encoding="utf-8")
    print(f"site/dados.js: {len(amostra)} projetos, {destino.stat().st_size / 1e6:.1f} MB")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
