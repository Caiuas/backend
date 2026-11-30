import argparse
import json
import logging
import os
import re
import time
from datetime import datetime, timezone

import requests
from dotenv import load_dotenv

load_dotenv()

logger = logging.getLogger(__name__)

RDSTATION_AUTH_URL = "https://api.rd.services/auth/token"
RDSTATION_API_BASE = "https://api.rd.services/platform"
RDSTATION_CRM_API_URL = "https://crm.rdstation.com/api/v1/deals"
RDSTATION_CRM_TOKEN = os.getenv("RDSTATION_CRM_TOKEN")

SEGMENTATION_ID = "20395660"
TARGET_TAG = "integrado_rd_corretora"

DEAL_SOURCE_ID = "5d3c53d15ddba800013fcc26"
DEAL_STAGE_ID = "6aba44d4dcf23c00244617d4"
DEAL_USER_ID = "69455d27753e0c00152fe688"
FIELD_SEXO_ID = "69dfe4ad7257e8001efc7415"
FIELD_INTERESSE_ID = "69f21cd26e151f0013b03e36"

SEXO_DE_PARA = {
    "female": "Feminino",
    "feminino": "Feminino",
    "f": "Feminino",
    "mulher": "Feminino",
    "male": "Masculino",
    "masculino": "Masculino",
    "m": "Masculino",
    "homem": "Masculino",
    "prefiro não informar": "Prefiro não informar",
    "prefiro nao informar": "Prefiro não informar",
    "outro": "Prefiro não informar",
    "other": "Prefiro não informar",
    "não informado": "Prefiro não informar",
    "nao informado": "Prefiro não informar",
}

INTERESSE_DE_PARA = {
    "carro": "Consórcio Automóvel",
    "automovel": "Consórcio Automóvel",
    "automóvel": "Consórcio Automóvel",
    "auto": "Consórcio Automóvel",
    "veiculo": "Consórcio Automóvel",
    "veículo": "Consórcio Automóvel",
    "consórcio automóvel": "Consórcio Automóvel",
    "consorcio automovel": "Consórcio Automóvel",
    "moto": "Consórcio Moto",
    "motos": "Consórcio Moto",
    "motocicleta": "Consórcio Moto",
    "consórcio moto": "Consórcio Moto",
    "consorcio moto": "Consórcio Moto",
    "imovel": "Consórcio Imobiliário",
    "imóvel": "Consórcio Imobiliário",
    "imobiliario": "Consórcio Imobiliário",
    "imobiliário": "Consórcio Imobiliário",
    "casa": "Consórcio Imobiliário",
    "apartamento": "Consórcio Imobiliário",
    "consórcio imobiliário": "Consórcio Imobiliário",
    "consorcio imobiliario": "Consórcio Imobiliário",
}

BASE_DIR = os.path.dirname(os.path.abspath(__file__))

_SHARED_TOKENS_FILE = os.path.join(BASE_DIR, "celery_data", "rdstation_tokens_caiuas.json")
_FALLBACK_TOKENS_FILE = os.path.join(
    os.path.dirname(BASE_DIR), "celery", "data", "rdstation_tokens_caiuas.json"
)
TOKENS_FILE = (
    _SHARED_TOKENS_FILE
    if os.path.exists(os.path.dirname(_SHARED_TOKENS_FILE))
    else _FALLBACK_TOKENS_FILE
)

PAGE_SIZE = 100
MAX_PAGES = 1000
POLL_INTERVAL = int(os.getenv("SUPERVISORD_SYNC_INTERVAL", "30"))


def _carregar_tokens():
    try:
        with open(TOKENS_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


def _salvar_tokens(tokens):
    os.makedirs(os.path.dirname(TOKENS_FILE), exist_ok=True)
    tmp_path = f"{TOKENS_FILE}.tmp"
    with open(tmp_path, "w", encoding="utf-8") as f:
        json.dump(tokens, f)
    os.replace(tmp_path, TOKENS_FILE)


def _request_token(refresh_token):
    return requests.post(
        RDSTATION_AUTH_URL,
        json={
            "client_id": os.getenv("RDSTATION_CLIENT_ID_CAIUAS"),
            "client_secret": os.getenv("RDSTATION_CLIENT_SECRET_CAIUAS"),
            "refresh_token": refresh_token,
        },
        headers={"Content-Type": "application/json"},
        timeout=30,
    )


def get_access_token(force_refresh=False):
    tokens = _carregar_tokens()
    if not force_refresh and tokens.get("access_token"):
        return tokens["access_token"]

    refresh_candidates = []
    for refresh_token in (
        tokens.get("refresh_token"),
        os.getenv("RDSTATION_REFRESH_TOKEN_CAIUAS"),
    ):
        if refresh_token and refresh_token not in refresh_candidates:
            refresh_candidates.append(refresh_token)

    if not refresh_candidates:
        raise RuntimeError(
            "Refresh token do RD Station Caiuás não encontrado no arquivo de tokens nem no .env"
        )

    last_error = None
    for refresh_token in refresh_candidates:
        response = _request_token(refresh_token)
        if response.status_code == 200:
            data = response.json()
            tokens["access_token"] = data.get("access_token")
            tokens["refresh_token"] = data.get("refresh_token", refresh_token)
            _salvar_tokens(tokens)
            return tokens["access_token"]

        last_error = response.text
        logger.warning(
            "sync_form_nativ_consorcio: falha ao renovar token com refresh_token %s...: %s",
            refresh_token[:8],
            response.text,
        )

    raise RuntimeError(f"Não foi possível obter access_token do RD Station: {last_error}")


def _headers(access_token):
    return {
        "Authorization": f"Bearer {access_token}",
        "Content-Type": "application/json",
    }


def _api_request(method, url, token_holder, params=None, json_body=None):
    response = requests.request(
        method,
        url,
        headers=_headers(token_holder["access_token"]),
        params=params,
        json=json_body,
        timeout=60,
    )
    if response.status_code == 401:
        logger.info("sync_form_nativ_consorcio: token expirado (401), renovando...")
        token_holder["access_token"] = get_access_token(force_refresh=True)
        response = requests.request(
            method,
            url,
            headers=_headers(token_holder["access_token"]),
            params=params,
            json=json_body,
            timeout=60,
        )
    response.raise_for_status()
    return response


def fetch_contact(contact_uuid, token_holder):
    response = _api_request(
        "GET", f"{RDSTATION_API_BASE}/contacts/{contact_uuid}", token_holder
    )
    return response.json()


def iter_contacts(token_holder):
    page = 1
    while page <= MAX_PAGES:
        response = _api_request(
            "GET",
            f"{RDSTATION_API_BASE}/segmentations/{SEGMENTATION_ID}/contacts",
            token_holder,
            params={"page": page, "page_size": PAGE_SIZE},
        )
        data = response.json()
        contacts = data.get("contacts") or []
        if not contacts:
            break

        for contact in contacts:
            yield contact

        if len(contacts) < PAGE_SIZE:
            break

        page += 1


def fetch_conversion_events(contact_uuid, token_holder):
    response = _api_request(
        "GET",
        f"{RDSTATION_API_BASE}/contacts/{contact_uuid}/events",
        token_holder,
        params={"event_type": "CONVERSION"},
    )
    data = response.json()
    if isinstance(data, list):
        return data
    return data.get("events") or []


def apply_tag_to_contact(contact_uuid, existing_tags, tag, token_holder):
    tags = [str(t) for t in (existing_tags or []) if t]
    if any(t.casefold() == tag.casefold() for t in tags):
        return False

    updated_tags = tags + [tag]
    _api_request(
        "PATCH",
        f"{RDSTATION_API_BASE}/contacts/{contact_uuid}",
        token_holder,
        json_body={"tags": updated_tags},
    )
    return True


def _first_value(*values):
    for value in values:
        if value is not None and str(value).strip():
            return str(value).strip()
    return None


def _parse_event_timestamp(event):
    timestamp = event.get("event_timestamp")
    if not timestamp:
        return datetime.min.replace(tzinfo=timezone.utc)
    try:
        dt = datetime.fromisoformat(str(timestamp).replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt
    except ValueError:
        return datetime.min.replace(tzinfo=timezone.utc)


def _get_latest_conversion_event(events):
    if not events:
        return None
    return max(events, key=_parse_event_timestamp)


def _mapear_sexo(valor):
    if not valor:
        return None
    normalizado = str(valor).strip().casefold()
    if normalizado in SEXO_DE_PARA:
        return SEXO_DE_PARA[normalizado]
    logger.warning(
        "sync_form_nativ_consorcio: sexo '%s' não mapeado, campo não será enviado",
        valor,
    )
    return None


def _mapear_interesse(valor):
    if not valor:
        return None
    normalizado = str(valor).strip().casefold()
    if normalizado in INTERESSE_DE_PARA:
        return INTERESSE_DE_PARA[normalizado]
    logger.warning(
        "sync_form_nativ_consorcio: interesse '%s' não mapeado, campo não será enviado",
        valor,
    )
    return None


def _normalizar_telefone(telefone):
    if not telefone:
        return None
    digitos = re.sub(r"\D", "", str(telefone))
    if digitos.startswith("55") and len(digitos) in (12, 13):
        digitos = digitos[2:]
    return digitos or None


def _build_crm_deal_payload(contact, latest_event):
    payload = latest_event.get("payload") or {}
    nome = _first_value(
        payload.get("name"),
        contact.get("name"),
        f"Contato RD {contact.get('uuid')}",
    )
    email = _first_value(payload.get("email"), contact.get("email"))
    telefone = _normalizar_telefone(
        _first_value(
            payload.get("mobile_phone"),
            payload.get("phone"),
            contact.get("mobile_phone"),
            contact.get("phone"),
        )
    )
    sexo_raw = _first_value(payload.get("cf_genero"), contact.get("cf_genero"))
    interesse_raw = _first_value(
        payload.get("cf_consorcio_para_qual_tipo_de_veiculo"),
        contact.get("cf_consorcio_para_qual_tipo_de_veiculo"),
    )

    sexo = _mapear_sexo(sexo_raw)
    interesse = _mapear_interesse(interesse_raw)
    data_hoje = datetime.now().strftime("%d/%m/%Y")

    crm_contact = {"name": nome}
    if email:
        crm_contact["emails"] = [{"email": email}]
    if telefone:
        crm_contact["phones"] = [{"phone": telefone, "type": "cellphone"}]

    deal_custom_fields = []
    if sexo:
        deal_custom_fields.append({"custom_field_id": FIELD_SEXO_ID, "value": sexo})
    if interesse:
        deal_custom_fields.append(
            {"custom_field_id": FIELD_INTERESSE_ID, "value": interesse}
        )

    deal = {
        "name": f"Consórcio - {nome} - {data_hoje}",
        "deal_stage_id": DEAL_STAGE_ID,
        "user_id": DEAL_USER_ID,
    }
    if deal_custom_fields:
        deal["deal_custom_fields"] = deal_custom_fields

    return {
        "deal_source": {"_id": DEAL_SOURCE_ID},
        "deal": deal,
        "contacts": [crm_contact],
    }


def create_crm_deal(deal_payload):
    if not RDSTATION_CRM_TOKEN:
        raise RuntimeError("RDSTATION_CRM_TOKEN não configurado no .env")

    response = requests.post(
        RDSTATION_CRM_API_URL,
        params={"token": RDSTATION_CRM_TOKEN},
        json=deal_payload,
        headers={"Content-Type": "application/json"},
        timeout=30,
    )

    data = {}
    try:
        data = response.json()
    except ValueError:
        pass

    if response.status_code in (200, 201):
        return data.get("_id") or data.get("id")

    if response.status_code == 422:
        deal_id = data.get("_id") or data.get("id")
        if deal_id:
            logger.warning(
                "sync_form_nativ_consorcio: deal criado no CRM com aviso 422, id=%s",
                deal_id,
            )
            return deal_id

    raise RuntimeError(
        f"Erro ao criar deal no RD Station CRM (HTTP {response.status_code}): {response.text}"
    )


def run_sync(contact_uuid=None, dry_run=False):
    token_holder = {"access_token": get_access_token()}

    stats = {
        "contacts": 0,
        "already_tagged": 0,
        "conversions_found": 0,
        "deals_created": 0,
        "contacts_tagged": 0,
        "errors": 0,
        "dry_run": dry_run,
    }

    if contact_uuid:
        contacts_passes = [[fetch_contact(contact_uuid, token_holder)]]
    else:
        contacts_passes = None

    seen_uuids = set()

    while True:
        contacts = (
            contacts_passes.pop(0)
            if contacts_passes is not None
            else iter_contacts(token_holder)
        )
        tagged_in_pass = False

        for contact_item in contacts:
            contact_uuid_atual = contact_item.get("uuid")
            if not contact_uuid_atual or contact_uuid_atual in seen_uuids:
                continue

            seen_uuids.add(contact_uuid_atual)
            stats["contacts"] += 1

            try:
                contact = (
                    contact_item
                    if contact_uuid
                    else fetch_contact(contact_uuid_atual, token_holder)
                )
                existing_tags = contact.get("tags") or []
                if any(str(t).casefold() == TARGET_TAG.casefold() for t in existing_tags):
                    stats["already_tagged"] += 1
                    continue

                events = fetch_conversion_events(contact_uuid_atual, token_holder)
                stats["conversions_found"] += len(events)

                if not events:
                    logger.info(
                        "sync_form_nativ_consorcio: contato %s sem eventos de conversão",
                        contact_uuid_atual,
                    )
                    continue

                latest_event = _get_latest_conversion_event(events)
                deal_payload = _build_crm_deal_payload(contact, latest_event)

                if not dry_run:
                    deal_id = create_crm_deal(deal_payload)
                    stats["deals_created"] += 1

                    tagged = apply_tag_to_contact(
                        contact_uuid_atual, existing_tags, TARGET_TAG, token_holder
                    )
                    if tagged:
                        stats["contacts_tagged"] += 1
                        tagged_in_pass = True

                    logger.info(
                        "sync_form_nativ_consorcio: contato %s processado (deal_id=%s, tag=%s)",
                        contact_uuid_atual,
                        deal_id,
                        TARGET_TAG,
                    )
                    if tagged_in_pass and not contact_uuid:
                        break
                else:
                    logger.info(
                        "sync_form_nativ_consorcio [dry-run]: contato %s criaria deal no CRM: %s",
                        contact_uuid_atual,
                        json.dumps(deal_payload, ensure_ascii=False),
                    )
            except Exception as exc:
                stats["errors"] += 1
                logger.exception(
                    "sync_form_nativ_consorcio: erro ao processar contato %s: %s",
                    contact_uuid_atual,
                    exc,
                )

        if contact_uuid or not tagged_in_pass:
            break

    return stats


def main():
    parser = argparse.ArgumentParser(
        description="Consulta segmentação 20395660 do RD Station, cria deal no RD Station CRM e aplica tag integrado_rd_corretora"
    )
    parser.add_argument(
        "--contact",
        dest="contact",
        help="UUID de um contato específico para testar",
    )
    parser.add_argument(
        "--dry-run",
        dest="dry_run",
        action="store_true",
        help="Executa sem criar deal no CRM nem aplicar tag no RD Station",
    )
    parser.add_argument(
        "--once",
        dest="once",
        action="store_true",
        help="Executa apenas uma iteração e encerra",
    )
    args = parser.parse_args()

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )

    if args.once or args.contact:
        resultado = run_sync(contact_uuid=args.contact, dry_run=args.dry_run)
        print(json.dumps(resultado, ensure_ascii=False, indent=2))
        return

    logger.info(
        "sync_form_nativ_consorcio iniciado em loop infinito (espera se vazio=%ss, segmentação=%s)",
        POLL_INTERVAL,
        SEGMENTATION_ID,
    )
    while True:
        try:
            resultado = run_sync(dry_run=args.dry_run)
            logger.info("Ciclo concluído: %s", json.dumps(resultado, ensure_ascii=False))
            if resultado.get("contacts", 0) == 0 or resultado.get("contacts_tagged", 0) == 0:
                time.sleep(POLL_INTERVAL)
        except Exception as exc:
            logger.exception("Erro inesperado no ciclo de sincronização: %s", exc)
            time.sleep(POLL_INTERVAL)


if __name__ == "__main__":
    main()
