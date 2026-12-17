from datetime import datetime, timedelta
import io
import pandas as pd
import plotly.express as px
import streamlit as st
from database import site_caiuas

EMAILS_CAMPANHAS_FORMULARIOS = [
    "pablo.ti@caiuas.com.br",
    "kathie.sampaio@caiuas.com.br",
    "cristiane.aguilar@caiuas.com.br",
]

DDD_REGIOES = {
    "11": "São Paulo / RMSP (SP)",
    "12": "Vale do Paraíba / Litoral Norte (SP)",
    "13": "Baixada Santista (SP)",
    "14": "Bauru / Marília (SP)",
    "15": "Sorocaba / Itapetininga (SP)",
    "16": "Ribeirão Preto / Araraquara (SP)",
    "17": "São José do Rio Preto (SP)",
    "18": "Presidente Prudente / Araçatuba (SP)",
    "19": "Campinas / Piracicaba (SP)",
    "21": "Rio de Janeiro (RJ)",
    "22": "Campos / Região dos Lagos (RJ)",
    "24": "Volta Redonda / Petrópolis (RJ)",
    "27": "Vitória (ES)",
    "28": "Cachoeiro de Itapemirim (ES)",
    "31": "Belo Horizonte (MG)",
    "32": "Juiz de Fora (MG)",
    "33": "Governador Valadares (MG)",
    "34": "Uberlândia / Uberaba (MG)",
    "35": "Poços de Caldas / Pouso Alegre (MG)",
    "37": "Divinópolis (MG)",
    "38": "Montes Claros (MG)",
    "41": "Curitiba (PR)",
    "42": "Ponta Grossa (PR)",
    "43": "Londrina (PR)",
    "44": "Maringá (PR)",
    "45": "Foz do Iguaçu / Cascavel (PR)",
    "46": "Francisco Beltrão / Pato Branco (PR)",
    "47": "Joinville / Blumenau (SC)",
    "48": "Florianópolis (SC)",
    "49": "Chapecó / Lages (SC)",
    "51": "Porto Alegre (RS)",
    "53": "Pelotas / Rio Grande (RS)",
    "54": "Caxias do Sul (RS)",
    "55": "Santa Maria (RS)",
    "61": "Brasília (DF)",
    "62": "Goiânia (GO)",
    "63": "Palmas (TO)",
    "64": "Rio Verde (GO)",
    "65": "Cuiabá (MT)",
    "66": "Rondonópolis / Sinop (MT)",
    "67": "Campo Grande (MS)",
    "68": "Rio Branco (AC)",
    "69": "Porto Velho (RO)",
    "71": "Salvador (BA)",
    "73": "Ilhéus / Itabuna (BA)",
    "74": "Juazeiro (BA)",
    "75": "Feira de Santana (BA)",
    "77": "Vitória da Conquista (BA)",
    "79": "Aracaju (SE)",
    "81": "Recife (PE)",
    "82": "Maceió (AL)",
    "83": "João Pessoa (PB)",
    "84": "Natal (RN)",
    "85": "Fortaleza (CE)",
    "86": "Teresina (PI)",
    "87": "Petrolina (PE)",
    "88": "Juazeiro do Norte (CE)",
    "89": "Picos (PI)",
    "91": "Belém (PA)",
    "92": "Manaus (AM)",
    "93": "Santarém (PA)",
    "94": "Marabá (PA)",
    "95": "Boa Vista (RR)",
    "96": "Macapá (AP)",
    "97": "Interior (AM)",
    "98": "São Luís (MA)",
    "99": "Imperatriz (MA)",
}


def extrair_ddd(telefone):
    digits = "".join(ch for ch in str(telefone or "") if ch.isdigit())
    if not digits:
        return "Sem DDD"
    if digits.startswith("55") and len(digits) >= 12:
        digits = digits[2:]
    return digits[:2] if len(digits) >= 10 else "Inválido"


def extrair_dominio_email(email):
    email_str = str(email or "").strip().lower()
    if "@" in email_str:
        return email_str.split("@", 1)[1]
    return "Sem e-mail"


def render():
    st.title("Acompanhamento - Campanhas com formulários")

    hoje = datetime.now().date()
    data_inicial_padrao = hoje - timedelta(days=7)

    data_inicial = st.sidebar.date_input(
        "Data Inicial",
        data_inicial_padrao,
        key="camp_form_data_inicial",
    )
    data_final = st.sidebar.date_input(
        "Data Final",
        hoje,
        key="camp_form_data_final",
    )

    if data_inicial > data_final:
        st.warning("A Data Inicial não pode ser maior que a Data Final.")
        return

    query = """
        SELECT id_campanha, nome_campanha, nome_cliente, email_cliente, telefone, created_at
        FROM campanhas
        WHERE DATE(created_at) BETWEEN %s AND %s
        ORDER BY created_at DESC
    """

    try:
        conn, cur = site_caiuas()
        cur.execute(query, (data_inicial.strftime("%Y-%m-%d"), data_final.strftime("%Y-%m-%d")))
        rows = cur.fetchall()
        columns = [desc[0] for desc in cur.description]
        df = pd.DataFrame(rows, columns=columns)
        cur.close()
        conn.close()
    except Exception as e:
        st.error(f"Erro ao consultar banco de dados: {e}")
        return

    if df.empty:
        st.info("Nenhum evento encontrado para o período selecionado.")
        return

    df["nome_campanha"] = df["nome_campanha"].fillna("").astype(str).str.strip()
    df["nome_cliente"] = df["nome_cliente"].fillna("").astype(str).str.strip()
    df["email_cliente"] = df["email_cliente"].fillna("").astype(str).str.strip()
    df["telefone"] = df["telefone"].fillna("").astype(str).str.strip()
    df["created_at_dt"] = pd.to_datetime(df["created_at"], errors="coerce")
    df["data"] = df["created_at_dt"].dt.date
    df["hora"] = df["created_at_dt"].dt.hour
    df["ddd"] = df["telefone"].apply(extrair_ddd)
    df["regiao_ddd"] = df["ddd"].apply(lambda d: DDD_REGIOES.get(d, "Outro / Não identificado"))
    df["dominio_email"] = df["email_cliente"].apply(extrair_dominio_email)

    campanhas_disponiveis = sorted([c for c in df["nome_campanha"].unique() if c])
    campanhas_selecionadas = st.sidebar.multiselect(
        "Campanhas",
        options=campanhas_disponiveis,
        default=campanhas_disponiveis,
        key="camp_form_campanhas",
    )

    ddds_disponiveis = sorted(df["ddd"].unique().tolist())
    ddds_selecionados = st.sidebar.multiselect(
        "DDDs",
        options=ddds_disponiveis,
        default=ddds_disponiveis,
        key="camp_form_ddds",
    )

    if campanhas_selecionadas:
        df = df[df["nome_campanha"].isin(campanhas_selecionadas)]
    if ddds_selecionados:
        df = df[df["ddd"].isin(ddds_selecionados)]

    if df.empty:
        st.info("Nenhum evento encontrado com os filtros aplicados.")
        return

    # --- KPIs principais ---
    total_eventos = len(df)
    total_campanhas = df["nome_campanha"].nunique()
    total_ddds = df.loc[~df["ddd"].isin(["Sem DDD", "Inválido"]), "ddd"].nunique()
    dias_com_eventos = df["data"].nunique()
    media_dia = total_eventos / dias_com_eventos if dias_com_eventos > 0 else 0
    emails_unicos = df.loc[df["email_cliente"] != "", "email_cliente"].str.lower().nunique()

    top_ddd_series = df["ddd"].value_counts()
    top_ddd = top_ddd_series.index[0] if not top_ddd_series.empty else "-"
    top_ddd_qtd = int(top_ddd_series.iloc[0]) if not top_ddd_series.empty else 0
    top_ddd_pct = (top_ddd_qtd / total_eventos * 100) if total_eventos > 0 else 0

    c1, c2, c3, c4, c5 = st.columns(5)
    c1.metric("Total de Eventos", f"{total_eventos}")
    c2.metric("Média / Dia", f"{media_dia:.1f}")
    c3.metric("DDDs Distintos", f"{total_ddds}")
    c4.metric("DDD Líder", f"{top_ddd}", f"{top_ddd_qtd} ({top_ddd_pct:.1f}%)")
    c5.metric("E-mails Únicos", f"{emails_unicos}", f"{total_campanhas} campanha(s)")

    st.divider()

    # --- Quantidade por Data & Quantidade por DDD ---
    col_data, col_ddd = st.columns(2)

    with col_data:
        st.subheader("Quantidade por Data")
        df_por_data = (
            df.groupby("data", as_index=False)
            .agg(quantidade=("id_campanha", "count"))
            .sort_values("data")
        )
        df_por_data["data_str"] = pd.to_datetime(df_por_data["data"]).dt.strftime("%d/%m/%Y")
        df_por_data["percentual"] = (df_por_data["quantidade"] / total_eventos * 100).round(1)

        fig_data = px.bar(
            df_por_data,
            x="data_str",
            y="quantidade",
            text="quantidade",
            labels={"data_str": "Data", "quantidade": "Quantidade"},
        )
        fig_data.update_traces(textposition="outside")
        fig_data.update_layout(xaxis_type="category", margin=dict(t=20, b=20))
        st.plotly_chart(fig_data, use_container_width=True)

        df_data_tbl = df_por_data[["data_str", "quantidade", "percentual"]].rename(
            columns={"data_str": "Data", "quantidade": "Quantidade", "percentual": "% do Total"}
        )
        total_row_data = pd.DataFrame(
            {"Data": ["Total"], "Quantidade": [df_data_tbl["Quantidade"].sum()], "% do Total": [100.0]}
        )
        df_data_tbl = pd.concat([df_data_tbl, total_row_data], ignore_index=True)
        st.dataframe(
            df_data_tbl.style.format({"% do Total": "{:.1f}%"}).apply(
                lambda x: ["font-weight: bold" if x.name == len(df_data_tbl) - 1 else "" for _ in x],
                axis=1,
            ),
            hide_index=True,
            use_container_width=True,
        )

    with col_ddd:
        st.subheader("Quantidade por DDD")
        df_por_ddd = (
            df.groupby(["ddd", "regiao_ddd"], as_index=False)
            .agg(quantidade=("id_campanha", "count"))
            .sort_values("quantidade", ascending=False)
        )
        df_por_ddd["percentual"] = (df_por_ddd["quantidade"] / total_eventos * 100).round(1)

        fig_ddd = px.bar(
            df_por_ddd.head(15),
            x="ddd",
            y="quantidade",
            text="quantidade",
            hover_data=["regiao_ddd", "percentual"],
            labels={"ddd": "DDD", "quantidade": "Quantidade", "regiao_ddd": "Região"},
        )
        fig_ddd.update_traces(textposition="outside")
        fig_ddd.update_layout(xaxis_type="category", margin=dict(t=20, b=20))
        st.plotly_chart(fig_ddd, use_container_width=True)

        df_ddd_tbl = df_por_ddd[["ddd", "regiao_ddd", "quantidade", "percentual"]].rename(
            columns={
                "ddd": "DDD",
                "regiao_ddd": "Região / UF",
                "quantidade": "Quantidade",
                "percentual": "% do Total",
            }
        )
        total_row_ddd = pd.DataFrame(
            {
                "DDD": ["Total"],
                "Região / UF": ["-"],
                "Quantidade": [df_ddd_tbl["Quantidade"].sum()],
                "% do Total": [100.0],
            }
        )
        df_ddd_tbl = pd.concat([df_ddd_tbl, total_row_ddd], ignore_index=True)
        st.dataframe(
            df_ddd_tbl.style.format({"% do Total": "{:.1f}%"}).apply(
                lambda x: ["font-weight: bold" if x.name == len(df_ddd_tbl) - 1 else "" for _ in x],
                axis=1,
            ),
            hide_index=True,
            use_container_width=True,
        )

    st.divider()

    # --- Outros indicadores ---
    col_hora, col_camp, col_dom = st.columns(3)

    with col_hora:
        st.subheader("Eventos por Hora do Dia")
        df_por_hora = (
            df.dropna(subset=["hora"])
            .groupby("hora", as_index=False)
            .agg(quantidade=("id_campanha", "count"))
            .sort_values("hora")
        )
        df_por_hora["hora_str"] = df_por_hora["hora"].astype(int).apply(lambda h: f"{h:02d}h")
        fig_hora = px.bar(
            df_por_hora,
            x="hora_str",
            y="quantidade",
            text="quantidade",
            labels={"hora_str": "Hora", "quantidade": "Quantidade"},
        )
        fig_hora.update_traces(textposition="outside")
        fig_hora.update_layout(xaxis_type="category", margin=dict(t=20, b=20))
        st.plotly_chart(fig_hora, use_container_width=True)

    with col_camp:
        st.subheader("Eventos por Campanha")
        df_por_camp = (
            df.groupby("nome_campanha", as_index=False)
            .agg(quantidade=("id_campanha", "count"))
            .sort_values("quantidade", ascending=False)
        )
        df_por_camp["percentual"] = (df_por_camp["quantidade"] / total_eventos * 100).round(1)
        fig_camp = px.pie(
            df_por_camp,
            names="nome_campanha",
            values="quantidade",
            hole=0.45,
        )
        fig_camp.update_traces(textposition="inside", textinfo="percent+value")
        fig_camp.update_layout(margin=dict(t=20, b=20))
        st.plotly_chart(fig_camp, use_container_width=True)

    with col_dom:
        st.subheader("Top Domínios de E-mail")
        df_dom = (
            df.groupby("dominio_email", as_index=False)
            .agg(quantidade=("id_campanha", "count"))
            .sort_values("quantidade", ascending=False)
            .head(10)
        )
        fig_dom = px.bar(
            df_dom,
            x="quantidade",
            y="dominio_email",
            orientation="h",
            text="quantidade",
            labels={"dominio_email": "Domínio", "quantidade": "Quantidade"},
        )
        fig_dom.update_traces(textposition="outside")
        fig_dom.update_layout(yaxis={"categoryorder": "total ascending"}, margin=dict(t=20, b=20))
        st.plotly_chart(fig_dom, use_container_width=True)

    st.divider()

    # --- Detalhamento e Exportação ---
    st.subheader("Detalhamento de Eventos")
    df_exibicao = df[
        ["id_campanha", "nome_campanha", "nome_cliente", "email_cliente", "telefone", "ddd", "regiao_ddd", "created_at"]
    ].rename(
        columns={
            "id_campanha": "ID Campanha",
            "nome_campanha": "Campanha",
            "nome_cliente": "Cliente",
            "email_cliente": "E-mail",
            "telefone": "Telefone",
            "ddd": "DDD",
            "regiao_ddd": "Região / UF",
            "created_at": "Data/Hora",
        }
    )

    output = io.BytesIO()
    with pd.ExcelWriter(output, engine="xlsxwriter") as writer:
        df_exibicao.to_excel(writer, index=False, sheet_name="Campanhas")
    excel_data = output.getvalue()

    st.download_button(
        label="Baixar Excel (.xlsx)",
        data=excel_data,
        file_name=f"campanhas_formularios_{data_inicial}_{data_final}.xlsx",
        mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )

    st.dataframe(df_exibicao, hide_index=True, use_container_width=True)
