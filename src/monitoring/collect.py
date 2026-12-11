"""Coleta centralizada dos sinais de observabilidade (Etapa 3).

Lê somente artefatos já gerados pelas Etapas 1 e 2 — nenhum dado de cliente:

- reports/validation/*.json          resultado do contrato por lote (logs de ingestão)
- reports/drift/drift_metrics.json   PSI e KS por variável e por mês (testes de drift)
- reports/drift/predictions.md       desempenho do modelo: controle x drift por mês
- models/baseline_metadata.json      versão e linhagem do modelo em produção

Usa apenas a biblioteca padrão, para rodar sem as dependências de ML.
"""

import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, TypedDict

MONTH_PATTERN = re.compile(r"production_M(\d+)$")


class BatchEvent(TypedDict):
    """Um lote validado pelo contrato de dados (Etapa 1)."""

    lote: str
    tipo: str  # producao | demo | curadoria
    mes: int | None
    status: str
    motivo: str
    registros: int
    validos: int
    quarentena: int
    taxa_quarentena: float
    violacoes: dict[str, int]
    avisos: dict[str, int]
    validado_em: str


class PredictionRow(TypedDict):
    """Desempenho de um mês: controle (sem drift) → produção com drift."""

    mes: int
    auc: tuple[float, float]
    ks: tuple[float, float]
    aprovacao: tuple[float, float]
    inadimplencia_aprovados: tuple[float, float]


@dataclass(frozen=True)
class Snapshot:
    """Todos os sinais lidos de uma vez, prontos para avaliação."""

    events: list[BatchEvent]
    months: list[dict[str, Any]]
    predictions: list[PredictionRow]
    model: dict[str, Any]


def batch_type(batch_id: str) -> str:
    """Classifica o lote: cenários de demonstração, saneamento histórico ou produção."""
    if batch_id.startswith("demo_"):
        return "demo"
    if batch_id.endswith("_curation"):
        return "curadoria"
    return "producao"


def _batch_month(batch_id: str) -> int | None:
    match = MONTH_PATTERN.search(batch_id)
    return int(match.group(1)) if match else None


def _to_batch_event(raw: dict[str, Any]) -> BatchEvent:
    return BatchEvent(
        lote=raw["batch_id"],
        tipo=batch_type(raw["batch_id"]),
        mes=_batch_month(raw["batch_id"]),
        status=raw["status"],
        motivo=raw["reason"],
        registros=raw["n_rows"],
        validos=raw["n_valid"],
        quarentena=raw["n_quarantined"],
        taxa_quarentena=raw["failure_rate"],
        violacoes=raw["violations_by_rule"],
        avisos=raw["warnings_by_rule"],
        validado_em=raw["validated_at"],
    )


def load_batch_events(validation_dir: Path) -> list[BatchEvent]:
    """Lê os resumos de validação e devolve os lotes ordenados por nome."""
    files = sorted(validation_dir.glob("*.json"))
    raws = [json.loads(path.read_text(encoding="utf-8")) for path in files]
    return [_to_batch_event(raw) for raw in raws]


def load_drift_months(metrics_file: Path) -> list[dict[str, Any]]:
    """Métricas de drift por mês (PSI e KS por variável), geradas pela Etapa 2."""
    document = json.loads(metrics_file.read_text(encoding="utf-8"))
    return document["months"]


def parse_pair(cell: str) -> tuple[float, float]:
    """Converte 'antes → depois' (valores com % ou decimais) em dois floats."""
    before, after = (part.strip() for part in cell.split("→"))
    return _parse_number(before), _parse_number(after)


def _parse_number(text: str) -> float:
    if text.endswith("%"):
        return float(text[:-1]) / 100
    return float(text)


def parse_predictions(report_file: Path) -> list[PredictionRow]:
    """Lê a tabela de predições (Etapa 2) gerada em Markdown."""
    lines = report_file.read_text(encoding="utf-8").splitlines()
    table_lines = [line for line in lines if line.startswith("|")]
    header = [cell.strip() for cell in table_lines[0].strip("|").split("|")]
    return [_prediction_row(dict(zip(header, _cells(line)))) for line in table_lines[2:]]


def _cells(line: str) -> list[str]:
    return [cell.strip() for cell in line.strip("|").split("|")]


def _prediction_row(cells: dict[str, str]) -> PredictionRow:
    return PredictionRow(
        mes=int(cells["mês"]),
        auc=parse_pair(cells["auc"]),
        ks=parse_pair(cells["ks"]),
        aprovacao=parse_pair(cells["aprovação"]),
        inadimplencia_aprovados=parse_pair(cells["inadimplência_aprovados"]),
    )


def load_model_info(metadata_file: Path) -> dict[str, Any]:
    """Versão, linhagem e métricas de validação do modelo em produção."""
    metadata = json.loads(metadata_file.read_text(encoding="utf-8"))
    keys = ("model_version", "algorithm", "lineage", "decision_threshold", "metrics")
    return {key: metadata[key] for key in keys}


def collect_snapshot(reports_dir: Path, models_dir: Path) -> Snapshot:
    """Reúne as três fontes de observabilidade em um único retrato do pipeline."""
    return Snapshot(
        events=load_batch_events(reports_dir / "validation"),
        months=load_drift_months(reports_dir / "drift" / "drift_metrics.json"),
        predictions=parse_predictions(reports_dir / "drift" / "predictions.md"),
        model=load_model_info(models_dir / "baseline_metadata.json"),
    )
