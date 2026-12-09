"""Aplica un archivo SQL sentencia a sentencia contra Postgres/PGlite y lista TODOS los errores.

Uso: apps/api/.venv/bin/python tools/dev-db/apply_sql.py db/schema.sql [db/seed.sql ...] [--url "host=... "] [--stop]
Ignora las meta-ordenes de psql (lineas que empiezan por barra invertida, \\echo se imprime).
"""
import sys

import psycopg

DEFAULT_URL = "host=127.0.0.1 port=5433 user=postgres dbname=postgres password=dev"


def split_statements(sql: str) -> list[str]:
    out: list[str] = []
    buf: list[str] = []
    i, n = 0, len(sql)
    dollar: str | None = None
    while i < n:
        c = sql[i]
        if dollar:
            if sql.startswith(dollar, i):
                buf.append(dollar)
                i += len(dollar)
                dollar = None
                continue
            buf.append(c)
            i += 1
        elif c == "-" and sql.startswith("--", i):
            j = sql.find("\n", i)
            j = n if j == -1 else j
            i = j
        elif c == "'":
            j = i + 1
            while j < n:
                if sql[j] == "'":
                    if j + 1 < n and sql[j + 1] == "'":
                        j += 2
                        continue
                    break
                j += 1
            buf.append(sql[i : j + 1])
            i = j + 1
        elif c == "$":
            j = i + 1
            while j < n and (sql[j].isalnum() or sql[j] == "_"):
                j += 1
            if j < n and sql[j] == "$":
                dollar = sql[i : j + 1]
                buf.append(dollar)
                i = j + 1
            else:
                buf.append(c)
                i += 1
        elif c == "\\" and sql.startswith("\\gset", i):
            out.append("\x01" + "".join(buf).strip())
            buf = []
            i += len("\\gset")
        elif c == ";":
            stmt = "".join(buf).strip()
            if stmt:
                out.append(stmt)
            buf = []
            i += 1
        elif c == "\\" and (i == 0 or sql[i - 1] == "\n") and not "".join(buf).strip():
            j = sql.find("\n", i)
            j = n if j == -1 else j
            line = sql[i:j]
            if line.startswith("\\echo"):
                out.append("\x00" + line[5:].strip().strip("'"))
            i = j
        else:
            buf.append(c)
            i += 1
    tail = "".join(buf).strip()
    if tail:
        out.append(tail)
    return out


def main() -> int:
    argv = sys.argv[1:]
    url = DEFAULT_URL
    stop = "--stop" in argv
    if "--url" in argv:
        k = argv.index("--url")
        url = argv[k + 1]
        del argv[k : k + 2]
    files = [a for a in argv if not a.startswith("--")]
    errors = 0
    variables: dict[str, str] = {}
    with psycopg.connect(url, autocommit=True) as conn:
        conn.add_notice_handler(lambda d: print(f"  [{d.severity}] {d.message_primary}"))
        for path in files:
            stmts = split_statements(open(path, encoding="utf-8").read())
            print(f"== {path}: {len(stmts)} sentencias")
            for k, stmt in enumerate(stmts, 1):
                if stmt.startswith("\x00"):
                    print(stmt[1:])
                    continue
                gset = stmt.startswith("\x01")
                if gset:
                    stmt = stmt[1:]
                for name, val in variables.items():
                    stmt = stmt.replace(f":'{name}'", "'" + val.replace("'", "''") + "'")
                try:
                    cur = conn.execute(stmt)  # type: ignore[arg-type]
                    if gset:
                        row = cur.fetchone()
                        assert row is not None and cur.description is not None
                        for d, v in zip(cur.description, row, strict=True):
                            variables[d.name] = str(v)
                        continue
                    if cur.description:
                        print(" | ".join(d.name for d in cur.description))
                        for row in cur.fetchall():
                            print(" | ".join(str(v) for v in row))
                except psycopg.Error as e:
                    errors += 1
                    first = stmt.replace("\n", " ")[:110]
                    print(f"ERROR #{k}: {str(e).splitlines()[0]}\n   -> {first}")
                    if stop:
                        return 1
    print(f"== errores: {errors}")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
