from flask import Blueprint, jsonify, request
from datetime import datetime
from database import oracle
from auth import token_required

clientes_bp = Blueprint('clientes', __name__)


def format_oracle_date(date_value):
    if date_value is None:
        return None
    if isinstance(date_value, str):
        return date_value
    if hasattr(date_value, 'year'):
        try:
            date_obj = datetime(
                date_value.year,
                date_value.month,
                date_value.day,
                getattr(date_value, 'hour', 0),
                getattr(date_value, 'minute', 0),
                getattr(date_value, 'second', 0),
                getattr(date_value, 'microsecond', 0)
            )
            return date_obj.isoformat()
        except Exception:
            return str(date_value)
    if hasattr(date_value, 'isoformat'):
        return date_value.isoformat()
    return str(date_value)


@clientes_bp.route('/api/clientes', methods=['GET'])
@token_required
def get_clientes():
    conn_oracle = None
    cur_oracle = None
    try:
        search = request.args.get('search', None)
        current_page = int(request.args.get('current_page', 1))
        limit = int(request.args.get('limit', 10))

        if current_page < 1 or limit < 1:
            return jsonify({'status': 'error', 'message': 'Parâmetros de paginação inválidos'}), 400

        filter_search = ''
        if search:
            search_clean = search.strip().replace("'", "''").lower()
            if search_clean:
                filter_search = f"""
                    AND (
                        LOWER(c.COD_CLIENTE) LIKE '%{search_clean}%'
                        OR LOWER(c.NOME) LIKE '%{search_clean}%'
                        OR LOWER(concat(c.PREFIXO_RES, c.TELEFONE_RES)) LIKE '%{search_clean}%'
                        OR LOWER(concat(c.PREFIXO_COM, c.TELEFONE_COM)) LIKE '%{search_clean}%'
                        OR LOWER(concat(c.PREFIXO_FAX, c.TELEFONE_FAX)) LIKE '%{search_clean}%'
                        OR LOWER(concat(c.PREFIXO_MSG_TXT_INST, c.NUMERO_MSG_TXT_INST)) LIKE '%{search_clean}%'
                    )
                """

        conn_oracle, cur_oracle = oracle()

        count_query = f"""
            SELECT COUNT(*)
            FROM clientes c
            WHERE 1=1
            {filter_search}
        """
        cur_oracle.execute(count_query)
        total = cur_oracle.fetchone()[0]

        if total == 0:
            return jsonify({
                'total_clientes': 0,
                'total_pages': 0,
                'current_page': current_page,
                'clientes': []
            }), 200

        total_pages = (total + limit - 1) // limit
        start_row = (current_page - 1) * limit + 1
        end_row = current_page * limit

        if current_page > total_pages:
            return jsonify({'status': 'error', 'message': 'Página inválida'}), 400

        query = f"""
            SELECT *
            FROM (
                SELECT t.*, ROWNUM AS rn
                FROM (
                    SELECT
                        c.COD_CLIENTE cpf_cnpj,
                        c.NOME,
                        concat(c.PREFIXO_RES, c.TELEFONE_RES) tel_residencial,
                        concat(c.PREFIXO_COM, c.TELEFONE_COM) tel_comercial,
                        concat(c.PREFIXO_FAX, c.TELEFONE_FAX) tel_fax,
                        concat(c.PREFIXO_MSG_TXT_INST, c.NUMERO_MSG_TXT_INST) tel_whatsapp,
                        c.EMAIL_NFE
                    FROM clientes c
                    WHERE 1=1
                    {filter_search}
                    ORDER BY c.NOME
                ) t
            )
            WHERE rn BETWEEN {start_row} AND {end_row}
        """

        cur_oracle.execute(query)
        rows = cur_oracle.fetchall()

        clientes = []
        for row in rows:
            clientes.append({
                'cpf_cnpj': row[0],
                'nome': row[1],
                'tel_residencial': row[2],
                'tel_comercial': row[3],
                'tel_fax': row[4],
                'tel_whatsapp': row[5],
                'email_nfe': row[6]
            })

        return jsonify({
            'total_clientes': total,
            'total_pages': total_pages,
            'current_page': current_page,
            'clientes': clientes
        }), 200

    except Exception as e:
        return jsonify({'status': 'error', 'message': str(e)}), 500
    finally:
        if cur_oracle:
            try:
                cur_oracle.close()
            except Exception:
                pass
        if conn_oracle:
            try:
                conn_oracle.close()
            except Exception:
                pass


@clientes_bp.route('/api/clientes/<cod_cliente>', methods=['GET'])
@token_required
def get_cliente_detalhes(cod_cliente):
    conn_oracle = None
    cur_oracle = None
    try:
        cod_cliente_clean = cod_cliente.strip().replace("'", "''")
        conn_oracle, cur_oracle = oracle()

        cliente_query = f"""
            SELECT
                c.COD_CLIENTE cpf_cnpj,
                c.NOME,
                concat(c.PREFIXO_RES, c.TELEFONE_RES) tel_residencial,
                concat(c.PREFIXO_COM, c.TELEFONE_COM) tel_comercial,
                concat(c.PREFIXO_FAX, c.TELEFONE_FAX) tel_fax,
                concat(c.PREFIXO_MSG_TXT_INST, c.NUMERO_MSG_TXT_INST) tel_whatsapp,
                c.EMAIL_NFE
            FROM clientes c
            WHERE 1=1
                AND c.COD_CLIENTE = '{cod_cliente_clean}'
        """
        cur_oracle.execute(cliente_query)
        cliente_row = cur_oracle.fetchone()

        if not cliente_row:
            return jsonify({'status': 'error', 'message': 'Cliente não encontrado'}), 404

        os_query = f"""
            SELECT
                o.NUMERO_OS,
                o.DATA_EMISSAO,
                ot.tipo cod_tipo_os,
                ot.DESCRICAO tipo_os,
                pm.DESCRICAO_MODELO modelo_veiculo,
                odv.PLACA,
                CASE
                    WHEN o.STATUS_OS = 0 THEN 'Aberta'
                    WHEN o.STATUS_OS = 1 THEN 'Fechada'
                    WHEN o.STATUS_OS = 2 THEN 'Cancelada'
                    WHEN o.STATUS_OS = 3 THEN 'Orçamento'
                    WHEN o.STATUS_OS = 4 THEN 'Orçamento'
                    ELSE 'Status não reconhecido'
                END Status_OS,
                eu.NOME_COMPLETO vendedor
            FROM OS o
            LEFT JOIN OS_TIPOS ot ON 1=1
                AND ot.TIPO = o.TIPO
            LEFT JOIN OS_DADOS_VEICULOS odv ON 1=1
                AND odv.NUMERO_OS = o.NUMERO_OS
                AND odv.COD_EMPRESA = o.COD_EMPRESA
            LEFT JOIN PRODUTOS_MODELOS pm ON 1=1
                AND pm.COD_PRODUTO = o.COD_PRODUTO
                AND pm.COD_MODELO = o.COD_MODELO
            LEFT JOIN EMPRESAS_USUARIOS eu ON 1=1
                AND eu.nome = o.NOME
            WHERE 1=1
                AND o.COD_CLIENTE = '{cod_cliente_clean}'
            ORDER BY o.DATA_EMISSAO DESC
        """
        cur_oracle.execute(os_query)
        os_rows = cur_oracle.fetchall()

        os_list = []
        for row in os_rows:
            os_list.append({
                'numero_os': row[0],
                'data_emissao': format_oracle_date(row[1]),
                'cod_tipo_os': row[2],
                'tipo_os': row[3],
                'modelo_veiculo': row[4],
                'placa': row[5],
                'status_os': row[6],
                'vendedor': row[7]
            })

        propostas_query = f"""
            SELECT
                vp.cod_proposta,
                pm.descricao_modelo,
                vp.emissao data_emissao,
                CASE
                    WHEN vp.STATUS_PROPOSTA = 'V' THEN 'Vendido'
                    WHEN vp.STATUS_PROPOSTA = 'C' THEN 'Cancelada'
                    WHEN vp.STATUS_PROPOSTA = 'A' THEN 'Aberta'
                    ELSE 'Status não reconhecido'
                END status_proposta,
                eu.NOME_COMPLETO vendedor
            FROM VEICULOS_PROPOSTAS vp
            LEFT JOIN PRODUTOS_MODELOS pm ON 1=1
                AND pm.COD_PRODUTO = vp.COD_PRODUTO
                AND pm.COD_MODELO = vp.COD_MODELO
            LEFT JOIN EMPRESAS_USUARIOS eu ON 1=1
                AND eu.NOME = vp.VENDEDOR
            WHERE 1=1
                AND vp.COD_CLIENTE = '{cod_cliente_clean}'
            ORDER BY vp.emissao DESC
        """
        cur_oracle.execute(propostas_query)
        propostas_rows = cur_oracle.fetchall()

        propostas_list = []
        for row in propostas_rows:
            propostas_list.append({
                'cod_proposta': row[0],
                'descricao_modelo': row[1],
                'data_emissao': format_oracle_date(row[2]),
                'status_proposta': row[3],
                'vendedor': row[4]
            })

        return jsonify({
            'cpf_cnpj': cliente_row[0],
            'nome': cliente_row[1],
            'tel_residencial': cliente_row[2],
            'tel_comercial': cliente_row[3],
            'tel_fax': cliente_row[4],
            'tel_whatsapp': cliente_row[5],
            'email_nfe': cliente_row[6],
            'propostas': propostas_list,
            'os': os_list
        }), 200

    except Exception as e:
        return jsonify({'status': 'error', 'message': str(e)}), 500
    finally:
        if cur_oracle:
            try:
                cur_oracle.close()
            except Exception:
                pass
        if conn_oracle:
            try:
                conn_oracle.close()
            except Exception:
                pass
