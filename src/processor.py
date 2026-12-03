import json
import os
import sqlite3
import pandas as pd

RULES_FILE = "rules.json"


def carregar_regras(rules_path=RULES_FILE, db_path="finance.db"):
    """
    Retorna lista de tuplas (keyword, category).
    Lê prioritariamente do rules.json; se não existir, lê da tabela rules do SQLite.
    """
    if os.path.exists(rules_path):
        try:
            with open(rules_path, "r", encoding="utf-8") as f:
                dados = json.load(f)
            if isinstance(dados, dict):
                return [(str(k), str(v)) for k, v in dados.items() if k and v]
        except Exception as e:
            print(f"Erro ao ler {rules_path}: {e}")

    conn = sqlite3.connect(db_path)
    cursor = conn.cursor()
    try:
        cursor.execute("SELECT keyword, category FROM rules")
        regras = cursor.fetchall()
    except sqlite3.OperationalError:
        regras = []
    finally:
        conn.close()
    return regras


def adicionar_regra(keyword, category, rules_path=RULES_FILE, db_path="finance.db"):
    """
    Salva ou atualiza uma regra no rules.json (persistente mesmo sem finance.db)
    e também espelha na tabela rules do SQLite.
    """
    chave = keyword.strip()
    categoria = category.strip()
    if not chave or not categoria:
        return

    regras_dict = {}
    if os.path.exists(rules_path):
        try:
            with open(rules_path, "r", encoding="utf-8") as f:
                carregado = json.load(f)
                if isinstance(carregado, dict):
                    regras_dict = carregado
        except Exception:
            regras_dict = {}

    regras_dict[chave] = categoria
    with open(rules_path, "w", encoding="utf-8") as f:
        json.dump(regras_dict, f, ensure_ascii=False, indent=2)

    conn = sqlite3.connect(db_path)
    cursor = conn.cursor()
    try:
        cursor.execute(
            "INSERT OR REPLACE INTO rules (keyword, category) VALUES (?, ?)",
            (chave, categoria),
        )
        conn.commit()
    except Exception as e:
        print(f"Erro ao salvar regra no SQLite: {e}")
    finally:
        conn.close()


def classificar_transacao(titulo):
    """
    Analisa um título de transação e retorna a categoria correspondente.
    Se nenhuma regra for encontrada, retorna 'Outros'.
    """
    if not titulo:
        return "Outros"

    regras = carregar_regras()
    for keyword, category in regras:
        if keyword.lower() in str(titulo).lower():
            return category

    return "Outros"


def reclassificar_todas_transacoes(db_path="finance.db"):
    """
    Reaplica as regras atuais (do rules.json / banco) a todas as transações
    salvas na tabela transactions.
    """
    regras = carregar_regras(db_path=db_path)

    conn = sqlite3.connect(db_path)
    cursor = conn.cursor()
    try:
        cursor.execute("SELECT id, title FROM transactions")
        transacoes = cursor.fetchall()

        for t_id, title in transacoes:
            nova_categoria = "Outros"
            if title:
                for keyword, category in regras:
                    if keyword.lower() in str(title).lower():
                        nova_categoria = category
                        break
            cursor.execute(
                "UPDATE transactions SET category = ? WHERE id = ?",
                (nova_categoria, t_id),
            )
        conn.commit()
    finally:
        conn.close()


def calcular_fatura_competencia(df_transacoes, dia_vencimento):
    """
    Calcula a competência das transações de acordo com o ciclo da fatura.

    Regras:
    - O vencimento deve estar entre os dias 1 e 27.
    - O fechamento ocorre 8 dias corridos antes do vencimento.
    - O próprio dia do fechamento pertence à fatura que está fechando.
    - Compras após o fechamento pertencem à próxima fatura.
    - A competência corresponde ao mês anterior ao vencimento da fatura.
    """
    if df_transacoes.empty:
        return df_transacoes

    if not 1 <= dia_vencimento <= 27:
        raise ValueError("O dia de vencimento deve estar entre 1 e 27.")

    df = df_transacoes.copy()
    df["date"] = pd.to_datetime(df["date"])

    def definir_fatura(data):
        vencimento = (
            pd.Timestamp(year=data.year, month=data.month, day=1)
            + pd.DateOffset(months=1)
        )
        vencimento = vencimento.replace(day=dia_vencimento)

        fechamento = vencimento - pd.Timedelta(days=8)

        if data > fechamento:
            vencimento_fatura = vencimento + pd.DateOffset(months=1)
        else:
            vencimento_fatura = vencimento

        competencia = vencimento_fatura - pd.DateOffset(months=1)
        return competencia.strftime("%Y-%m")

    df["fatura_ref"] = df["date"].apply(definir_fatura)
    return df


def gerar_resumo_categorias(df_transacoes):
    """
    Gera a tabela dinâmica por categoria e competência (fatura_ref),
    adiciona a linha 'Total' (soma apenas das categorias de gastos/estornos)
    e a linha 'Valor Pago' (baseada em 'Pagamento recebido' da competência seguinte).
    """
    if df_transacoes.empty:
        return pd.DataFrame()

    df = df_transacoes.copy()
    mask_pagamento = df["title"].str.contains(
        "Pagamento recebido", case=False, na=False
    )

    # Gastos e estornos (exclui linhas de pagamento recebido)
    df_gastos = df[~mask_pagamento].copy()

    pivot = pd.pivot_table(
        df_gastos,
        values="amount",
        index="category",
        columns="fatura_ref",
        aggfunc="sum",
        fill_value=0.0,
    )

    # Linha 'Total' calculada apenas sobre as categorias de gastos/estornos
    linha_total = pivot.sum(axis=0)
    linha_total.name = "Total"

    # Linha 'Valor Pago' referente à competência anterior
    df_pagamentos = df[mask_pagamento].copy()
    linha_pago = pd.Series(0.0, index=pivot.columns, name="Valor Pago")

    if not df_pagamentos.empty:
        periodos_pgto = pd.to_datetime(df_pagamentos["fatura_ref"] + "-01")
        competencia_quitada = (periodos_pgto - pd.DateOffset(months=1)).dt.strftime(
            "%Y-%m"
        )
        df_pagamentos["competencia_quitada"] = competencia_quitada
        df_pagamentos["valor_pago_abs"] = df_pagamentos["amount"].abs()

        serie_pagos = df_pagamentos.groupby("competencia_quitada")[
            "valor_pago_abs"
        ].sum()

        for col in pivot.columns:
            if col in serie_pagos.index:
                linha_pago[col] = float(serie_pagos[col])

    return pd.concat(
        [pivot, linha_total.to_frame().T, linha_pago.to_frame().T],
        axis=0,
    )

def remover_regra(keyword, rules_path=RULES_FILE, db_path="finance.db"):
    """
    Remove uma palavra-chave do rules.json e da tabela rules do SQLite.
    """
    chave = str(keyword).strip()
    if not chave:
        return False

    regras_dict = {}
    if os.path.exists(rules_path):
        try:
            with open(rules_path, "r", encoding="utf-8") as f:
                carregado = json.load(f)
                if isinstance(carregado, dict):
                    regras_dict = carregado
        except Exception:
            regras_dict = {}

    # Remove ignorando diferença de maiúsculas/minúsculas se necessário
    chaves_para_remover = [
        k for k in regras_dict.keys() if k.lower() == chave.lower()
    ]
    for k in chaves_para_remover:
        del regras_dict[k]

    with open(rules_path, "w", encoding="utf-8") as f:
        json.dump(regras_dict, f, ensure_ascii=False, indent=2)

    conn = sqlite3.connect(db_path)
    cursor = conn.cursor()
    try:
        cursor.execute(
            "DELETE FROM rules WHERE LOWER(keyword) = LOWER(?)",
            (chave,),
        )
        conn.commit()
    except Exception as e:
        print(f"Erro ao remover regra no SQLite: {e}")
    finally:
        conn.close()

    return True