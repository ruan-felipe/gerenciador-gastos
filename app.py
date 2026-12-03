import streamlit as st
import pandas as pd
from src.database import init_db, get_transactions
from src.utils import importar_csv_nubank, importar_ofx
from src.processor import (
    calcular_fatura_competencia,
    gerar_resumo_categorias,
    reclassificar_todas_transacoes,
    adicionar_regra,
    remover_regra,
    carregar_regras,
)
from src.charts import (
    formatar_nome_mes,
    criar_grafico_mensal_empilhado,
    criar_grafico_evolucao_fatura_area,
)

# 1. Configuração Inicial da Página
st.set_page_config(page_title="Gerenciador Financeiro", layout="wide")
init_db()

if "mes_selecionado" not in st.session_state:
    st.session_state.mes_selecionado = None

st.title("💰 Gerenciador de Gastos")

# Sidebar para configuração dinâmica (1 a 27 conforme regra de fechamento)
st.sidebar.subheader("⚙️ Configurações da Fatura")
dia_vencimento = st.sidebar.number_input(
    "Dia de Vencimento da Fatura",
    min_value=1,
    max_value=27,
    value=7,
    step=1,
    help="Deve estar entre 1 e 27. O fechamento ocorre 8 dias corridos antes do vencimento.",
)

df_raw = get_transactions()

if df_raw.empty:
    formato_arquivo = st.radio(
        "Selecione o formato do arquivo:",
        ["CSV (Nubank)", "OFX (Padrão Bancário)"],
        horizontal=True,
    )
    uploaded_files = st.file_uploader(
        f"Escolha os arquivos {formato_arquivo}",
        type=["csv", "ofx"],
        accept_multiple_files=True,
    )
    if uploaded_files:
        for uploaded_file in uploaded_files:
            try:
                count = (
                    importar_csv_nubank(uploaded_file, uploaded_file.name)
                    if "CSV" in formato_arquivo
                    else importar_ofx(uploaded_file)
                )
                if count is not None and count > 0:
                    st.success(f"{uploaded_file.name}: {count} novas transações adicionadas.")
                else:
                    st.info(
                        f"{uploaded_file.name}: Nenhuma transação nova encontrada ou arquivo já importado."
                    )
            except Exception as e:
                st.error(f"Erro ao processar {uploaded_file.name}: {str(e)}")
        st.rerun()

    st.info("Nenhuma transação encontrada. Faça o upload de um extrato acima.")
    st.stop()

df_transacoes = calcular_fatura_competencia(df_raw, dia_vencimento)
competencias = sorted(df_transacoes["fatura_ref"].dropna().unique().tolist())

# Garante que o mês selecionado ainda exista nos dados atuais
if st.session_state.mes_selecionado not in competencias:
    st.session_state.mes_selecionado = None

# ==============================================================================
# TELA DEDICADA DO MÊS SELECIONADO
# ==============================================================================
if st.session_state.mes_selecionado is not None:
    mes_atual = st.session_state.mes_selecionado
    nome_mes_atual = formatar_nome_mes(mes_atual)

    col_voltar, col_titulo = st.columns([1, 5])
    with col_voltar:
        if st.button("← Voltar para Visão Geral"):
            st.session_state.mes_selecionado = None
            st.rerun()
    with col_titulo:
        st.subheader(f"🗓️ Fatura Completa — {nome_mes_atual}")

    df_mes_completo = df_transacoes[
        df_transacoes["fatura_ref"] == mes_atual
    ].copy()
    df_mes_gastos = df_mes_completo[
        ~df_mes_completo["title"].str.contains(
            "Pagamento recebido", case=False, na=False
        )
    ]

    total_mes_gastos = df_mes_gastos["amount"].sum()

    mes_seguinte = (
        pd.to_datetime(mes_atual + "-01") + pd.DateOffset(months=1)
    ).strftime("%Y-%m")
    df_pgto_ref = df_transacoes[
        (df_transacoes["fatura_ref"] == mes_seguinte)
        & (
            df_transacoes["title"].str.contains(
                "Pagamento recebido", case=False, na=False
            )
        )
    ]
    valor_pago_mes = df_pgto_ref["amount"].abs().sum()

    m1, m2, m3 = st.columns(3)
    m1.metric("Total da Fatura (Gastos - Estornos)", f"R$ {total_mes_gastos:.2f}")
    m2.metric("Valor Pago (Registrado no mês seguinte)", f"R$ {valor_pago_mes:.2f}")
    m3.metric("Diferença", f"R$ {(total_mes_gastos - valor_pago_mes):.2f}")

    # Gráfico de área empilhada: evolução da fatura por categoria ao longo dos dias
    st.markdown("### 📈 Evolução da Fatura por Categoria")
    cats_mes = sorted(df_mes_gastos["category"].dropna().unique().tolist())
    cats_area = st.multiselect(
        "Categorias no gráfico de evolução:",
        options=cats_mes,
        default=cats_mes,
        key=f"cats_area_{mes_atual}",
    )

    fig_area = criar_grafico_evolucao_fatura_area(
        df_transacoes,
        competencia_str=mes_atual,
        categorias_selecionadas=cats_area,
    )
    if fig_area is not None:
        st.plotly_chart(fig_area, use_container_width=True)
    else:
        st.info("Sem dados suficientes para gerar o gráfico de evolução deste mês.")

    # Resumo por categoria e lançamentos completos da fatura do mês
    if not df_mes_gastos.empty:
        st.markdown("### 📋 Gastos por Categoria no Mês")
        resumo_cat = (
            df_mes_gastos.groupby("category", as_index=False)["amount"]
            .sum()
            .sort_values(by="amount", ascending=False)
        )
        st.dataframe(
            resumo_cat.style.format({"amount": "{:.2f}"}),
            use_container_width=True,
        )

    st.markdown("### 🧾 Lançamentos da Fatura")
    df_exibir_mes = df_mes_completo.copy()
    df_exibir_mes["date"] = pd.to_datetime(df_exibir_mes["date"]).dt.strftime("%Y-%m-%d")
    st.dataframe(
        df_exibir_mes.sort_values(by="date", ascending=False),
        use_container_width=True,
    )

# ==============================================================================
# TELA PRINCIPAL (VISÃO GERAL)
# ==============================================================================
else:
    # 2. Resumo de Gastos por Fatura + Seleção de Mês no Início
    st.subheader("📊 Resumo de Gastos por Fatura")

    if competencias:
        st.caption("Clique em um mês para abrir a tela completa daquela fatura:")
        cols_botoes = st.columns(len(competencias))
        for idx, comp in enumerate(competencias):
            with cols_botoes[idx]:
                if st.button(formatar_nome_mes(comp), key=f"btn_mes_{comp}", use_container_width=True):
                    st.session_state.mes_selecionado = comp
                    st.rerun()

    pivot_resumo = gerar_resumo_categorias(df_transacoes)
    if not pivot_resumo.empty:
        pivot_exibicao = pivot_resumo.copy()
        pivot_exibicao.columns = [
            formatar_nome_mes(col) for col in pivot_exibicao.columns
        ]
        st.dataframe(pivot_exibicao.style.format("{:.2f}"), use_container_width=True)

    st.divider()

    # 3. Visão Geral Mensal por Categoria
    st.subheader("📈 Visão Geral Mensal por Categoria")
    df_gastos_base = df_transacoes[
        ~df_transacoes["title"].str.contains("Pagamento recebido", case=False, na=False)
    ]
    todas_categorias = sorted(df_gastos_base["category"].dropna().unique().tolist())

    categorias_mensal = st.multiselect(
        "Categorias incluídas no gráfico mensal (remova para ver o impacto no total):",
        options=todas_categorias,
        default=todas_categorias,
        key="cats_grafico_mensal",
    )

    fig_mensal = criar_grafico_mensal_empilhado(
        df_transacoes, categorias_selecionadas=categorias_mensal
    )
    if fig_mensal is not None:
        st.plotly_chart(fig_mensal, use_container_width=True)
    else:
        st.info("Selecione ao menos uma categoria para exibir o gráfico mensal.")

    st.divider()

    # 4. Upload de Novos Extratos e Painel Administrativo de Regras
    with st.expander("⚙️ Gerenciar Categorias"):
        st.markdown("**Adicionar ou atualizar regra**")
        col1, col2 = st.columns(2)
        with col1:
            nova_keyword = st.text_input("Palavra-chave (ex: Amazon)")
        with col2:
            nova_categoria = st.text_input("Categoria (ex: Lazer)")

        if st.button("Salvar Regra e Atualizar"):
            if nova_keyword and nova_categoria:
                adicionar_regra(nova_keyword, nova_categoria)
                reclassificar_todas_transacoes()
                st.rerun()
            else:
                st.warning("Preencha todos os campos.")

        st.divider()
        st.markdown("**Regras cadastradas (`rules.json`)**")
        regras_atuais = carregar_regras()

        if regras_atuais:
            df_regras = pd.DataFrame(
                regras_atuais, columns=["Palavra-chave", "Categoria"]
            )
            st.dataframe(df_regras, use_container_width=True, hide_index=True)

            keywords_disponiveis = [k for k, _ in regras_atuais]
            regra_para_remover = st.selectbox(
                "Selecione uma palavra-chave para remover:",
                options=keywords_disponiveis,
                key="select_remover_regra",
            )
            if st.button("Remover Regra e Atualizar"):
                remover_regra(regra_para_remover)
                reclassificar_todas_transacoes()
                st.rerun()
        else:
            st.info("Nenhuma regra cadastrada no momento.")