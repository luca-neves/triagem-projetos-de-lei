"""Junta as medidas em registro/avaliacao.json: prova inteira, concordância entre servidores, LLM contra modelo simples e triagem.

    python -m triagem.avaliar
"""
import json
import sys
from collections import Counter

import numpy as np
import pandas as pd

from triagem import DADOS, REGISTRO
from triagem.classico import carregar, palavras
from triagem.llm import AMOSTRA

CERTEZA = 0.95      # acerto exigido do encaminhamento automático


def contas(certos, previstos):
    """Por projeto: temas acertados, marcados pela Câmara e previstos."""
    return np.array([(len(set(c) & set(p)), len(c), len(p)) for c, p in zip(certos, previstos)])


def f1_micro(k):
    return float(2 * k[:, 0].sum() / (k[:, 1].sum() + k[:, 2].sum()))


def intervalo(funcao, n, vezes=2000):
    sorteio = np.random.default_rng(0).integers(0, n, (vezes, n))
    return [float(x) for x in np.quantile([funcao(i) for i in sorteio], [0.025, 0.975])]


def por_tema(certos, previstos):
    marcados, vistos, acertos = Counter(), Counter(), Counter()
    for c, p in zip(certos, previstos):
        marcados.update(c)
        vistos.update(p)
        acertos.update(set(c) & set(p))
    return {t: {"projetos": n, "f1": 2 * acertos[t] / (n + vistos[t])} for t, n in marcados.most_common()}


def concordancia(t):
    """Projetos diferentes com a mesma ementa: quanto os temas marcados num batem com os do outro. Um par por ementa."""
    chave = t["ementa"].map(lambda e: " ".join(palavras(e)))
    pares = [g.sample(2, random_state=0)["temas"].tolist() for _, g in t.groupby(chave) if len(g) > 1]
    k = contas([a for a, _ in pares], [b for _, b in pares])
    return {"pares": len(pares), "f1": f1_micro(k), "intervalo": intervalo(lambda i: f1_micro(k[i]), len(k)),
            "iguais": float(np.mean([set(a) == set(b) for a, b in pares]))}


def triagem(ajuste, prova):
    """Escolhe no ajuste a menor segurança em que o tema principal ainda acerta 95%, e mede a regra na prova."""
    def acerto(t):
        return np.array([p in c for p, c in zip(t["principal"], t["temas"])])
    a = ajuste.assign(certo=acerto(ajuste)).sort_values("seguranca", ascending=False)
    acumulado = a["certo"].expanding().mean().to_numpy()
    ultimo = np.flatnonzero(acumulado >= CERTEZA).max()
    corte = float(a["seguranca"].iloc[ultimo])
    certo, auto = acerto(prova), (prova["seguranca"] >= corte).to_numpy()
    ordem = certo[np.argsort(-prova["seguranca"].to_numpy(), kind="stable")]
    curva = [[p, float(ordem[:max(1, len(ordem) * p // 100)].mean())] for p in range(5, 101, 5)]
    return {"corte": corte, "automaticos": float(auto.mean()), "acerto_automatico": float(certo[auto].mean()), "acerto_revisao": float(certo[~auto].mean()),
            "acerto_geral": float(certo.mean()), "projetos": len(prova), "curva": curva}


def respostas(arquivo, t):
    l = pd.DataFrame(json.loads(x) for x in arquivo.read_text(encoding="utf-8").splitlines()).drop_duplicates("id")
    return l, t.merge(l[["id", "temas"]].rename(columns={"temas": "llm"}), on="id")


def diferenca(b, a):
    """F1 de b menos o de a nos mesmos projetos, com intervalo de 95%."""
    d = lambda i: f1_micro(b[i]) - f1_micro(a[i])
    return {"valor": d(slice(None)), "intervalo": intervalo(d, len(a))}


def juntar(j, modelo, peso, sobra):
    """Soma as duas opiniões na escala da regressão logística: a marca do LLM vale `peso`, e o corte sobe `sobra`."""
    temas, cortes = np.array(modelo["temas"]), np.array(modelo["cortes"])
    logito = lambda p: np.log(p / (1 - p))
    chance = logito(np.clip(np.vstack(j["chance"]), 1e-6, 1 - 1e-6)) - logito(cortes)
    marca = np.array([[t in l for t in temas] for l in j["llm"]])
    nota = chance + peso * marca - sobra
    decide = nota >= 0
    decide[np.arange(len(nota)), nota.argmax(1)] = True
    return [list(temas[l]) for l in decide]


def regular(j, modelo):
    opcoes = [(p, s) for p in np.arange(0, 6.1, 0.5) for s in np.arange(-0.5, 3.1, 0.25)]
    return tuple(float(x) for x in max(opcoes, key=lambda o: f1_micro(contas(j["temas"], juntar(j, modelo, *o)))))


def main():
    t = carregar()
    ajuste, prova = (pd.read_parquet(DADOS / f"{n}_classico.parquet") for n in ("ajuste", "prova"))
    k = contas(prova["temas"], prova["previsto"])
    temas = por_tema(prova["temas"], prova["previsto"])
    r = {"prova": {"projetos": len(prova), "de": str(prova["data"].min().date()), "ate": str(prova["data"].max().date()), "f1": f1_micro(k),
                   "intervalo": intervalo(lambda i: f1_micro(k[i]), len(k)), "macro": float(np.mean([v["f1"] for v in temas.values()])), "por_tema": temas},
         "treino": int((t["data"] < prova["data"].min()).sum()), "servidores": concordancia(t), "triagem": triagem(ajuste, prova), "llm": {}}
    modelo = json.loads((REGISTRO / "classico.json").read_text(encoding="utf-8"))
    for arquivo in sorted((REGISTRO / "llm" / "prova").glob("*.jsonl")):
        l, j = respostas(arquivo, prova)
        a, b = contas(j["temas"], j["previsto"]), contas(j["temas"], j["llm"])
        # só o que o modelo simples não resolve com segurança vai para o LLM
        inseguro = (j["seguranca"] < r["triagem"]["corte"]).to_numpy()
        misto = contas(j["temas"], [x if q else y for x, y, q in zip(j["llm"], j["previsto"], inseguro)])
        r["llm"][arquivo.stem] = {
            "projetos": len(j), "f1": f1_micro(b), "intervalo": intervalo(lambda i: f1_micro(b[i]), len(j)), "simples": f1_micro(a),
            "simples_intervalo": intervalo(lambda i: f1_micro(a[i]), len(j)), "so_os_inseguros": f1_micro(misto), "parte_insegura": float(inseguro.mean()),
            "contra_simples": diferenca(b, a), "temas_por_projeto": float(b[:, 2].mean()), "temas_da_camara": float(b[:, 1].mean()),
            "segundos": float(l["segundos"].mean()), "entrada": None if l["entrada"].isna().any() else float(l["entrada"].mean()), "saida": None if l["saida"].isna().any() else float(l["saida"].mean())}
        regulagem = REGISTRO / "llm" / "ajuste" / arquivo.name
        if regulagem.exists():
            peso, sobra = regular(respostas(regulagem, ajuste)[1], modelo)
            c = contas(j["temas"], juntar(j, modelo, peso, sobra))
            r["llm"][arquivo.stem]["juntos"] = {"f1": f1_micro(c), "intervalo": intervalo(lambda i: f1_micro(c[i]), len(j)), "peso": peso, "sobra": sobra,
                                                "contra_llm": diferenca(c, b), "contra_simples": diferenca(c, a)}
        if len(j) < AMOSTRA:
            print(f"AVISO {arquivo.stem}: só {len(j)} de {AMOSTRA} projetos", file=sys.stderr)
    (REGISTRO / "avaliacao.json").write_text(json.dumps(r, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(json.dumps({c: v for c, v in r.items() if c != "prova"} | {"prova": {c: v for c, v in r["prova"].items() if c != "por_tema"}}, ensure_ascii=False))
    print({c: (v["projetos"], round(v["f1"], 2)) for c, v in temas.items()})


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
