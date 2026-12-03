import pandas as pd
import plotly.graph_objects as go

MESES_PT = {
    1: "Janeiro",
    2: "Fevereiro",
    3: "Março",
    4: "Abril",
    5: "Maio",
    6: "Junho",
    7: "Julho",
    8: "Agosto",
    9: "Setembro",
    10: "Outubro",
    11: "Novembro",
    12: "Dezembro",
}


def formatar_nome_mes(competencia_str):
    """
    Converte 'YYYY-MM' (ex: '2026-04') para 'Abril/2026'.
    """
    try:
        ano, mes = map(int, str(competencia_str).split("-"))
        nome_mes = MESES_PT.get(mes, str(mes))
        return f"{nome_mes}/{ano}"
    except Exception:
        return str(competencia_str)


def _preparar_base_gastos(df_transacoes, categorias_selecionadas=None):
    """
    Filtra transações válidas para gráficos de gastos:
    - Exclui 'Pagamento recebido'
    - Mantém estornos (valores negativos)
    - Normaliza data apenas para o dia (sem hora)
    - Aplica filtro opcional de categorias
    """
    if df_transacoes is None or df_transacoes.empty:
        return pd.DataFrame()

    df = df_transacoes.copy()
    df["date"] = pd.to_datetime(df["date"]).dt.normalize()
    df = df[~df["title"].str.contains("Pagamento recebido", case=False, na=False)]

    if categorias_selecionadas is not None:
        if len(categorias_selecionadas) == 0:
            return pd.DataFrame()
        df = df[df["category"].isin(categorias_selecionadas)]

    return df


def criar_grafico_mensal_empilhado(df_transacoes, categorias_selecionadas=None):
    """
    Gráfico de barras empilhadas por mês (fatura_ref) com colunas mais finas.
    A altura total de cada barra é a soma das categorias selecionadas.
    """
    df = _preparar_base_gastos(df_transacoes, categorias_selecionadas)
    if df.empty or "fatura_ref" not in df.columns:
        return None

    competencias_ordenadas = sorted(df["fatura_ref"].dropna().unique().tolist())
    rotulos_meses = [formatar_nome_mes(c) for c in competencias_ordenadas]

    tabela = pd.pivot_table(
        df,
        values="amount",
        index="fatura_ref",
        columns="category",
        aggfunc="sum",
        fill_value=0.0,
    ).reindex(competencias_ordenadas, fill_value=0.0)

    fig = go.Figure()
    for categoria in tabela.columns:
        valores = tabela[categoria].tolist()
        fig.add_trace(
            go.Bar(
                x=rotulos_meses,
                y=valores,
                name=categoria,
                width=0.45,
                customdata=[categoria] * len(rotulos_meses),
                hovertemplate=(
                    "<b>%{x}</b><br>"
                    "Categoria: %{customdata}<br>"
                    "Valor: R$ %{y:,.2f}<extra></extra>"
                ),
            )
        )

    totais = tabela.sum(axis=1).tolist()
    fig.add_trace(
        go.Scatter(
            x=rotulos_meses,
            y=totais,
            mode="text",
            text=[f"R$ {t:,.2f}" for t in totais],
            textposition="top center",
            showlegend=False,
            hoverinfo="skip",
        )
    )

    fig.update_layout(
        barmode="stack",
        bargap=0.35,
        title="Gastos Totais por Mês (Empilhado por Categoria)",
        xaxis_title="Mês de Competência",
        yaxis_title="Valor Total (R$)",
        legend_title="Categorias",
        hovermode="x unified",
        template="plotly_white",
    )
    return fig


def criar_grafico_evolucao_fatura_area(
    df_transacoes, competencia_str, categorias_selecionadas=None
):
    """
    Gráfico de área empilhada mostrando a evolução acumulada da fatura
    ao longo dos dias da competência (apenas dia/data, ignorando hora).
    Cada área representa uma categoria.
    """
    df = _preparar_base_gastos(df_transacoes, categorias_selecionadas)
    if df.empty or "fatura_ref" not in df.columns:
        return None

    df_mes = df[df["fatura_ref"] == competencia_str].copy()
    if df_mes.empty:
        return None

    df_mes["dia_data"] = df_mes["date"].dt.date
    dias_ordenados = sorted(df_mes["dia_data"].unique())

    pivot_dia = pd.pivot_table(
        df_mes,
        values="amount",
        index="dia_data",
        columns="category",
        aggfunc="sum",
        fill_value=0.0,
    ).reindex(dias_ordenados, fill_value=0.0)

    # Evolução acumulada da fatura por categoria ao longo dos dias
    pivot_acumulado = pivot_dia.cumsum()
    eixo_x_datas = [d.strftime("%d/%m") for d in dias_ordenados]

    fig = go.Figure()
    for categoria in pivot_acumulado.columns:
        fig.add_trace(
            go.Scatter(
                x=eixo_x_datas,
                y=pivot_acumulado[categoria].tolist(),
                name=categoria,
                mode="lines",
                stackgroup="one",
                customdata=[categoria] * len(eixo_x_datas),
                hovertemplate=(
                    "<b>Dia %{x}</b><br>"
                    "Categoria: %{customdata}<br>"
                    "Acumulado: R$ %{y:,.2f}<extra></extra>"
                ),
            )
        )

    fig.update_layout(
        title=f"Evolução Acumulada da Fatura — {formatar_nome_mes(competencia_str)}",
        xaxis_title="Dia",
        yaxis_title="Valor Acumulado (R$)",
        legend_title="Categorias",
        hovermode="x unified",
        template="plotly_white",
    )
    return fig