import re
import sqlite3
import pandas as pd
from src.processor import classificar_transacao


def importar_ofx(arquivo_enviado):
    """
    Lê o arquivo OFX do Nubank, extrai as transações, aplica categorização
    automática e salva no SQLite evitando duplicatas.
    """
    if hasattr(arquivo_enviado, "read"):
        conteudo_bytes = arquivo_enviado.read()
        try:
            conteudo = conteudo_bytes.decode("utf-8")
        except UnicodeDecodeError:
            conteudo = conteudo_bytes.decode("latin-1")
    else:
        with open(arquivo_enviado, "r", encoding="utf-8", errors="ignore") as f:
            conteudo = f.read()

    transacoes = []
    blocos = conteudo.split("<STMTTRN>")

    for bloco in blocos[1:]:
        try:
            match_data = re.search(r"<DTPOSTED>(\d{8})", bloco)
            match_valor = re.search(r"<TRNAMT>(-?\d+\.?\d*)", bloco)
            match_memo = re.search(r"<MEMO>(.*?)(?:</MEMO>|\r?\n|<|$)", bloco)

            if match_data and match_valor:
                data_str = match_data.group(1)[:8]
                data = pd.to_datetime(data_str, format="%Y%m%d").strftime("%Y-%m-%d")

                valor = float(match_valor.group(1)) * -1

                titulo = match_memo.group(1).strip() if match_memo else "Sem descrição"
                titulo = re.sub(r"<.*?>", "", titulo)

                transacoes.append(
                    {
                        "date": data,
                        "title": titulo,
                        "amount": valor,
                        "source": "OFX_NUBANK",
                    }
                )
        except Exception:
            continue

    if not transacoes:
        return 0

    df = pd.DataFrame(transacoes)
    novos_dados = 0

    with sqlite3.connect("finance.db") as conn:
        cursor = conn.cursor()
        for _, row in df.iterrows():
            cursor.execute(
                """
                SELECT 1 FROM transactions
                WHERE date = ? AND title = ? AND amount = ?
                """,
                (row["date"], row["title"], row["amount"]),
            )

            if cursor.fetchone() is None:
                categoria = classificar_transacao(row["title"])
                cursor.execute(
                    """
                    INSERT INTO transactions (date, title, amount, source, category)
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    (row["date"], row["title"], row["amount"], row["source"], categoria),
                )
                novos_dados += 1
        conn.commit()

    return novos_dados


def importar_csv_nubank(arquivo_processado, nome_original):
    """
    Valida o nome do arquivo Nubank_yyyy-mm-dd.csv, normaliza os dados
    e insere novas transações no SQLite sem duplicar.
    """
    if not re.match(
        r"^Nubank_\d{4}-\d{2}-\d{2}\.csv$", nome_original, re.IGNORECASE
    ):
        raise ValueError(
            f"O arquivo '{nome_original}' não segue o padrão 'Nubank_yyyy-mm-dd.csv'"
        )

    df = pd.read_csv(arquivo_processado)

    if not all(col in df.columns for col in ["date", "title", "amount"]):
        raise ValueError("O CSV deve conter as colunas: date, title, amount")

    df["amount"] = (
        df["amount"]
        .astype(str)
        .str.replace('"', "", regex=False)
        .str.strip()
        .str.replace(",", ".", regex=False)
        .str.replace(" ", "", regex=False)
    )
    df["amount"] = pd.to_numeric(df["amount"], errors="coerce")
    df = df.dropna(subset=["amount"])
    df["source"] = "CSV_NUBANK"

    novos_dados = 0
    with sqlite3.connect("finance.db") as conn:
        cursor = conn.cursor()
        for _, row in df.iterrows():
            cursor.execute(
                """
                SELECT 1 FROM transactions
                WHERE date = ? AND title = ? AND amount = ?
                """,
                (row["date"], row["title"], row["amount"]),
            )

            if cursor.fetchone() is None:
                categoria = classificar_transacao(row["title"])
                cursor.execute(
                    """
                    INSERT INTO transactions (date, title, amount, source, category)
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    (row["date"], row["title"], row["amount"], row["source"], categoria),
                )
                novos_dados += 1
        conn.commit()

    return novos_dados