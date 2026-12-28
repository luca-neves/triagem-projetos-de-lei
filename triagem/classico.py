"""O modelo simples: palavras e pares de palavras da ementa, uma regressão logística por tema.

    python -m triagem.classico      # treina, escolhe os cortes no ajuste e prevê a prova

Grava registro/classico.json (pesos, para a página classificar no navegador) e dados/{ajuste,prova}_classico.parquet.
"""
import base64
import json
import re
import sys
import unicodedata

import numpy as np
import pandas as pd
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.multiclass import OneVsRestClassifier
from sklearn.preprocessing import MultiLabelBinarizer

from triagem import AJUSTE, DADOS, PROJETOS, PROVA, REGISTRO

MINIMO = 100        # tema com menos exemplos no treino não é previsto; conta como erro na prova


def palavras(texto):
    """Minúsculas, sem acento, números trocados por marca. A página usa a mesma regra em JavaScript."""
    s = unicodedata.normalize("NFD", texto.lower())
    s = re.sub(r"[\u0300-\u036f]", "", s)
    s = re.sub(r"\d[\d.,/]*", " 0 ", s)
    return re.findall(r"[a-z0]+", s)


def pares(texto):
    p = palavras(texto)
    return p + [f"{a} {b}" for a, b in zip(p, p[1:])]


def novo_vetor():
    return TfidfVectorizer(analyzer=pares, min_df=5, sublinear_tf=True)


def treinar(textos, marcas):
    vetor = novo_vetor()
    x = vetor.fit_transform(textos)
    # um tema por vez: o liblinear quebra com threads e recusa a matriz somente leitura dos processos
    return vetor, OneVsRestClassifier(LogisticRegression(C=8, solver="liblinear")).fit(x, marcas)


def f1(certas, previstas):
    """F1 por tema: 2 × acertos ÷ (marcados + previstos)."""
    soma = certas.sum(0) + previstas.sum(0)
    return np.divide(2 * (certas & previstas).sum(0), soma, out=np.zeros(certas.shape[1]), where=soma > 0)


def melhor_corte(certas, chance):
    """O corte de cada tema que dá o maior F1 no período de ajuste."""
    grade = np.arange(0.1, 0.71, 0.02)
    notas = np.array([f1(certas, chance >= c) for c in grade])
    return grade[notas.argmax(0)]


def decidir(chance, cortes):
    """Todo projeto sai com pelo menos um tema: o mais provável, se nenhum passar do corte."""
    p = chance >= cortes
    p[np.arange(len(p)), chance.argmax(1)] = True
    return p


def carregar():
    t = pd.read_parquet(PROJETOS)
    t["temas"] = t["temas"].map(list)
    return t


def guardar(nome, t, temas, chance, cortes):
    previsto = decidir(chance, cortes)
    t[["id", "data", "ementa", "temas"]].assign(
        previsto=[list(temas[l]) for l in previsto], principal=temas[chance.argmax(1)], seguranca=chance.max(1), chance=list(chance.astype("f4"))).to_parquet(DADOS / f"{nome}_classico.parquet", index=False)
    return previsto


def main():
    t = carregar()
    marcador = MultiLabelBinarizer().fit(t["temas"])
    y = marcador.transform(t["temas"]).astype(bool)
    treino, ajuste, prova = (t["data"] < AJUSTE).to_numpy(), ((t["data"] >= AJUSTE) & (t["data"] < PROVA)).to_numpy(), (t["data"] >= PROVA).to_numpy()
    usa = y[treino].sum(0) >= MINIMO
    temas = marcador.classes_[usa]
    vetor, modelo = treinar(t.loc[treino, "ementa"], y[treino][:, usa])
    chance = modelo.predict_proba(vetor.transform(t.loc[ajuste, "ementa"]))
    cortes = melhor_corte(y[ajuste][:, usa], chance)
    guardar("ajuste", t[ajuste], temas, chance, cortes)
    # com os cortes escolhidos, o modelo que vai à prova aprende também com 2025
    vetor, modelo = treinar(t.loc[~prova, "ementa"], y[~prova][:, usa])
    chance = modelo.predict_proba(vetor.transform(t.loc[prova, "ementa"]))
    previsto = guardar("prova", t[prova], temas, chance, cortes)
    # a página recebe o modelo inteiro; cada peso vira um inteiro de 16 bits (com 8, um em cada vinte projetos mudava de tema)
    pesos = np.vstack([e.coef_[0] for e in modelo.estimators_])
    escala = float(np.abs(pesos).max() / 32767)
    REGISTRO.mkdir(exist_ok=True)
    (REGISTRO / "classico.json").write_text(json.dumps({
        "temas": list(temas), "sem_modelo": list(marcador.classes_[~usa]), "cortes": [round(float(c), 2) for c in cortes],
        "base": [round(float(e.intercept_[0]), 4) for e in modelo.estimators_], "escala": escala,
        "termos": list(vetor.get_feature_names_out()), "idf": [round(float(i), 3) for i in vetor.idf_],
        "pesos": base64.b64encode(np.round(pesos / escala).astype(np.int16).tobytes()).decode()}, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    c = y[prova][:, usa]
    print(f"treino {treino.sum()}, ajuste {ajuste.sum()}, prova {prova.sum()}; {usa.sum()} temas com modelo, sem: {list(marcador.classes_[~usa])}")
    print(f"F1 micro {2 * (c & previsto).sum() / (y[prova].sum() + previsto.sum()):.3f}, macro {f1(c, previsto).mean():.3f}")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
