"""Genera las páginas HTML de evidencia (código de cada prueba, salida real de consola y tablas de
resultados) que luego fotografía capturar_html.mjs.

Uso (desde la raíz del proyecto):
    .venv\\Scripts\\python.exe 03-pruebas-capitulo-IV\\herramientas\\generar_capturas.py <dir_reportes> <dir_html>
<dir_reportes>: carpeta con los reportes copiados de la ejecución (logs y JSON).
Nada de lo que se muestra se inventa: el código se lee de los archivos y las cifras de los reportes.
"""
import ast
import html
import json
import re
import sys
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

from pygments import highlight
from pygments.formatters import HtmlFormatter
from pygments.lexers import PythonLexer, TypeScriptLexer

ROOT = Path(__file__).resolve().parents[2]
ANSI = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")
FORMATTER_STYLE = "default"

CSS = """
* { box-sizing: border-box; }
body { margin: 0; padding: 24px; background: #eef1f5; font-family: "Segoe UI", Arial, sans-serif; }
#capture { width: 1180px; background: #fff; border: 1px solid #cfd6df; border-radius: 10px; overflow: hidden; }
.hdr { display: flex; align-items: center; gap: 12px; padding: 12px 16px; background: #1f2a44; color: #fff; }
.badge { background: #4f46e5; border-radius: 6px; padding: 3px 9px; font-weight: 700; font-size: 14px; }
.title { font-weight: 600; font-size: 15px; flex: 1; }
.file { font-family: Consolas, monospace; font-size: 12.5px; color: #c7d2fe; }
.code { font-size: 13.5px; }
.code table { border-collapse: collapse; width: 100%; }
.code td.linenos { background: #f3f4f6; color: #8b95a5; text-align: right; padding: 8px 10px; user-select: none; border-right: 1px solid #e5e7eb; }
.code td.code { padding: 8px 14px; width: 100%; }
.code pre { margin: 0; font-family: Consolas, "Cascadia Mono", monospace; line-height: 1.45; white-space: pre; }
.term { background: #0f172a; color: #e2e8f0; font-family: Consolas, monospace; font-size: 13px; line-height: 1.5;
        padding: 14px 16px; white-space: pre-wrap; word-break: break-word; }
.term .ok { color: #4ade80; } .term .bad { color: #f87171; font-weight: 700; } .term .skip { color: #facc15; }
.term .info { color: #93c5fd; } .term .dim { color: #94a3b8; }
table.res { border-collapse: collapse; width: 100%; font-size: 14px; }
table.res th { background: #e0e7ff; color: #1e1b4b; text-align: left; padding: 8px 10px; border-bottom: 2px solid #c7d2fe; }
table.res td { padding: 7px 10px; border-bottom: 1px solid #e5e7eb; font-variant-numeric: tabular-nums; }
.pass { color: #15803d; font-weight: 700; } .fail { color: #b91c1c; font-weight: 700; }
.note { padding: 10px 16px; font-size: 13px; color: #374151; background: #f9fafb; border-top: 1px solid #e5e7eb; }
h3.sub { margin: 0; padding: 10px 16px 4px; font-size: 14px; color: #1f2a44; }
""" + HtmlFormatter(style=FORMATTER_STYLE).get_style_defs(".code")


# --------------------------------------------------------------------------- #
# Extracción de fragmentos de código (líneas reales del archivo)
# --------------------------------------------------------------------------- #
def python_span(path: Path, names: Sequence[str]) -> Tuple[int, int]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    spans = []
    for name in names:
        parent, _, child = name.rpartition(".")
        scope = tree.body
        if parent:
            scope = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == parent).body
        node = next(n for n in scope if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and n.name == child)
        start = min([node.lineno] + [d.lineno for d in getattr(node, "decorator_list", [])])
        spans.append((start, node.end_lineno))
    return min(s for s, _ in spans), max(e for _, e in spans)


def ts_span(path: Path, names: Sequence[str]) -> Tuple[int, int]:
    lines = path.read_text(encoding="utf-8").splitlines()
    spans = []
    for name in names:
        pattern = re.compile(rf"(test\('{re.escape(name)}'|function {re.escape(name)}\b|class {re.escape(name)}\b)")
        start = next(i for i, line in enumerate(lines) if pattern.search(line))
        depth, opened = 0, False
        for end in range(start, len(lines)):
            for char in lines[end]:
                if char == "{":
                    depth, opened = depth + 1, True
                elif char == "}":
                    depth -= 1
            if opened and depth <= 0:
                break
        spans.append((start + 1, end + 1))
    return min(s for s, _ in spans), max(e for _, e in spans)


def code_block(rel_path: str, names: Sequence[str]) -> Tuple[str, str]:
    path = ROOT / rel_path
    is_py = path.suffix == ".py"
    start, end = (python_span if is_py else ts_span)(path, names)
    source = "\n".join(path.read_text(encoding="utf-8").splitlines()[start - 1:end])
    lexer = PythonLexer() if is_py else TypeScriptLexer()
    body = highlight(source, lexer, HtmlFormatter(style=FORMATTER_STYLE, linenos="table", linenostart=start))
    return f"<div class='code'>{body}</div>", f"{rel_path}:{start}-{end}"


# --------------------------------------------------------------------------- #
# Salida de consola real
# --------------------------------------------------------------------------- #
def terminal(log_path: Path, include: Sequence[str], max_lines: int = 60) -> str:
    raw = ANSI.sub("", log_path.read_text(encoding="utf-8", errors="replace"))
    selected = [line for line in raw.splitlines() if any(re.search(p, line) for p in include)]
    rendered = []
    for line in selected[:max_lines]:
        text = html.escape(line)
        if re.search(r"PASSED|\bok \d|√|\bpassed\b|PASS ", line) and not re.search(r"failed", line):
            cls = "ok"
        elif re.search(r"FAILED|\bfailed\b|^E |AssertionError|✘|×", line):
            cls = "bad"
        elif "SKIPPED" in line or "skipped" in line:
            cls = "skip"
        elif re.search(r"CP-|Bloom|Recomendaciones|Ingesta|Ranking|Variante|umbral=|Mejor modelo|Random Forest", line):
            cls = "info"
        else:
            cls = "dim"
        rendered.append(f"<span class='{cls}'>{text}</span>")
    return "<div class='term'>" + "\n".join(rendered) + "</div>"


# --------------------------------------------------------------------------- #
# Tablas de resultados (desde los JSON de la ejecución)
# --------------------------------------------------------------------------- #
def verdict(ok: bool) -> str:
    return "<span class='pass'>Cumple</span>" if ok else "<span class='fail'>No cumple</span>"


def models_table(report: Dict, key: str) -> str:
    rows = "".join(
        f"<tr><td>{html.escape(r['label'])}</td><td>{r['threshold_mean']:.3f}</td>"
        f"<td>{r['recall']:.4f} ± {r['recall_std']:.3f}</td><td>{r['f1_macro']:.4f} ± {r['f1_macro_std']:.3f}</td>"
        f"<td>{r['precision']:.4f}</td><td>{r['roc_auc']:.4f}</td><td>{verdict(r['meets_criteria'])}</td></tr>"
        for r in report[key])
    return ("<table class='res'><tr><th>Modelo</th><th>Umbral</th><th>Recall (≥ 0.88)</th><th>F1 macro (≥ 0.85)</th>"
            f"<th>Precisión</th><th>AUC</th><th>Criterio</th></tr>{rows}</table>")


def latency_table(backend: Dict, client: Dict) -> str:
    def row(label: str, s: Dict, limit: float) -> str:
        return (f"<tr><td>{label}</td><td>{s['n']}</td><td>{s['mean_ms']:.2f}</td><td>{s['p50_ms']:.2f}</td>"
                f"<td>{s['p95_ms']:.2f}</td><td>{s['max_ms']:.2f}</td><td>&lt; {limit:.0f}</td><td>{verdict(s['p95_ms'] < limit)}</td></tr>")
    rows = (row("Cliente: clic → GET /recommendations → render Shadow DOM (performance.now)", client, 200)
            + row("Servidor: GET /api/v1/recommendations (riesgo + TF-IDF, perf_counter)", backend["recomendaciones_http_e2e"], 200)
            + row("Servidor: POST /api/v1/telemetry/event", backend["ingesta_http_e2e"], 50)
            + row("Ranking Top-N sobre 1 000 materiales", backend["ranking_top_n_1000_materiales"], 150))
    return ("<table class='res'><tr><th>Medición</th><th>n</th><th>Media ms</th><th>p50 ms</th><th>p95 ms</th>"
            f"<th>Máx. ms</th><th>Límite p95</th><th>Criterio</th></tr>{rows}</table>")


def ia01_table(m: Dict) -> str:
    return ("<table class='res'><tr><th>Métrica (200 estudiantes sintéticos)</th><th>Resultado</th><th>Criterio</th><th></th></tr>"
            f"<tr><td>Precision@3 (media)</td><td>{m['precision_at_3']:.4f}</td><td>≥ 0.80</td><td>{verdict(m['precision_at_3'] >= 0.8)}</td></tr>"
            f"<tr><td>Mean Reciprocal Rank (MRR)</td><td>{m['mrr']:.4f}</td><td>≥ 0.75</td><td>{verdict(m['mrr'] >= 0.75)}</td></tr>"
            f"<tr><td>Noise Rate (score &lt; 0.50 enviados)</td><td>{m['noise_rate'] * 100:.1f} %</td><td>= 0 %</td><td>{verdict(m['noise_rate'] == 0)}</td></tr>"
            f"<tr><td>Tarjetas por estudiante (media)</td><td>{m['tarjetas_promedio']:.2f}</td><td>Top-3</td><td></td></tr></table>")


# --------------------------------------------------------------------------- #
# Página
# --------------------------------------------------------------------------- #
def page(case: str, title: str, subtitle: str, body: str, note: Optional[str] = None) -> str:
    note_html = f"<div class='note'>{note}</div>" if note else ""
    return (f"<!doctype html><html lang='es'><head><meta charset='utf-8'><style>{CSS}</style></head><body>"
            f"<div id='capture'><div class='hdr'><span class='badge'>{case}</span><span class='title'>{html.escape(title)}</span>"
            f"<span class='file'>{html.escape(subtitle)}</span></div>{body}{note_html}</div></body></html>")


def main(reports: Path, out: Path) -> None:
    out.mkdir(parents=True, exist_ok=True)
    pytest_log, jest_log, pw_log = reports / "pytest-output.log", reports / "jest-output.log", reports / "playwright-output.log"
    B, F = "01-backend/", "02-extension-frontend/"
    captures: List[Tuple[str, str, str, str]] = []  # (archivo, caso, título, html)

    def code(name: str, case: str, title: str, rel: str, names: Sequence[str], note: Optional[str] = None) -> None:
        body, location = code_block(rel, names)
        captures.append((name, case, title, page(case, title, location, body, note)))

    def term(name: str, case: str, title: str, log: Path, include: Sequence[str], note: Optional[str] = None) -> None:
        captures.append((name, case, title, page(case, title, f"salida real: {log.name}", terminal(log, include), note)))

    # CP-UNIT-01
    code("CP-UNIT-01_01_codigo_anonymizer", "CP-UNIT-01", "AnonymizerService.hash_user_id (HMAC-SHA256 + sal)",
         B + "app/core/security.py", ["AnonymizerService.hash_user_id"])
    code("CP-UNIT-01_02_prueba_ejemplo_plan", "CP-UNIT-01", "Pasos del plan: hashUserId('estudiante@unmsm.edu.pe')",
         B + "tests/test_cp_unit_01_anonymizer.py", ["test_hash_user_id_plan_example_is_64_hex_deterministic_and_not_reversible"])
    code("CP-UNIT-01_03_prueba_colisiones_irreversibilidad", "CP-UNIT-01", "Irreversibilidad (ataque de diccionario) y 0 colisiones en 100 000 IDs",
         B + "tests/test_cp_unit_01_anonymizer.py", ["test_anonymizer_irreversibility_against_dictionary_attack", "test_anonymizer_zero_collisions_over_100k_ids"])
    term("CP-UNIT-01_04_ejecucion", "CP-UNIT-01", "Ejecución PyTest", pytest_log, [r"test_cp_unit_01.*(PASSED|FAILED)"])

    # CP-IA-01
    code("CP-IA-01_01_codigo_recomendador", "CP-IA-01", "Filtro por umbral 0.50 y Top-N (CosineSimilarityRecommender.recommend)",
         B + "app/services/recommender_service.py", ["CosineSimilarityRecommender.recommend"])
    code("CP-IA-01_02_metricas", "CP-IA-01", "Definición de Precision@k, Reciprocal Rank y Noise Rate",
         B + "tests/test_cp_ia_01_recommender_metrics.py", ["precision_at_k", "reciprocal_rank", "noise_rate"])
    code("CP-IA-01_03_prueba_vector_plan", "CP-IA-01", "gapVector = [0.1, 0.9, 0.2] → Precision@3 y Noise Rate",
         B + "tests/test_cp_ia_01_recommender_metrics.py", ["test_plan_gap_vector_precision_at_3_and_zero_noise"])
    code("CP-IA-01_04_prueba_200_estudiantes", "CP-IA-01", "Precision@3, MRR y Noise Rate sobre 200 estudiantes sintéticos",
         B + "tests/test_cp_ia_01_recommender_metrics.py", ["test_precision_mrr_and_noise_over_200_synthetic_students"])
    term("CP-IA-01_05_ejecucion", "CP-IA-01", "Ejecución PyTest", pytest_log, [r"test_cp_ia_01.*(PASSED|FAILED)", r"^CP-IA-01"])
    ia01 = json.loads((reports / "ia_recommender_metrics.json").read_text(encoding="utf-8"))
    captures.append(("CP-IA-01_06_resultados", "CP-IA-01", "Resultados",
                     page("CP-IA-01", "Métricas del recomendador (resultado real)", "ia_recommender_metrics.json", ia01_table(ia01),
                          "Catálogo y estudiantes sintéticos: las cifras describen el comportamiento sobre ese escenario.")))

    # CP-IA-02
    code("CP-IA-02_01_dataset_sintetico", "CP-IA-02", "Generador del dataset sintético (200 estudiantes)",
         B + "app/services/risk_classifier_service.py", ["generate_synthetic_students"])
    code("CP-IA-02_02_modelos", "CP-IA-02", "Los 5 modelos comparados (Pipeline sin fuga de datos)",
         B + "app/services/risk_classifier_service.py", ["build_models"])
    code("CP-IA-02_03_umbral_cv_anidada", "CP-IA-02", "Ajuste del umbral priorizando el Recall (CV interna)",
         B + "app/services/risk_classifier_service.py", ["choose_threshold", "RecallTargetThreshold"])
    code("CP-IA-02_04_comparacion", "CP-IA-02", "Validación cruzada estratificada repetida 5x5",
         B + "app/services/risk_classifier_service.py", ["compare_models"])
    code("CP-IA-02_05_prueba_criterio_rf", "CP-IA-02", "Criterio del plan sobre Random Forest",
         B + "tests/test_cp_ia_02_risk_classifier.py", ["test_random_forest_meets_recall_and_f1_macro_criteria"])
    term("CP-IA-02_06_ejecucion", "CP-IA-02", "Ejecución PyTest (incluye el fallo real)", pytest_log,
         [r"test_cp_ia_02.*(PASSED|FAILED)", r"^E\s+AssertionError", r"^(Random Forest umbral|Variante|  \S.*umbral=|Mejor modelo)"])
    ia02 = json.loads((reports / "ia_model_comparison.json").read_text(encoding="utf-8"))
    captures.append(("CP-IA-02_07_tabla_comparativa", "CP-IA-02", "Comparativa",
                     page("CP-IA-02", "Comparativa de clasificadores de riesgo (resultado real)", "ia_model_comparison.json",
                          "<h3 class='sub'>Variante A · umbral fijo 0.5</h3>" + models_table(ia02, "variante_A_umbral_0_5")
                          + "<h3 class='sub'>Variante B · umbral ajustado (CV anidada, prioridad Recall)</h3>"
                          + models_table(ia02, "variante_B_umbral_ajustado_cv_anidada"),
                          f"Dataset sintético: {ia02['dataset']['estudiantes']} estudiantes, {ia02['dataset']['en_riesgo']} en riesgo. "
                          f"Protocolo: {html.escape(ia02['protocolo'])}. Mejor modelo según la regla: "
                          f"{html.escape(ia02['mejor_modelo'])}.")))

    # CP-INT-01
    code("CP-INT-01_01_codigo_tracker_jest", "CP-INT-01", "Cliente: clic + 3,5 s de permanencia → búfer local",
         F + "tests/unit/telemetry-tracker.test.ts", ["test_click_and_3_5s_dwell_are_added_to_local_buffer_in_order"])
    code("CP-INT-01_02_prueba_escenario_plan", "CP-INT-01", "Servidor: vaciado del búfer → POST /telemetry/event → telemetria_logs",
         B + "tests/test_cp_int_01_telemetry_ingest.py", ["test_plan_scenario_click_and_dwell_3_5s_are_persisted_with_user_hash"])
    code("CP-INT-01_03_prueba_lote_concurrente", "CP-INT-01", "Lote de 20 eventos concurrentes y verificación JSONB",
         B + "tests/test_cp_int_01_telemetry_ingest.py", ["test_ingest_batch_is_accepted_and_persisted_in_jsonb"])
    term("CP-INT-01_04_ejecucion_pytest", "CP-INT-01", "Ejecución PyTest (servidor)", pytest_log, [r"test_cp_int_01.*(PASSED|FAILED)"])
    term("CP-INT-01_05_ejecucion_jest", "CP-INT-01", "Ejecución Jest (cliente)", jest_log, [r"telemetry-tracker", r"√ test_(click|dwell|tracker)"])

    # CP-INT-02
    code("CP-INT-02_01_codigo_endpoints", "CP-INT-02", "POST /api/v1/diagnostic (201) y GET /api/v1/profile/status",
         B + "app/api/v1/endpoints/telemetry.py", ["submit_diagnostic", "get_profile_status"])
    code("CP-INT-02_02_prueba_flujo", "CP-INT-02", "Flujo Cold-Start de un usuario nuevo",
         B + "tests/test_cp_int_02_cold_start.py", ["test_cold_start_new_user_end_to_end_flow"])
    term("CP-INT-02_03_ejecucion", "CP-INT-02", "Ejecución PyTest", pytest_log, [r"test_cp_int_02.*(PASSED|FAILED)"])

    # CP-SYS-01
    code("CP-SYS-01_01_codigo_motor_adaptativo", "CP-SYS-01", "Motor adaptativo: riesgo → nivel de Bloom → ruta",
         B + "app/services/adaptive_service.py", ["build_recommendations"])
    code("CP-SYS-01_02_prueba_tres_recursos", "CP-SYS-01", "E2E: 3 recursos → inferencia → Bloom y tarjetas actualizados",
         F + "tests/e2e/classroom.spec.ts", ["test_three_resources_trigger_risk_inference_and_update_bloom_and_cards"])
    code("CP-SYS-01_03_prueba_cold_start_ui", "CP-SYS-01", "E2E: diagnóstico de 5 preguntas en el Shadow DOM",
         F + "tests/e2e/classroom.spec.ts", ["test_cold_start_five_questions_unlock_panel_and_render_adaptive_cards"])
    term("CP-SYS-01_04_ejecucion", "CP-SYS-01", "Ejecución Playwright (Chromium headless + extensión)", pw_log,
         [r"Running \d+ tests", r"\bok \d+ ", r"✘|x\s+\d+ ", r"Bloom ", r"^\s+\d+ (passed|failed)", r"Cold-start enviado"])

    # CP-NF-01
    code("CP-NF-01_01_prueba_cliente", "CP-NF-01", "Cliente: performance.now() hasta el renderizado en el Shadow DOM",
         F + "tests/e2e/classroom.spec.ts", ["test_cp_nf_01_client_latency_from_recommendations_request_to_shadow_dom_render_under_200ms"])
    code("CP-NF-01_02_prueba_servidor", "CP-NF-01", "Servidor: 100 peticiones medidas con time.perf_counter()",
         B + "tests/test_cp_nf_01_latency.py", ["test_recommendation_delivery_latency_p95_under_200ms"])
    term("CP-NF-01_03_ejecucion", "CP-NF-01", "Ejecución (PyTest + Playwright)", pytest_log,
         [r"test_cp_nf_01.*(PASSED|FAILED)", r"^(Recomendaciones E2E|Ingesta E2E|Ranking Top-N)"])
    backend_lat = json.loads((reports / "latency_results.json").read_text(encoding="utf-8"))
    client_lat = json.loads((reports / "nf01_ui_latency.json").read_text(encoding="utf-8"))
    captures.append(("CP-NF-01_04_resultados", "CP-NF-01", "Latencias",
                     page("CP-NF-01", "Latencias medidas en este equipo (resultado real)", "latency_results.json + nf01_ui_latency.json",
                          latency_table(backend_lat, client_lat),
                          f"Entorno del servidor: {html.escape(json.dumps(backend_lat.get('_entorno', {}), ensure_ascii=False))}")))

    # CP-NF-02
    code("CP-NF-02_01_prueba_shadow_open", "CP-NF-02", "shadowRoot mode 'open' en un único host fijo",
         F + "tests/unit/shadow-isolation.test.tsx", ["test_shadow_root_is_open_and_hosted_in_a_single_fixed_element"])
    code("CP-NF-02_02_prueba_colision_clases", "CP-NF-02", "Mismas clases en página y widget: 0 colisiones",
         F + "tests/unit/shadow-isolation.test.tsx", ["test_same_class_names_do_not_collide_with_the_host_page"])
    code("CP-NF-02_03_prueba_css_hostil_navegador", "CP-NF-02", "Navegador real: CSS hostil con !important no altera el widget",
         F + "tests/e2e/classroom.spec.ts", ["test_hostile_page_css_cannot_restyle_widget_and_widget_cannot_restyle_page"])
    term("CP-NF-02_04_ejecucion", "CP-NF-02", "Ejecución Jest", jest_log, [r"shadow-isolation", r"√ test_"])

    # CP-UAT-01
    code("CP-UAT-01_01_calculo_sus", "CP-UAT-01", "Cálculo del puntaje SUS (ítems impares y pares)",
         B + "uat/sus_scoring.py", ["sus_score", "adjective_rating"])
    term("CP-UAT-01_02_ejecucion", "CP-UAT-01", "Ejecución PyTest (criterio > 80 pendiente de datos reales)", pytest_log,
         [r"test_cp_uat_01.*(PASSED|FAILED|SKIPPED)", r"^SKIPPED"])

    manifest = []
    for name, case, title, document in captures:
        (out / f"{name}.html").write_text(document, encoding="utf-8")
        manifest.append({"name": name, "case": case, "title": title, "html": str(out / f"{name}.html")})
    (out / "manifest.json").write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"{len(manifest)} páginas generadas en {out}")


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]))
