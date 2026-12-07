from celery import Celery
from celery.schedules import crontab
from dotenv import load_dotenv
import os

load_dotenv()

BROKER_URL = os.getenv("CELERY_BROKER_URL", "pyamqp://guest:guest@rabbitmq:5672//")

app = Celery(
    "tasks",
    broker=BROKER_URL,
    backend="rpc://",
)

app.conf.update(
    task_serializer="json",
    accept_content=["json"],
    result_serializer="json",
    timezone="America/Sao_Paulo",
    enable_utc=True,
    task_track_started=True,
    result_expires=3600,
    beat_schedule={
        "fix-connections-nbs-every-60s": {
            "task": "tasks.fix_connections.fix_connections_nbs",
            "schedule": 60.0,
        },
        "send-acompanhamento-diretoria-13-00": {
            "task": "tasks.acompanhamento_diretoria.send_acompanhamento_diretoria",
            "schedule": crontab(hour=13, minute=0, day_of_week='1-5'),
        },
        "send-acompanhamento-diretoria-17-30": {
            "task": "tasks.acompanhamento_diretoria.send_acompanhamento_diretoria",
            "schedule": crontab(hour=17, minute=30, day_of_week='1-5'),
        },
        "send-acompanhamento-diretoria-18-00": {
            "task": "tasks.acompanhamento_diretoria.send_acompanhamento_diretoria",
            "schedule": crontab(hour=18, minute=0, day_of_week='1-5'),
        },
        "fix-crm-proposta-zero-every-5min": {
            "task": "tasks.fix_crm_proposta.fix_crm_proposta_zero",
            "schedule": 300.0,
        },
        "sync-propostas-rdstation-every-30s": {
            "task": "tasks.sync_rdstation.sync_propostas_rdstation",
            "schedule": 5.0,
        },
        "sync-propostas-rdstation-caiuas-every-30s": {
            "task": "tasks.sync_rdstation_caiuas.sync_propostas_rdstation_caiuas",
            "schedule": 5.0,
        },
        "sync-form-rdstation-every-5min": {
            "task": "tasks.sync_form_rdstation.sync_form_rdstation",
            "schedule": 300.0,
        },
        "prospeccao-oficina-hoje-08-00": {
            "task": "tasks.prospeccao_oficina_troca.prospeccao_oficina_hoje",
            "schedule": crontab(hour=8, minute=0, day_of_week='1-6'),
        },
        "prospeccao-oficina-amanha-17-00": {
            "task": "tasks.prospeccao_oficina_troca.prospeccao_oficina_amanha",
            "schedule": crontab(hour=17, minute=0, day_of_week='1-6'),
        },
        "process-myhonda-leads-every-30s": {
            "task": "tasks.myhonda_leads.process_myhonda_leads",
            "schedule": 30.0,
        },
        "send-wpp-agendamento-every-5s": {
            "task": "tasks.send_wpp_agendamento.process_send_wpp_agendamento",
            "schedule": 5.0,
        },
        "atribuir-conversa-posvenda-every-2s": {
            "task": "tasks.atribuir_conversa_posvenda.atribuir_conversa_posvenda",
            "schedule": 2.0,
        },
        "ads-fluxo-loja-diario-12-00": {
            "task": "tasks.ads_fluxo_loja_runner.run_ads_fluxo_loja_module",
            "schedule": crontab(hour=12, minute=0),
        },
        "ads-os-fechadas-diario-12-30": {
            "task": "tasks.ads_os_fechadas_runner.run_ads_os_fechadas_module",
            "schedule": crontab(hour=12, minute=30),
        },
        "ads-orcamentos-diario-13-00": {
            "task": "tasks.ads_orcamentos_runner.run_ads_orcamentos_module",
            "schedule": crontab(hour=13, minute=0),
        },
        "ads-veiculos-entregues-diario-13-30": {
            "task": "tasks.ads_veiculos_entregues_runner.run_ads_veiculos_entregues_module",
            "schedule": crontab(hour=13, minute=30),
        },
        "notifica-processo-08-00": {
            "task": "tasks.notifica_processo_runner.run_notifica_processo_module",
            "schedule": crontab(hour=8, minute=0, day_of_week='1-6'),
        },
        "rel-veic-chao-sem-faturar-08-10": {
            "task": "tasks.rel_veic_chao_sem_faturar_runner.run_rel_veic_chao_sem_faturar_module",
            "schedule": crontab(hour=8, minute=10),
        },
        "fechamento-myhonda-23-49": {
            "task": "tasks.fechamento_myhonda_runner.run_fechamento_myhonda_module",
            "schedule": crontab(hour=23, minute=49),
        },
    },
)

app.conf.imports = ["tasks.fix_connections", "tasks.acompanhamento_diretoria", "tasks.fix_crm_proposta", "tasks.sync_rdstation", "tasks.sync_rdstation_caiuas", "tasks.sync_form_rdstation", "tasks.prospeccao_oficina_troca", "tasks.myhonda_leads", "tasks.crm_eventos_atraso", "tasks.send_wpp_agendamento", "tasks.ads_fluxo_loja_runner", "tasks.ads_os_fechadas_runner", "tasks.ads_orcamentos_runner", "tasks.ads_veiculos_entregues_runner", "tasks.atribuir_conversa_posvenda", "tasks.notifica_processo_runner", "tasks.rel_veic_chao_sem_faturar_runner", "tasks.fechamento_myhonda_runner", "tasks.syn_campanha_fb", "tasks.fechamento_leads_agencia"]

@app.task(bind=True)
def debug_task(self):
    print(f"Request: {self.request!r}")

if __name__ == "__main__":
    app.start()
