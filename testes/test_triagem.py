"""Testes sem rede. Rodar: python -m pytest -q testes"""
import httpx
import numpy as np
import pandas as pd
import pytest

from triagem import avaliar, classico, coletar, llm


class Cliente:
    """Devolve páginas de 100 a partir de uma lista, como a API."""

    def __init__(self, quantos, corta=0):
        self.itens = [{"id": i, "ano": 2024, "ementa": f"Dispõe sobre o assunto {i}.", "dataApresentacao": "2024-03-01T10:00"} for i in range(quantos)]
        self.corta, self.pedidos = corta, 0

    def get(self, url, params):
        self.pedidos += 1
        i = (params["pagina"] - 1) * 100
        dados = self.itens[:len(self.itens) - self.corta][i:i + 100]
        return httpx.Response(200, json={"dados": dados}, headers={"x-total-count": str(len(self.itens))}, request=httpx.Request("GET", url))


def test_coleta_todas_as_paginas_e_acusa_falta(tmp_path, monkeypatch):
    monkeypatch.setattr(coletar, "PAGINAS", tmp_path)
    c = Cliente(250)
    assert len(coletar.do_tema(c, 1, 2024)) == 250 and c.pedidos == 3
    coletar.do_tema(c, 1, 2024)
    assert c.pedidos == 3                                  # a segunda vez lê do disco
    with pytest.raises(RuntimeError, match="vieram 230 de 250"):
        coletar.do_tema(Cliente(250, corta=20), 2, 2024)


def test_nova_ementa_nao_entra():
    assert coletar.limpar("Altera a Lei  X.  NOVA EMENTA: Institui a política Y.") == "Altera a Lei X."
    assert coletar.limpar(None) == ""


def test_palavras_sem_acento_e_numero_vira_marca():
    assert classico.palavras("Altera a Lei nº 10.741, de 1º/10/2003 (Pessoa Idosa)") == ["altera", "a", "lei", "nº"[:1], "0", "de", "0", "0", "pessoa", "idosa"]


def test_corte_escolhido_e_o_melhor_de_cada_tema():
    certas = np.array([[1, 0], [1, 0], [0, 1], [0, 1]], bool)
    chance = np.array([[.3, .6], [.35, .2], [.2, .9], [.1, .8]])
    cortes = classico.melhor_corte(certas, chance)
    assert .2 < cortes[0] <= .3 and .6 < cortes[1] <= .8
    assert ((chance >= cortes) == certas).all()


def test_projeto_sem_tema_acima_do_corte_leva_o_mais_provavel():
    p = classico.decidir(np.array([[.1, .2, .05]]), np.array([.5, .5, .5]))
    assert p.tolist() == [[False, True, False]]


def test_f1_micro_na_mao():
    # acertos 1 + 1, marcados 2 + 1, previstos 1 + 2: 2 × 2 ÷ 6
    k = avaliar.contas([["a", "b"], ["c"]], [["a"], ["c", "d"]])
    assert avaliar.f1_micro(k) == pytest.approx(4 / 6)
    t = avaliar.por_tema([["a", "b"], ["c"]], [["a"], ["c", "d"]])
    assert t["b"] == {"projetos": 1, "f1": 0} and t["a"]["f1"] == 1


def test_concordancia_compara_projetos_diferentes_de_mesma_ementa():
    t = pd.DataFrame({"ementa": ["Dia do Café.", "dia do cafe", "Outra coisa", "Lei 1.234", "Lei 99"], "temas": [["a"], ["a", "b"], ["z"], ["c"], ["c"]]})
    r = avaliar.concordancia(t)
    assert r["pares"] == 2 and r["iguais"] == .5 and r["f1"] == pytest.approx(4 / 5)


def test_triagem_escolhe_o_corte_no_ajuste_e_mede_na_prova():
    n = 1000
    seguranca = np.linspace(0, 1, n)
    certo = seguranca > .3
    t = pd.DataFrame({"principal": "a", "temas": [["a"] if c else ["b"] for c in certo], "seguranca": seguranca})
    pior = t.assign(temas=[["b"]] * n)
    r = avaliar.triagem(t, t)
    assert r["acerto_automatico"] >= .95 and .7 < r["automaticos"] < .76
    q = avaliar.triagem(t, pior)
    assert q["corte"] == r["corte"] and q["acerto_automatico"] == 0


def test_resposta_do_llm_so_vale_com_tema_da_lista_e_projeto_do_lote():
    texto = 'Aqui está:\n[{"id": 1, "temas": ["Saúde"]}, {"id": 2, "temas": ["Inventado"]}, {"id": 9, "temas": ["Saúde"]}, {"id": 3, "temas": []}]'
    assert llm.ler(texto, {1, 2, 3}, {"Saúde"}) == {1: ["Saúde"]}
    assert llm.ler("não sei", {1}, {"Saúde"}) == {} and llm.ler("[quebrado", {1}, {"Saúde"}) == {}


def test_pedido_ao_llm_nao_leva_gabarito_nem_exemplo_da_prova():
    datas = pd.to_datetime(["2024-05-01"] * 50 + ["2025-05-01"] * 50 + ["2026-05-01"] * 50)
    t = pd.DataFrame({"id": range(150), "data": datas, "ementa": [f"ementa número {i} do ano {d.year}" for i, d in enumerate(datas)],
                      "temas": [["Saúde"]] * 100 + [["Segredo"]] * 50})
    lote = t[t["data"] >= "2026-01-01"].head(5)
    texto, temas = llm.pedido(t, lote)
    assert "Segredo" not in texto and temas == {"Saúde"}
    assert texto.count("do ano 2026") == 5 and texto.count("do ano 2025") == llm.EXEMPLOS


def test_regulagem_nao_repete_os_exemplos_do_pedido():
    datas = pd.to_datetime(["2025-05-01"] * 640 + ["2026-05-01"] * 600)
    t = pd.DataFrame({"id": range(1240), "data": datas, "ementa": "x", "temas": [["a"]] * 1240})
    ajuste = llm.amostra(t, "ajuste")
    assert len(ajuste) == 600 and (ajuste["data"] < "2026-01-01").all()
    assert not set(ajuste["id"]) & set(llm.exemplos_do_pedido(t)["id"])
    assert (llm.amostra(t)["data"] >= "2026-01-01").all()


def test_juntar_soma_as_duas_opinioes():
    modelo = {"temas": ["a", "b"], "cortes": [.5, .5]}
    j = pd.DataFrame({"chance": [[.6, .4], [.6, .4]], "llm": [["b"], ["a"]]})
    assert avaliar.juntar(j, modelo, 0, 0) == [["a"], ["a"]]            # sem peso, decide o modelo simples
    assert avaliar.juntar(j, modelo, 9, 5) == [["b"], ["a"]]            # peso alto, decide o LLM
    assert avaliar.juntar(j, modelo, 0, 9) == [["a"], ["a"]]            # nada passa: fica o mais provável
