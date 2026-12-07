import argparse
import base64
import datetime
import html
import os
import re
import sys
from email.mime.application import MIMEApplication
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from io import BytesIO
from pathlib import Path

import pandas as pd
import requests
from requests_aws4auth import AWS4Auth

try:
    from database import oracle
except ModuleNotFoundError:
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    from database import oracle

SES_REGION = "sa-east-1"
SES_SENDER = "pablo@caiuas.com.br"
SES_RECIPIENTS = [
    "opabloedu@gmail.com",
    "rafael@escaleraconsultoria.com.br",
]
RELATORIO_NOME = "Fechamento MyHonda"

COLUNAS_PLANILHA = [
    "EVENTO",
    "DATA_CRIACAO",
    "DESC_MOTIVO",
    "COD_PROPOSTA",
    "STATUS",
    "TIPO",
    "ORIGEM",
    "OBS_MEMO",
]

QUERY = """
WITH base_eventos AS (
    SELECT
        concat(ce.COD_EMPRESA, ce.COD_EVENTO) AS EVENTO,
        TRUNC(ce.DATA_CRIACAO) AS DATA_CRIACAO,
        cmp.DESC_MOTIVO AS DESC_MOTIVO,
        TO_CHAR(p.COD_PROPOSTA) AS COD_PROPOSTA,
        ce.STATUS,
        ce.OBS_MEMO
    FROM CRM_EVENTOS ce
    LEFT JOIN EMPRESAS_USUARIOS eu
        ON eu.NOME = ce.RESPONSAVEL_PELO_EVENTO
    LEFT JOIN EMPRESAS_USUARIOS eu2
        ON eu2.NOME = ce.CRIOU_O_EVENTO
    LEFT JOIN CRM_ANDAMENTO ca
        ON ca.COD_ANDAMENTO = ce.COD_ANDAMENTO
    LEFT JOIN MIDIA m
        ON m.COD_MIDIA = ce.COD_MIDIA
    LEFT JOIN CLIENTES c
        ON c.COD_CLIENTE = ce.COD_CLIENTE
    LEFT JOIN CRM_EVENTOS_TIPO cet
        ON cet.COD_TIPO_EVENTO = ce.COD_TIPO_EVENTO
    LEFT JOIN CRM_DESCARTES cd
        ON cd.COD_DESCARTE = ce.COD_DESCARTE
    LEFT JOIN CRM_MOTIVO_PERDAS cmp
        ON cmp.COD_MOTIVO_PERDA = ce.COD_MOTIVO_PERDA
    LEFT JOIN CAIUAS_CRM_TAGS cct
        ON cct.COD_EMPRESA = ce.COD_EMPRESA
       AND cct.COD_EVENTO = ce.COD_EVENTO
    LEFT JOIN VEICULOS_PROPOSTAS p
        ON p.COD_PROPOSTA = ce.COD_PROPOSTA
       AND p.STATUS_PROPOSTA NOT IN ('C','R')
    WHERE ce.COD_TIPO_EVENTO IN (
        795,
        793,
        797,
        843,
        799
    )
)
SELECT
    EVENTO,
    DATA_CRIACAO,
    DESC_MOTIVO,
    COD_PROPOSTA,
    STATUS,
    OBS_MEMO
FROM base_eventos
WHERE DATA_CRIACAO >= TO_DATE('{data_inicio}', 'YYYY-MM-DD')
  AND DATA_CRIACAO < TO_DATE('{data_fim}', 'YYYY-MM-DD')
ORDER BY DATA_CRIACAO, EVENTO
"""


def extrair_campo_obs(obs_memo, campo):
    if not obs_memo:
        return ""
    texto = str(obs_memo)
    match = re.search(rf"(?im)^\s*{re.escape(campo)}\s*:\s*(.*)$", texto)
    if not match:
        return ""
    valor = match.group(1).strip()
    if valor.lower() in ("none", "null"):
        return ""
    return valor


def send_email(subject, body, destinatarios, anexos=None):
    msg = MIMEMultipart()
    msg["Subject"] = subject
    msg["From"] = SES_SENDER
    msg["To"] = ", ".join(destinatarios)
    msg.attach(MIMEText(body, "html", "utf-8"))

    for nome_arquivo, dados in (anexos or []):
        parte = MIMEApplication(dados, _subtype="xlsx")
        parte.add_header("Content-Disposition", "attachment", filename=nome_arquivo)
        msg.attach(parte)

    raw = base64.b64encode(msg.as_bytes()).decode()

    auth = AWS4Auth(
        os.environ["AWS_ACCESS_KEY_ID"],
        os.environ["AWS_SECRET_ACCESS_KEY"],
        SES_REGION,
        "ses",
        session_token=os.environ.get("AWS_SESSION_TOKEN"),
    )
    payload = {
        "FromEmailAddress": SES_SENDER,
        "Destination": {"ToAddresses": destinatarios},
        "Content": {"Raw": {"Data": raw}},
    }
    return requests.post(
        f"https://email.{SES_REGION}.amazonaws.com/v2/email/outbound-emails",
        auth=auth,
        json=payload,
        timeout=30,
    )


def formatar_sheet_como_tabela(writer, dataframe, sheet_name):
    worksheet = writer.sheets[sheet_name]
    n_rows, n_cols = dataframe.shape

    if n_cols == 0:
        return

    header_format = writer.book.add_format({"bold": True})
    date_format = writer.book.add_format({"num_format": "dd/mm/yyyy"})
    worksheet.set_row(0, None, header_format)

    last_row = max(n_rows, 1)
    worksheet.add_table(
        0,
        0,
        last_row,
        n_cols - 1,
        {
            "name": f"tbl_{sheet_name.replace(' ', '_')[:20]}",
            "style": "Table Style Medium 9",
            "columns": [{"header": str(col)} for col in dataframe.columns],
        },
    )

    for col_idx, col_name in enumerate(dataframe.columns):
        serie = dataframe[col_name].fillna("").astype(str)
        max_data_len = serie.map(len).max() if not serie.empty else 0
        max_len = max(len(str(col_name)), max_data_len)
        if col_name == "DATA_CRIACAO":
            worksheet.set_column(col_idx, col_idx, max(max_len + 2, 14), date_format)
        else:
            worksheet.set_column(col_idx, col_idx, min(max_len + 2, 60))


def montar_planilha(dataframe):
    planilha = BytesIO()
    with pd.ExcelWriter(planilha, engine="xlsxwriter") as writer:
        dataframe.to_excel(writer, index=False, sheet_name="Fechamento MyHonda")
        formatar_sheet_como_tabela(writer, dataframe, "Fechamento MyHonda")
    planilha.seek(0)
    return planilha.getvalue()


def montar_resumo_html(dataframe, coluna):
    contagem = (
        dataframe[coluna]
        .replace("", "(Não informado)")
        .fillna("(Não informado)")
        .value_counts()
        .reset_index()
    )
    contagem.columns = [coluna, "Quantidade"]

    linhas = "".join(
        f"<tr>"
        f'<td style="border:1px solid #ddd;padding:6px 10px">{html.escape(str(row[0]))}</td>'
        f'<td style="border:1px solid #ddd;padding:6px 10px;text-align:right">{row[1]}</td>'
        f"</tr>"
        for row in contagem.itertuples(index=False)
    )
    return f"""
    <table style="border-collapse:collapse;font-family:Arial,Helvetica,sans-serif;font-size:13px;margin-bottom:16px">
      <thead>
        <tr>
          <th style="border:1px solid #ddd;padding:6px 10px;background:#cc0000;color:#fff;text-align:left">{html.escape(coluna)}</th>
          <th style="border:1px solid #ddd;padding:6px 10px;background:#cc0000;color:#fff;text-align:right">Quantidade</th>
        </tr>
      </thead>
      <tbody>{linhas}</tbody>
    </table>
    """


def resolver_periodo(mes_str=None):
    if mes_str:
        inicio = datetime.date.fromisoformat(f"{mes_str}-01")
    else:
        hoje = datetime.date.today()
        inicio = hoje.replace(day=1)

    if inicio.month == 12:
        fim = inicio.replace(year=inicio.year + 1, month=1, day=1)
    else:
        fim = inicio.replace(month=inicio.month + 1, day=1)
    return inicio, fim


def main(mes=None, destinatarios=None):
    inicio, fim = resolver_periodo(mes)
    destinatarios = destinatarios or SES_RECIPIENTS
    query = QUERY.format(
        data_inicio=inicio.strftime("%Y-%m-%d"),
        data_fim=fim.strftime("%Y-%m-%d"),
    )

    conn, cur = oracle()
    try:
        cur.execute(query)
        resultado = cur.fetchall()
        colunas = [desc[0].upper() for desc in cur.description]
    finally:
        cur.close()
        conn.close()

    agora = datetime.datetime.now()
    hoje = agora.strftime("%d/%m/%Y")
    mes_ref = inicio.strftime("%m/%Y")
    nome_arquivo = f"fechamento_myhonda_{inicio.strftime('%Y_%m')}.xlsx"

    total = len(resultado)
    if total == 0:
        corpo = f"""
        <div style="font-family:Arial,Helvetica,sans-serif;font-size:15px;color:#222">
          <h2 style="color:#cc0000;margin:0 0 12px">{html.escape(RELATORIO_NOME)}</h2>
          <p>Não há registros para a competência {mes_ref}.</p>
        </div>
        """
        resposta = send_email(
            f"{RELATORIO_NOME} - {mes_ref}",
            corpo,
            destinatarios,
        )
        print("Sem resultados.", resposta.status_code, resposta.text)
        return

    df = pd.DataFrame(resultado, columns=colunas)
    df["DATA_CRIACAO"] = pd.to_datetime(df["DATA_CRIACAO"], errors="coerce")
    df["OBS_MEMO"] = df["OBS_MEMO"].fillna("").astype(str)
    df["TIPO"] = df["OBS_MEMO"].apply(lambda v: extrair_campo_obs(v, "tipo"))
    df["ORIGEM"] = df["OBS_MEMO"].apply(lambda v: extrair_campo_obs(v, "origem"))

    for col in ("EVENTO", "DESC_MOTIVO", "COD_PROPOSTA", "STATUS"):
        df[col] = df[col].fillna("").astype(str).replace("None", "")

    df = df[COLUNAS_PLANILHA]

    planilha = montar_planilha(df)

    corpo = f"""
    <div style="font-family:Arial,Helvetica,sans-serif;font-size:15px;color:#222;max-width:900px">
      <h2 style="color:#cc0000;margin:0 0 4px">{html.escape(RELATORIO_NOME)}</h2>
      <p style="margin:0 0 16px">Competência: <b>{mes_ref}</b> | Total de eventos: <b>{total}</b> (gerado em {hoje})</p>
      {montar_resumo_html(df, "TIPO")}
      {montar_resumo_html(df, "ORIGEM")}
      {montar_resumo_html(df, "STATUS")}
      <p style="margin:16px 0 0;color:#666">Planilha completa em anexo.</p>
    </div>
    """

    resposta = send_email(
        f"{RELATORIO_NOME} - {mes_ref}",
        corpo,
        destinatarios,
        anexos=[(nome_arquivo, planilha)],
    )
    print(total, resposta.status_code, resposta.text)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Envia relatório Fechamento MyHonda.")
    parser.add_argument("--mes", help="Competência no formato YYYY-MM (padrão: mês atual)")
    parser.add_argument(
        "--destinatarios",
        nargs="+",
        help="Lista de e-mails destinatários (padrão: SES_RECIPIENTS)",
    )
    args = parser.parse_args()
    main(mes=args.mes, destinatarios=args.destinatarios)
