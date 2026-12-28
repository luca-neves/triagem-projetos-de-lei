"""Classifica projetos de lei por tema e decide quais vão para revisão de uma pessoa."""
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
DADOS, REGISTRO = RAIZ / "dados", RAIZ / "registro"
PROJETOS = DADOS / "projetos.parquet"       # id, data, ementa e temas oficiais

AJUSTE, PROVA = "2025-01-01", "2026-01-01"  # treina antes do ajuste, escolhe cortes no ajuste, mede na prova
