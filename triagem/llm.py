"""Pede a mesma classificação a um LLM, numa amostra sorteada da prova.

    python -m triagem.llm claude claude-haiku-5-5
    python -m triagem.llm agy gemini-4-hydrogen-medium
    python -m triagem.llm claude claude-sonnet-5-6 ajuste

O pedido leva a lista oficial de temas e 40 projetos já classificados. Cada lote fica em registro/llm/<período>/<modelo>.jsonl
assim que chega, e rodar de novo só pede o que falta. Usa os planos já assinados (linha de comando), sem chave de API.
"""
import json
import re
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor

from triagem import AJUSTE, PROVA, REGISTRO
from triagem.classico import carregar

AMOSTRA, LOTE, EXEMPLOS = 600, 25, 40
SISTEMA = "Você classifica projetos de lei da Câmara dos Deputados. Responda só com JSON, sem comentário."


def exemplos_do_pedido(t):
    return t[(t["data"] >= AJUSTE) & (t["data"] < PROVA)].sample(EXEMPLOS, random_state=1)


def amostra(t, periodo="prova"):
    """A do ajuste serve para regular a combinação com o modelo simples, e não repete os exemplos do pedido."""
    if periodo == "prova":
        return t[t["data"] >= PROVA].sample(AMOSTRA, random_state=2026)
    livres = t[(t["data"] >= AJUSTE) & (t["data"] < PROVA)]
    return livres[~livres["id"].isin(exemplos_do_pedido(t)["id"])].sample(AMOSTRA, random_state=2025)


def pedido(t, lote):
    temas = sorted({x for l in t.loc[t["data"] < PROVA, "temas"] for x in l})
    exemplos = exemplos_do_pedido(t)
    partes = ["Marque os temas de cada projeto de lei, como fariam os servidores da Câmara. Um projeto pode ter mais de um tema; "
              "marque só os que tratam do assunto principal. Use os nomes exatamente como estão na lista.", "\nTemas:", *(f"- {x}" for x in temas),
              "\nProjetos já classificados:", *(json.dumps({"ementa": l.ementa, "temas": l.temas}, ensure_ascii=False) for l in exemplos.itertuples()),
              '\nClassifique estes. Responda com uma lista JSON, um item por projeto, no formato [{"id": 123, "temas": ["..."]}]:',
              *(json.dumps({"id": l.id, "ementa": l.ementa}, ensure_ascii=False) for l in lote.itertuples())]
    return "\n".join(partes), set(temas)


def ler(texto, ids, temas):
    """Aceita só projeto do lote com temas da lista. O que faltar volta para a fila."""
    achado = re.search(r"\[.*\]", texto, re.S)
    if not achado:
        return {}
    try:
        lista = json.loads(achado.group())
    except ValueError:
        return {}
    return {i["id"]: i["temas"] for i in lista if isinstance(i, dict) and i.get("id") in ids and i.get("temas") and set(i["temas"]) <= temas}


def chamar(programa, modelo, texto):
    """Devolve (resposta, tokens de entrada, tokens de saída). O agy não informa tokens."""
    with tempfile.TemporaryDirectory() as vazia:        # pasta vazia: nenhum contexto de projeto entra no pedido
        if programa == "claude":
            r = subprocess.run(["claude", "-p", "--model", modelo, "--system-prompt", SISTEMA, "--tools", "", "--setting-sources", "", "--strict-mcp-config",
                                "--no-session-persistence", "--output-format", "json"], input=texto, cwd=vazia, capture_output=True, text=True, encoding="utf-8", timeout=400)
            j = json.loads(r.stdout)
            j = j[-1] if isinstance(j, list) else j
            u = j["usage"]
            return j["result"], u["input_tokens"] + u.get("cache_read_input_tokens", 0) + u.get("cache_creation_input_tokens", 0), u["output_tokens"]
        r = subprocess.run(["agy", "--model", modelo, "--mode", "plan", f"--print={SISTEMA}\n{texto}"], cwd=vazia, capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=400, stdin=subprocess.DEVNULL)
        return r.stdout, None, None


def main(programa, modelo, periodo="prova"):
    t = carregar()
    destino = REGISTRO / "llm" / periodo / f"{modelo}.jsonl"
    destino.parent.mkdir(parents=True, exist_ok=True)
    s = amostra(t, periodo)
    for volta in range(3):
        feitos = {json.loads(l)["id"] for l in destino.read_text(encoding="utf-8").splitlines()} if destino.exists() else set()
        falta = s[~s["id"].isin(feitos)]
        blocos = [falta.iloc[i:i + LOTE] for i in range(0, len(falta), LOTE)]
        if not blocos:
            break

        def fazer(bloco):
            texto, temas = pedido(t, bloco)
            inicio = time.time()
            try:
                resposta, entrada, saida = chamar(programa, modelo, texto)
            except (subprocess.TimeoutExpired, ValueError, KeyError) as erro:
                print(f"lote perdido: {erro!r}"[:200], file=sys.stderr)
                return []
            r = ler(resposta, set(bloco["id"]), temas)
            custo = {"segundos": round((time.time() - inicio) / len(bloco), 2), "entrada": entrada and round(entrada / len(bloco)), "saida": saida and round(saida / len(bloco))}
            return [{"id": int(i), "temas": x, **custo} for i, x in r.items()]

        with ThreadPoolExecutor(4) as fila, destino.open("a", encoding="utf-8") as f:
            for linhas in fila.map(fazer, blocos):
                f.writelines(json.dumps(l, ensure_ascii=False) + "\n" for l in linhas)
                f.flush()
    total = len(destino.read_text(encoding="utf-8").splitlines())
    print(f"{modelo}, {periodo}: {total} de {len(s)} classificados")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main(*sys.argv[1:])
