"""Histórico de identificações e feedback dos usuários (SQLite)."""
from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path

ESQUEMA = """
CREATE TABLE IF NOT EXISTS identificacoes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    criado_em TEXT NOT NULL,
    especie_id TEXT,
    decisao TEXT NOT NULL,
    confianca REAL,
    similaridade REAL,
    top3 TEXT,
    avisos TEXT,
    local TEXT,
    versao_modelo TEXT,
    tempo_ms REAL,
    feedback_correto INTEGER,
    especie_correta TEXT,
    feedback_em TEXT
);
CREATE INDEX IF NOT EXISTS idx_ident_especie ON identificacoes(especie_id);
"""


class Banco:
    def __init__(self, caminho: Path):
        self.caminho = Path(caminho)
        self.caminho.parent.mkdir(parents=True, exist_ok=True)
        with self.conexao() as c:
            c.executescript(ESQUEMA)

    @contextmanager
    def conexao(self):
        c = sqlite3.connect(self.caminho)
        c.row_factory = sqlite3.Row
        try:
            yield c
            c.commit()
        finally:
            c.close()

    @staticmethod
    def _linha(r: sqlite3.Row) -> dict:
        d = dict(r)
        d["top3"] = json.loads(d["top3"] or "[]")
        d["avisos"] = json.loads(d["avisos"] or "[]")
        if d["feedback_correto"] is not None:
            d["feedback_correto"] = bool(d["feedback_correto"])
        return d

    def inserir(self, especie_id, decisao, confianca, similaridade, top3, avisos, local, versao, tempo_ms) -> int:
        with self.conexao() as c:
            cur = c.execute(
                "INSERT INTO identificacoes (criado_em, especie_id, decisao, confianca, similaridade, top3, avisos,"
                " local, versao_modelo, tempo_ms) VALUES (?,?,?,?,?,?,?,?,?,?)",
                (datetime.now().isoformat(timespec="seconds"), especie_id, decisao, confianca, similaridade,
                 json.dumps(top3, ensure_ascii=False), json.dumps(avisos, ensure_ascii=False), local, versao,
                 tempo_ms))
            return int(cur.lastrowid)

    def listar(self, limite: int = 50, deslocamento: int = 0, especie: str | None = None) -> list[dict]:
        sql = "SELECT * FROM identificacoes"
        params: list = []
        if especie:
            sql += " WHERE especie_id = ?"
            params.append(especie)
        sql += " ORDER BY id DESC LIMIT ? OFFSET ?"
        params += [limite, deslocamento]
        with self.conexao() as c:
            return [self._linha(r) for r in c.execute(sql, params)]

    def obter(self, id_: int) -> dict | None:
        with self.conexao() as c:
            r = c.execute("SELECT * FROM identificacoes WHERE id = ?", (id_,)).fetchone()
            return self._linha(r) if r else None

    def feedback(self, id_: int, correto: bool, especie_correta: str | None) -> bool:
        with self.conexao() as c:
            cur = c.execute(
                "UPDATE identificacoes SET feedback_correto = ?, especie_correta = ?, feedback_em = ? WHERE id = ?",
                (int(correto), especie_correta, datetime.now().isoformat(timespec="seconds"), id_))
            return cur.rowcount > 0

    def apagar(self, id_: int) -> bool:
        with self.conexao() as c:
            return c.execute("DELETE FROM identificacoes WHERE id = ?", (id_,)).rowcount > 0

    def estatisticas(self) -> dict:
        with self.conexao() as c:
            total = c.execute("SELECT COUNT(*) FROM identificacoes").fetchone()[0]
            por_decisao = {r[0]: r[1] for r in c.execute(
                "SELECT decisao, COUNT(*) FROM identificacoes GROUP BY decisao")}
            por_especie = {r[0]: r[1] for r in c.execute(
                "SELECT especie_id, COUNT(*) FROM identificacoes WHERE decisao != 'fora_do_escopo' "
                "GROUP BY especie_id ORDER BY 2 DESC")}
            fb = c.execute("SELECT COUNT(*), COALESCE(SUM(feedback_correto),0) FROM identificacoes "
                           "WHERE feedback_correto IS NOT NULL").fetchone()
            conf_media = c.execute("SELECT AVG(confianca) FROM identificacoes WHERE decisao='identificado'").fetchone()[0]
            tempo = c.execute("SELECT AVG(tempo_ms) FROM identificacoes").fetchone()[0]
            erros = [dict(r) for r in c.execute(
                "SELECT especie_id AS predita, especie_correta AS correta, COUNT(*) AS n FROM identificacoes "
                "WHERE feedback_correto = 0 AND especie_correta IS NOT NULL GROUP BY 1,2 ORDER BY 3 DESC LIMIT 10")]
        return {
            "total": total,
            "por_decisao": por_decisao,
            "por_especie": por_especie,
            "feedback": {"avaliadas": fb[0], "corretas": fb[1],
                         "acuracia_em_campo": (fb[1] / fb[0]) if fb[0] else None,
                         "confusoes_mais_comuns": erros},
            "confianca_media_identificados": conf_media,
            "tempo_medio_ms": tempo,
        }

    def para_retreino(self) -> list[dict]:
        """Fotos com rótulo confirmado pelo usuário (acerto confirmado ou espécie corrigida)."""
        with self.conexao() as c:
            return [dict(r) for r in c.execute(
                "SELECT id, CASE WHEN feedback_correto = 1 THEN especie_id ELSE especie_correta END AS rotulo "
                "FROM identificacoes WHERE (feedback_correto = 1 AND especie_id IS NOT NULL) "
                "OR (feedback_correto = 0 AND especie_correta IS NOT NULL)")]
