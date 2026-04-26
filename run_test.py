"""
eval_fase1.py — Evaluación estructural de CogMate (Fase 1)
===========================================================
Ejecuta 10 preguntas contra el endpoint SSE de CogMate,
extrae métricas estructurales del workbench TTL resultante
y genera un CSV + resumen de consola.

Uso:
    python eval_fase1.py [--base-url URL] [--output results.csv]

Requisitos:
    pip install httpx rdflib rich

Ajusta BASE_URL y SESSION_PREFIX si tu despliegue local usa otra ruta.
"""

import argparse
import csv
import json
import time
from pathlib import Path
from typing import Any

import httpx
from rdflib import Graph, Namespace, RDF
from rich.console import Console
from rich.table import Table

# ──────────────────────────────────────────────────────────────
# Configuración
# ──────────────────────────────────────────────────────────────

BASE_URL = "http://localhost:8000"          # Ajusta a tu puerto
STREAM_ENDPOINT = "/agent/run"             # Ruta FastAPI expuesta en main.py
TTL_DIR = Path("data/memory")              # Donde BeliefBase serializa los grafos
SESSION_PREFIX = "eval"
TIMEOUT_SECONDS = 120

FIN = Namespace("http://fin-agent.org/ontology/")
EX  = Namespace("http://fin-agent.org/memory/")

console = Console(record=True)


def save_console_trace(path: str) -> None:
    trace_path = Path(path)
    trace_path.parent.mkdir(parents=True, exist_ok=True)
    trace_path.write_text(console.export_text(), encoding="utf-8")

# ──────────────────────────────────────────────────────────────
# Batería de 10 preguntas deliberativas
# ──────────────────────────────────────────────────────────────
# Seleccionadas para activar tensiones (Comparative / Evaluative / Causal)
# que fuercen el uso de Reconsider, Conflict y Gap.

QUESTIONS = [
    {
        "id": "q07",
        "type": "Comparative",
        "text": "¿Es más efectivo el teletrabajo total o el modelo híbrido para equipos de ingeniería de software?",
    },
    {
        "id": "q08",
        "type": "Evaluative",
        "text": "¿Debería un profesional de 35 años con ahorros moderados priorizar amortizar hipoteca o invertir en bolsa?",
    },
    {
        "id": "q09",
        "type": "Causal",
        "text": "¿Por qué los modelos de lenguaje grandes tienden a alucinar y qué mecanismos lo explican mejor?",
    },
    {
        "id": "q10",
        "type": "Evaluative",
        "text": "¿Tiene sentido que una empresa española de 50 empleados migre su infraestructura on-premise a la nube pública en 2025?",
    },
]

# ──────────────────────────────────────────────────────────────
# Llamada SSE al endpoint
# ──────────────────────────────────────────────────────────────

def run_question(session_id: str, question_text: str) -> dict[str, Any]:
    """Llama al endpoint SSE y devuelve el texto final + eventos recogidos."""
    events = []
    final_answer = None
    error = None
    current_event_type = None

    payload = {
        "message": question_text,
        "session_id": session_id,
    }

    try:
        with httpx.Client(timeout=TIMEOUT_SECONDS) as client:
            with client.stream("POST", f"{BASE_URL}{STREAM_ENDPOINT}", json=payload) as resp:
                resp.raise_for_status()
                for line in resp.iter_lines():
                    line = line.strip()
                    if not line:
                        current_event_type = None
                        continue
                    if line.startswith("event:"):
                        current_event_type = line[len("event:"):].strip()
                        continue
                    if not line.startswith("data:"):
                        continue
                    raw = line[len("data:"):].strip()
                    try:
                        event = {
                            "event": current_event_type,
                            "data": json.loads(raw),
                        }
                        events.append(event)
                        etype = event.get("event")
                        if etype == "answer_final":
                            final_answer = event.get("data", {}).get("answer")
                        if etype == "error":
                            error = event.get("data", {}).get("error")
                    except json.JSONDecodeError:
                        pass
    except Exception as exc:
        error = str(exc)

    return {"events": events, "final_answer": final_answer, "error": error}

# ──────────────────────────────────────────────────────────────
# Extracción de métricas del workbench TTL
# ──────────────────────────────────────────────────────────────

def load_workbench(session_id: str) -> Graph:
    path = TTL_DIR / f"workbench_{session_id}.ttl"
    g = Graph()
    if path.exists():
        g.parse(str(path), format="turtle")
    return g


def load_world(session_id: str) -> Graph:
    path = TTL_DIR / f"world_{session_id}.ttl"
    g = Graph()
    if path.exists():
        g.parse(str(path), format="turtle")
    return g


def count_type(g: Graph, rdf_class) -> int:
    return sum(1 for _ in g.subjects(RDF.type, rdf_class))


def extract_metrics(session_id: str, events: list) -> dict[str, Any]:
    wb = load_workbench(session_id)
    world = load_world(session_id)

    # ── Operadores ejecutados (del historial SSE o del grafo) ──
    exec_steps = []
    for step in wb.subjects(RDF.type, EX.ExecutionStep):
        idx = next((int(idx_val) for idx_val in wb.objects(step, EX.stepIndex)), 0)
        op_id = next((str(op_val) for op_val in wb.objects(step, EX.operatorId)), "")
        if op_id:
            exec_steps.append((idx, op_id))
    exec_steps.sort(key=lambda item: item[0])
    op_ids = [op_id for _, op_id in exec_steps]

    # ── Vocabulario utilizado (de 7 conceptos cuántos aparecen) ──
    concept_classes = {
        "Question":   FIN.EpistemicQuestion,
        "Hypothesis": FIN.EpistemicHypothesis,
        "Evidence":   FIN.EpistemicEvidence,
        "Warrant":    FIN.EpistemicWarrant,
        "Gap":        FIN.EpistemicGap,
        "Conflict":   FIN.EpistemicConflict,
        "Assumption": FIN.EpistemicAssumption,
    }
    concept_counts = {name: count_type(wb, cls) for name, cls in concept_classes.items()}
    vocab_coverage = sum(1 for v in concept_counts.values() if v > 0)  # de 7

    # ── Terminación por suficiencia ──
    # CommitAnswer sólo se ejecuta con Sufficiency=true por contrato
    commit_executed = "CommitAnswer" in op_ids
    answer_in_world = count_type(world, FIN.AgentResponse) > 0
    terminated_by_sufficiency = commit_executed and answer_in_world

    # ── Corrección no monotónica ──
    retracted = sum(
        1 for _ in wb.subject_objects(FIN.status)
        if str(_[1]) in ("Retracted", "Refuted")
    )
    reconsider_count = op_ids.count("Reconsider")

    # ── Resolución de conflictos ──
    total_conflicts = count_type(wb, FIN.EpistemicConflict)
    resolved_conflicts = sum(
        1 for s, o in wb.subject_objects(FIN.status)
        if (s, RDF.type, FIN.EpistemicConflict) in wb and str(o) == "Resolved"
    )
    active_conflicts_at_close = sum(
        1 for s, o in wb.subject_objects(FIN.status)
        if (s, RDF.type, FIN.EpistemicConflict) in wb and str(o) == "Active"
    )

    # ── Invariantes ──
    invariants_detected = count_type(wb, EX.InvariantViolation)
    # Si CommitAnswer se ejecutó, invariants_hold=true por contrato del SufficiencyEvaluator
    invariants_hold_at_close = terminated_by_sufficiency  # implícito

    # ── Longitud de traza ──
    n_steps = len(op_ids)

    return {
        "n_steps": n_steps,
        "operators": " → ".join(op_ids) if op_ids else "(vacío)",
        "terminated_by_sufficiency": terminated_by_sufficiency,
        "reconsider_count": reconsider_count,
        "retracted_or_refuted": retracted,
        "vocab_coverage": vocab_coverage,
        "concept_counts": concept_counts,
        "total_conflicts": total_conflicts,
        "resolved_conflicts": resolved_conflicts,
        "active_conflicts_at_close": active_conflicts_at_close,
        "invariants_detected": invariants_detected,
        "invariants_hold_at_close": invariants_hold_at_close,
    }

# ──────────────────────────────────────────────────────────────
# Main
# ──────────────────────────────────────────────────────────────

def main():
    global BASE_URL

    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", default=BASE_URL)
    parser.add_argument("--output", default="resultados_fase1.csv")
    parser.add_argument("--trace-output", default="trazas_terminal.txt")
    parser.add_argument("--dry-run", action="store_true",
                        help="Sólo muestra las preguntas sin ejecutar")
    args = parser.parse_args()

    BASE_URL = args.base_url

    if args.dry_run:
        for q in QUESTIONS:
            console.print(f"[bold]{q['id']}[/bold] [{q['type']}] {q['text']}")
        save_console_trace(args.trace_output)
        console.print(f"[green]Traza guardada:[/green] {args.trace_output}")
        return

    rows = []

    console.rule("[bold blue]CogMate — Evaluación Estructural Fase 1")

    for q in QUESTIONS:
        session_id = f"{SESSION_PREFIX}_{q['id']}_{int(time.time())}"
        console.print(f"\n[cyan]▶ {q['id']}[/cyan] {q['text'][:70]}…")

        t0 = time.perf_counter()
        result = run_question(session_id, q["text"])
        elapsed = round(time.perf_counter() - t0, 1)

        if result["error"]:
            console.print(f"  [red]ERROR:[/red] {result['error']}")
            rows.append({
                "id": q["id"],
                "type": q["type"],
                "session_id": session_id,
                "elapsed_s": elapsed,
                "error": result["error"],
                "terminated_by_sufficiency": False,
                "n_steps": 0,
                "operators": "",
                "reconsider_count": 0,
                "retracted_or_refuted": 0,
                "vocab_coverage": 0,
                "total_conflicts": 0,
                "resolved_conflicts": 0,
                "active_conflicts_at_close": 0,
                "invariants_detected": 0,
                "invariants_hold_at_close": False,
            })
            continue

        metrics = extract_metrics(session_id, result["events"])

        ok = "✓" if metrics["terminated_by_sufficiency"] else "✗"
        console.print(
            f"  {ok} suficiencia | "
            f"{metrics['n_steps']} pasos | "
            f"vocab {metrics['vocab_coverage']}/7 | "
            f"conflictos {metrics['resolved_conflicts']}/{metrics['total_conflicts']} resueltos | "
            f"reconsider×{metrics['reconsider_count']} | "
            f"{elapsed}s"
        )

        rows.append({
            "id": q["id"],
            "type": q["type"],
            "session_id": session_id,
            "elapsed_s": elapsed,
            "error": "",
            **{k: v for k, v in metrics.items() if k != "concept_counts"},
        })

    # ── CSV ──
    if rows:
        fieldnames = list(rows[0].keys())
        with open(args.output, "w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=fieldnames)
            writer.writeheader()
            writer.writerows(rows)
        console.print(f"\n[green]CSV guardado:[/green] {args.output}")

    # ── Tabla resumen ──
    table = Table(title="Resultados estructurales", show_lines=True)
    table.add_column("ID", style="cyan")
    table.add_column("Tipo")
    table.add_column("Sufic.", justify="center")
    table.add_column("Pasos", justify="right")
    table.add_column("Vocab/7", justify="right")
    table.add_column("Conflictos res.", justify="right")
    table.add_column("Reconsider", justify="right")
    table.add_column("Retr./Ref.", justify="right")
    table.add_column("Invariantes", justify="right")
    table.add_column("Tiempo(s)", justify="right")

    for r in rows:
        suf = "[green]✓[/green]" if r.get("terminated_by_sufficiency") else "[red]✗[/red]"
        conf = f"{r.get('resolved_conflicts', 0)}/{r.get('total_conflicts', 0)}"
        table.add_row(
            r["id"], r["type"], suf,
            str(r.get("n_steps", "")),
            str(r.get("vocab_coverage", "")),
            conf,
            str(r.get("reconsider_count", "")),
            str(r.get("retracted_or_refuted", "")),
            str(r.get("invariants_detected", "")),
            str(r.get("elapsed_s", "")),
        )

    console.print(table)

    # ── Agregados ──
    valid = [r for r in rows if not r.get("error")]
    if valid:
        suf_rate = sum(1 for r in valid if r["terminated_by_sufficiency"]) / len(valid)
        avg_vocab = sum(r["vocab_coverage"] for r in valid) / len(valid)
        avg_steps = sum(r["n_steps"] for r in valid) / len(valid)
        console.print(
            f"\n[bold]Resumen:[/bold] "
            f"suficiencia {suf_rate:.0%} | "
            f"vocab medio {avg_vocab:.1f}/7 | "
            f"pasos medios {avg_steps:.1f}"
        )

    save_console_trace(args.trace_output)
    console.print(f"[green]Traza guardada:[/green] {args.trace_output}")


if __name__ == "__main__":
    main()
