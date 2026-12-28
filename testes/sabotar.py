"""Devolve cada erro ao código, numa cópia, e confere que algum teste cai. Rodar: python testes/sabotar.py"""
import shutil
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
ERROS = [
    ("aceita coleta incompleta", "coletar.py", "if len(linhas) != total:", "if False:"),
    ("lê a ementa escrita depois da classificação", "coletar.py", 'flags=re.I)[0]', 'flags=re.I)[-1]'),
    ("número vira palavra própria", "classico.py", '" 0 ", s)', "lambda m: m.group(), s)"),
    ("projeto pode sair sem tema", "classico.py", "    p[np.arange(len(p)), chance.argmax(1)] = True\n", ""),
    ("um corte só para todos os temas", "classico.py", "grade[notas.argmax(0)]", "grade[np.full(notas.shape[1], notas.mean(1).argmax())]"),
    ("F1 esquece os temas previstos a mais", "avaliar.py", "k[:, 1].sum() + k[:, 2].sum()", "2 * k[:, 1].sum()"),
    ("corte da triagem escolhido na prova", "avaliar.py", "a = ajuste.assign(certo=acerto(ajuste))", "a = prova.assign(certo=acerto(prova))"),
    ("concordância compara o projeto com ele mesmo", "avaliar.py", 'g.sample(2, random_state=0)["temas"].tolist()', 'g["temas"].tolist()[:1] * 2'),
    ("aceita tema inventado pelo LLM", "llm.py", ' and set(i["temas"]) <= temas', ""),
    ("exemplos do pedido saem da prova", "llm.py", 't[(t["data"] >= AJUSTE) & (t["data"] < PROVA)].sample(EXEMPLOS', 't[t["data"] >= PROVA].sample(EXEMPLOS'),
    ("regulagem usa os exemplos do pedido", "llm.py", 'livres[~livres["id"].isin(exemplos_do_pedido(t)["id"])]', "livres"),
    ("combinação ignora o LLM", "avaliar.py", "chance + peso * marca - sobra", "chance - sobra"),
]


def sabotar(erro):
    nome, arquivo, certo, errado = erro
    with tempfile.TemporaryDirectory() as pasta:
        copia = Path(pasta)
        for d in ("triagem", "testes"):
            shutil.copytree(RAIZ / d, copia / d, ignore=shutil.ignore_patterns("__pycache__"))
        alvo = copia / "triagem" / arquivo
        texto = alvo.read_text(encoding="utf-8")
        if texto.count(certo) != 1:
            return nome, None, f"trecho aparece {texto.count(certo)} vezes: sabotagem desatualizada"
        alvo.write_text(texto.replace(certo, errado), encoding="utf-8")
        r = subprocess.run([sys.executable, "-m", "pytest", "-q", "-x", "testes/test_triagem.py", "-p", "no:cacheprovider"], cwd=copia, capture_output=True, text=True, encoding="utf-8", errors="replace")
        caiu = [l.split("::")[1].split(" ")[0] for l in r.stdout.splitlines() if l.startswith("FAILED")]
        return nome, bool(r.returncode == 1 and caiu), caiu


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    # com a suíte já falhando, toda sabotagem pareceria pega
    if subprocess.run([sys.executable, "-m", "pytest", "-q", "testes/test_triagem.py", "-p", "no:cacheprovider"], cwd=RAIZ, capture_output=True).returncode:
        sys.exit("A suíte falha sem sabotagem: conserte antes.")
    with ThreadPoolExecutor(4) as fila:
        resultado = list(fila.map(sabotar, ERROS))
    for nome, pego, teste in resultado:
        print("PEGO  " if pego else "PASSOU", nome, "->", teste)
    pegos = sum(bool(p) for _, p, _ in resultado)
    print(f"{pegos} de {len(ERROS)} erros pegos")
    sys.exit(pegos != len(ERROS))
