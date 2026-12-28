"""Refaz os números publicados em SQL, a partir das previsões, e compara com registro/avaliacao.json.

    python testes/conferir.py              # tudo tem de bater
    python testes/conferir.py --sabotar    # muda um número por vez e confere que a falta aparece
"""
import copy
import json
import sys
from pathlib import Path

import duckdb

RAIZ = Path(__file__).resolve().parent.parent
sys.stdout.reconfigure(encoding="utf-8")
b = duckdb.connect()
b.execute(f"""
create view prova as select * from '{(RAIZ / 'dados/prova_classico.parquet').as_posix()}';
create view ajuste as select * from '{(RAIZ / 'dados/ajuste_classico.parquet').as_posix()}';
create view oficial as select * from '{(RAIZ / 'dados/projetos.parquet').as_posix()}';
create view llm as select * exclude(filename), regexp_extract(filename, '([^/\\\\]+)[.]jsonl', 1) modelo
  from read_json('{(RAIZ / 'registro/llm/prova').as_posix()}/*.jsonl', filename=true, columns={{id:'BIGINT', temas:'VARCHAR[]'}});
""")


def um(sql):
    return b.execute(sql).fetchone()


def refazer(corte_publicado):
    f1 = "2.0 * sum(len(list_intersect(o.temas, {0}))) / sum(len(o.temas) + len({0}))"
    r = {("prova", "projetos"): um("select count(*) from prova")[0],
         ("prova", "f1"): um(f"select {f1.format('p.previsto')} from prova p join oficial o using (id)")[0],
         ("treino",): um("select count(*) from oficial where data < '2026-01-01'")[0]}
    for tema, n, nota in b.execute("""
        with c as (select id, unnest(temas) tema from oficial where data >= '2026-01-01'), p as (select id, unnest(previsto) tema from prova)
        select coalesce(c.tema, p.tema), count(c.id), 2.0 * count(*) filter (where c.id is not null and p.id is not null) / (count(c.id) + count(p.id))
        from c full join p on c.id = p.id and c.tema = p.tema group by 1 having count(c.id) > 0""").fetchall():
        r["prova", "por_tema", tema, "projetos"], r["prova", "por_tema", tema, "f1"] = n, nota
    corte = um("""with a as (select seguranca, avg(list_contains(temas, principal)::int) over (order by seguranca desc rows unbounded preceding) q from ajuste)
                  select min(seguranca) from a where q >= 0.95""")[0]
    r["triagem", "corte"] = corte
    # as fatias usam o corte publicado: é ele que a página aplica
    r["triagem", "automaticos"], r["triagem", "acerto_automatico"], r["triagem", "acerto_revisao"] = um(f"""
        select avg((seguranca >= {corte_publicado!r})::int), avg(list_contains(temas, principal)::int) filter (where seguranca >= {corte_publicado!r}),
               avg(list_contains(temas, principal)::int) filter (where seguranca < {corte_publicado!r}) from prova""")
    for modelo, n, nota, simples in b.execute(f"""select modelo, count(*), {f1.format('l.temas')}, {f1.format('p.previsto')}
            from llm l join oficial o using (id) join prova p using (id) group by 1""").fetchall():
        r["llm", modelo, "projetos"], r["llm", modelo, "f1"], r["llm", modelo, "simples"] = n, nota, simples
    return r


# O corte é a segurança de um projeto da lista ordenada: um arredondamento diferente na máquina escolhe o projeto vizinho.
TOLERANCIA = {("triagem", "corte"): 2e-3}


def diferencas(publicado, refeito):
    faltas = []
    for caminho, certo in refeito.items():
        valor = publicado
        for c in caminho:
            valor = valor.get(c, {}) if isinstance(valor, dict) else {}
        if not isinstance(valor, (int, float)) or abs(valor - certo) > TOLERANCIA.get(caminho, 1e-6):      # Linux e Windows diferem na 8ª casa
            faltas.append(f"{' › '.join(caminho)}: publicado {valor}, refeito {certo}")
    return faltas


if __name__ == "__main__":
    publicado = json.loads((RAIZ / "registro" / "avaliacao.json").read_text(encoding="utf-8"))
    refeito = refazer(publicado["triagem"]["corte"])
    faltas = diferencas(publicado, refeito)
    print("\n".join(faltas) or f"tudo bate: {len(refeito)} números refeitos em SQL")
    if "--sabotar" in sys.argv and not faltas:
        for caminho in (("prova", "f1"), ("triagem", "corte"), ("triagem", "acerto_automatico"), ("llm", next(iter(publicado["llm"])), "f1"), ("prova", "por_tema", "Saúde", "f1")):
            errado = copy.deepcopy(publicado)
            alvo = errado
            for c in caminho[:-1]:
                alvo = alvo[c]
            alvo[caminho[-1]] += 0.001 + TOLERANCIA.get(caminho, 0)
            pego = diferencas(errado, refeito)
            print("PEGO  " if len(pego) == 1 else "PASSOU", " › ".join(caminho))
            faltas += [] if pego else ["sabotagem passou"]
    sys.exit(bool(faltas))
