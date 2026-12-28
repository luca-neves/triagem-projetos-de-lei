"""Abre a página no Chrome em dois tamanhos e confere que o modelo em JavaScript decide como o Python.

    python testes/test_pagina.py            (precisa de playwright e do Chrome instalado)
"""
import json
import sys
from pathlib import Path

import pandas as pd
from playwright.sync_api import sync_playwright

RAIZ = Path(__file__).resolve().parent.parent
sys.stdout.reconfigure(encoding="utf-8")
prova = pd.read_parquet(RAIZ / "dados" / "prova_classico.parquet")
medidas = json.loads((RAIZ / "registro" / "avaliacao.json").read_text(encoding="utf-8"))
(RAIZ / "site" / "conferencia").mkdir(exist_ok=True)
falhas = []


def confere(certo, texto):
    if not certo:
        falhas.append(texto)


with sync_playwright() as p:
    navegador = p.chromium.launch(channel="chrome")
    for largura, altura in ((1707, 930), (390, 844)):
        g = navegador.new_page(viewport={"width": largura, "height": altura}, reduced_motion="reduce")
        erros = []
        g.on("pageerror", lambda e: erros.append(str(e)))
        g.goto((RAIZ / "site" / "index.html").as_uri())
        g.wait_for_function("document.fonts.status==='loaded'")
        g.wait_for_timeout(200)
        confere(not erros, f"{largura}: erro de script {erros}")
        confere(g.evaluate("document.documentElement.scrollWidth<=innerWidth"), f"{largura}: página mais larga que a tela")
        fora = g.evaluate("""[...document.querySelectorAll('svg text')].filter(t=>{const a=t.getBoundingClientRect(),b=t.ownerSVGElement.getBoundingClientRect();
            return a.left<b.left-2||a.right>b.right+2||a.bottom>b.bottom+4}).map(t=>t.textContent)""")
        confere(not fora, f"{largura}: texto fora do gráfico {fora}")
        g.screenshot(path=RAIZ / "site" / "conferencia" / f"{largura}.png", full_page=True)
        if largura > 1000:
            js = g.evaluate("t=>t.map(e=>classificar(e).temas)", prova["ementa"].tolist())
            iguais = sum(set(a) == set(b) for a, b in zip(js, prova["previsto"])) / len(prova)
            print(f"JavaScript e Python marcam os mesmos temas em {iguais:.1%} de {len(prova)} projetos")
            confere(iguais >= 0.99, "o modelo da página não é o do Python")
            confere(f"{medidas['triagem']['acerto_automatico'] * 100:.1f}%".replace(".", ",") in g.text_content("#g2"), "acerto da triagem na página")
            g.click("#limpa")
            confere(g.text_content("#dec b") == "Sem texto", "estado vazio")
            confere(not g.is_visible(".real"), "coluna da Câmara aparece sem projeto da Câmara")
            g.fill("#txt", "Institui o Dia Nacional do Café.")
            confere(g.text_content("#temas .vale button") == "Homenagens e Datas Comemorativas", "ementa digitada")
            g.click("#sorteia")
            confere(g.is_visible(".real") and "Ver na Câmara" in g.text_content("#origem"), "projeto sorteado")
            segundo = g.locator("#temas tbody button").nth(1)
            nome = segundo.text_content()
            segundo.click()
            confere(nome in g.text_content("#porque b"), "clique no tema mostra o porquê")
        print(f"{largura}x{altura}: conferida")
    navegador.close()
print("\n".join(falhas) or "tudo certo")
sys.exit(bool(falhas))
