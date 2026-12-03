import json
import os
import sqlite3
import pandas as pd

RULES_FILE = "rules.json"


def get_connection():
    """Fornece uma conexão com o banco de dados finance.db."""
    return sqlite3.connect("finance.db")


def get_transactions():
    """
    Recupera todas as transações cadastradas no banco de dados.
    Retorna um DataFrame do Pandas ordenado pela data mais recente (DESC).
    """
    with get_connection() as conn:
        query = "SELECT * FROM transactions ORDER BY date DESC"
        df = pd.read_sql_query(query, conn)
    return df


def _sincronizar_regras_do_json(cursor, rules_path=RULES_FILE):
    """Carrega regras de rules.json (se existir) para a tabela rules do SQLite."""
    if not os.path.exists(rules_path):
        return
    try:
        with open(rules_path, "r", encoding="utf-8") as f:
            regras = json.load(f)
        if isinstance(regras, dict) and regras:
            pares = [(k, v) for k, v in regras.items() if k and v]
            if pares:
                cursor.executemany(
                    "INSERT OR REPLACE INTO rules (keyword, category) VALUES (?, ?)",
                    pares,
                )
    except Exception as e:
        print(f"Erro ao sincronizar regras do JSON: {e}")


def init_db():
    """
    Configuração inicial do banco de dados (Schema) e auto-povoamento de regras.
    Prioriza rules.json caso exista; se não existir e a tabela estiver vazia,
    popula com regras iniciais padrão e cria o rules.json.
    """
    with get_connection() as conn:
        cursor = conn.cursor()

        cursor.execute(
            """
            CREATE TABLE IF NOT EXISTS transactions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                date TEXT,
                title TEXT,
                amount REAL,
                source TEXT,
                category TEXT DEFAULT 'Outros',
                UNIQUE(date, title, amount)
            )
            """
        )

        cursor.execute(
            """
            CREATE TABLE IF NOT EXISTS rules (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                keyword TEXT UNIQUE,
                category TEXT
            )
            """
        )

        # 1. Se já existir rules.json, importa para a tabela rules
        _sincronizar_regras_do_json(cursor, RULES_FILE)

        # 2. Se a tabela rules ainda estiver vazia, insere regras iniciais padrão
        cursor.execute("SELECT COUNT(*) FROM rules")
        if cursor.fetchone()[0] == 0:
            regras_iniciais = [
                ("Lider", "Supermercado"),
                ("Panificadorae", "Alimentação Fora"),
                ("Cachorrinhola", "Alimentação Fora"),
                ("Espeto do Cheff", "Alimentação Fora"),
                ("Smash Burguers", "Alimentação Fora"),
                ("Haru", "Alimentação Fora"),
                ("Jeronimo'S", "Alimentação Fora"),
                ("Aliexpress", "Compras Online"),
                ("Alipay", "Compras Online"),
                ("Mercadolivre", "Compras Online"),
                ("Lasa", "Vestuário e Beleza"),
                ("Zerezes", "Vestuário e Beleza"),
                ("Sephora", "Vestuário e Beleza"),
            ]
            cursor.executemany(
                "INSERT OR IGNORE INTO rules (keyword, category) VALUES (?, ?)",
                regras_iniciais,
            )

        # Garante que rules.json exista com o conteúdo atual da tabela rules
        if not os.path.exists(RULES_FILE):
            cursor.execute("SELECT keyword, category FROM rules")
            regras_atuais = {k: v for k, v in cursor.fetchall()}
            with open(RULES_FILE, "w", encoding="utf-8") as f:
                json.dump(regras_atuais, f, ensure_ascii=False, indent=2)

        conn.commit()