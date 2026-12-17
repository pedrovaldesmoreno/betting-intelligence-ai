"""Verificador de coherencia del proyecto (solo biblioteca estándar).

Comprueba que agentes, Skills, esquemas, configuración y ejemplos son coherentes entre
sí y con la documentación vigente de Claude Code. Sale con código 1 si hay errores.

Uso: python tools/check_project.py [--quiet]
"""

from __future__ import annotations

import json
import math
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
SKILLS_DIR = ROOT / ".claude" / "skills"
AGENTS_DIR = ROOT / ".claude" / "agents"
SCHEMAS_DIR = ROOT / "schemas"
CONFIG_DIR = ROOT / "config"
EXAMPLES_DIR = ROOT / "examples" / "synthetic"

# Límites de la documentación oficial (code.claude.com/docs/en/skills, consultada 2026-12-17)
MAX_SKILL_LINES = 500
MAX_DESCRIPTION_CHARS = 1536
KNOWN_SKILL_FIELDS = {
    "name", "description", "when_to_use", "argument-hint", "arguments",
    "disable-model-invocation", "user-invocable", "allowed-tools", "disallowed-tools",
    "model", "effort", "context", "agent", "background", "hooks", "paths", "shell",
    "metadata", "license", "compatibility",
}
KNOWN_AGENT_FIELDS = {
    "name", "description", "tools", "disallowedTools", "model", "permissionMode",
    "skills", "hooks", "mcpServers", "memory", "maxTurns", "autoCompactWindow",
    "background", "omitClaudeMd", "effort", "isolation", "color", "initialPrompt",
    "experimental",
}
KNOWN_TOOLS = {
    "Read", "Write", "Edit", "Grep", "Glob", "Bash", "WebSearch", "WebFetch", "Agent",
    "Skill", "NotebookEdit", "TaskCreate", "TaskGet", "TaskList", "TaskUpdate",
}
AGENT_MODELS = {"sonnet", "opus", "haiku", "fable", "inherit"}
FORBIDDEN_PHRASES = ("apuesta segura", "garantizad", "ganancia segura", "fija segura", "sin riesgo")
NEGATION_RE = re.compile(r"\b(nunca|no|prohibid[oa]s?|sin|ni)\b")
NAME_RE = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")
LINK_RE = re.compile(r"\[[^\]]*\]\(([^)\s]+)\)")


@dataclass
class Report:
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    checks: int = 0

    def check(self, ok: bool, msg: str) -> None:
        self.checks += 1
        if not ok:
            self.errors.append(msg)

    def warn(self, msg: str) -> None:
        self.warnings.append(msg)


# --------------------------------------------------------------------------- frontmatter

def _scalar(raw: str) -> Any:
    raw = raw.strip()
    if raw.startswith(("'", '"')) and raw.endswith(raw[0]) and len(raw) >= 2:
        return raw[1:-1]
    if raw in {"true", "false"}:
        return raw == "true"
    if re.fullmatch(r"-?\d+", raw):
        return int(raw)
    return raw


def parse_frontmatter(text: str) -> tuple[dict[str, Any], str]:
    """Parser mínimo de YAML para frontmatter: escalares y listas `- item`."""
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        raise ValueError("el frontmatter debe empezar en la primera línea con '---'")
    try:
        end = next(i for i in range(1, len(lines)) if lines[i].strip() == "---")
    except StopIteration as exc:
        raise ValueError("frontmatter sin cierre '---'") from exc
    data: dict[str, Any] = {}
    current: str | None = None
    for ln in lines[1:end]:
        if not ln.strip() or ln.lstrip().startswith("#"):
            continue
        if ln.startswith((" ", "\t")) and ln.strip().startswith("- ") and current:
            if not isinstance(data[current], list):
                data[current] = []
            data[current].append(_scalar(ln.strip()[2:]))
            continue
        if ":" not in ln:
            raise ValueError(f"línea de frontmatter no válida: {ln!r}")
        key, _, value = ln.partition(":")
        key = key.strip()
        current = key
        data[key] = _scalar(value) if value.strip() else []
    return data, "\n".join(lines[end + 1:])


def _check_links(rep: Report, md_file: Path, body: str) -> None:
    for target in LINK_RE.findall(body):
        if re.match(r"^[a-z]+://", target) or target.startswith("#") or "$" in target:
            continue
        path = (md_file.parent / target.split("#")[0]).resolve()
        rep.check(path.exists(), f"{md_file.relative_to(ROOT)}: enlace roto -> {target}")


# --------------------------------------------------------------------------- skills / agents

def check_skills(rep: Report) -> dict[str, dict[str, Any]]:
    skills: dict[str, dict[str, Any]] = {}
    dirs = sorted(p for p in SKILLS_DIR.iterdir() if p.is_dir())
    rep.check(bool(dirs), "no hay Skills en .claude/skills/")
    for d in dirs:
        f = d / "SKILL.md"
        rep.check(f.exists(), f"{d.name}: falta SKILL.md")
        if not f.exists():
            continue
        text = f.read_text(encoding="utf-8")
        try:
            fm, body = parse_frontmatter(text)
        except ValueError as exc:
            rep.check(False, f"{d.name}/SKILL.md: {exc}")
            continue
        skills[d.name] = fm
        unknown = set(fm) - KNOWN_SKILL_FIELDS
        rep.check(not unknown, f"{d.name}: campos desconocidos {sorted(unknown)}")
        rep.check(fm.get("name") == d.name, f"{d.name}: 'name' debe coincidir con la carpeta")
        rep.check(bool(NAME_RE.match(d.name)), f"{d.name}: nombre no es kebab-case")
        desc = str(fm.get("description", ""))
        rep.check(len(desc) >= 40, f"{d.name}: descripción ausente o demasiado corta")
        total = len(desc) + len(str(fm.get("when_to_use", "")))
        rep.check(total <= MAX_DESCRIPTION_CHARS, f"{d.name}: descripción+when_to_use {total} > {MAX_DESCRIPTION_CHARS}")
        n_lines = text.count("\n") + 1
        rep.check(n_lines < MAX_SKILL_LINES, f"{d.name}: SKILL.md tiene {n_lines} líneas (máx {MAX_SKILL_LINES})")
        rep.check("Comprobaciones de calidad" in body, f"{d.name}: falta sección 'Comprobaciones de calidad'")
        _check_links(rep, f, body)
        for extra in d.rglob("*.md"):
            if extra.name != "SKILL.md":
                _check_links(rep, extra, extra.read_text(encoding="utf-8"))
        for line in text.lower().splitlines():
            for phrase in FORBIDDEN_PHRASES:
                # Se permite citar la expresión solo en una línea que la prohíbe.
                if phrase in line and not NEGATION_RE.search(line):
                    rep.warn(f"{d.name}: expresión '{phrase}' fuera de una prohibición: {line.strip()[:80]}")
    return skills


def check_agents(rep: Report, skills: dict[str, dict[str, Any]]) -> None:
    files = sorted(AGENTS_DIR.glob("*.md"))
    rep.check(bool(files), "no hay subagentes en .claude/agents/")
    names: set[str] = set()
    for f in files:
        try:
            fm, body = parse_frontmatter(f.read_text(encoding="utf-8"))
        except ValueError as exc:
            rep.check(False, f"{f.name}: {exc}")
            continue
        name = str(fm.get("name", ""))
        rep.check(bool(name) and ":" not in name, f"{f.name}: 'name' obligatorio y sin ':'")
        rep.check(name not in names, f"{f.name}: nombre de subagente duplicado {name}")
        names.add(name)
        rep.check(len(str(fm.get("description", ""))) >= 40, f"{f.name}: descripción ausente o corta")
        unknown = set(fm) - KNOWN_AGENT_FIELDS
        rep.check(not unknown, f"{f.name}: campos desconocidos {sorted(unknown)}")
        if "model" in fm:
            rep.check(fm["model"] in AGENT_MODELS or str(fm["model"]).startswith("claude-"),
                      f"{f.name}: modelo no válido {fm['model']!r}")
        for key in ("tools", "disallowedTools"):
            raw = fm.get(key, [])
            tools = raw if isinstance(raw, list) else [t.strip() for t in str(raw).split(",") if t.strip()]
            for t in tools:
                rep.check(t.split("(")[0] in KNOWN_TOOLS, f"{f.name}: herramienta desconocida en {key}: {t}")
            if key == "tools":
                rep.check("Agent" not in tools, f"{f.name}: los subagentes no deben lanzar otros subagentes")
        for s in fm.get("skills", []) or []:
            rep.check(s in skills, f"{f.name}: Skill precargada inexistente: {s}")
            if s in skills:
                rep.check(skills[s].get("disable-model-invocation") is not True,
                          f"{f.name}: no se puede precargar {s} (disable-model-invocation)")
        rep.check(len(body.strip()) > 200, f"{f.name}: prompt del subagente vacío o mínimo")


# --------------------------------------------------------------------------- JSON Schema (subconjunto)

_TYPES = {
    "object": dict, "array": list, "string": str, "boolean": bool,
    "integer": int, "number": (int, float), "null": type(None),
}


def _type_ok(value: Any, t: str) -> bool:
    if t in {"integer", "number"} and isinstance(value, bool):
        return False
    return isinstance(value, _TYPES[t])


def validate(instance: Any, schema: dict[str, Any], path: str = "$") -> list[str]:
    """Validador del subconjunto de JSON Schema usado en schemas/ (sin dependencias)."""
    if "$ref" in schema:
        ref = json.loads((SCHEMAS_DIR / schema["$ref"]).read_text(encoding="utf-8"))
        return validate(instance, ref, path)
    errs: list[str] = []
    t = schema.get("type")
    if t is not None:
        types = t if isinstance(t, list) else [t]
        if not any(_type_ok(instance, x) for x in types):
            return [f"{path}: tipo {type(instance).__name__}, se esperaba {types}"]
    if "enum" in schema and instance not in schema["enum"]:
        errs.append(f"{path}: {instance!r} no está en {schema['enum']}")
    if isinstance(instance, (int, float)) and not isinstance(instance, bool):
        if "minimum" in schema and instance < schema["minimum"]:
            errs.append(f"{path}: {instance} < {schema['minimum']}")
        if "maximum" in schema and instance > schema["maximum"]:
            errs.append(f"{path}: {instance} > {schema['maximum']}")
        if "exclusiveMinimum" in schema and instance <= schema["exclusiveMinimum"]:
            errs.append(f"{path}: {instance} <= {schema['exclusiveMinimum']}")
    if isinstance(instance, dict):
        for req in schema.get("required", []):
            if req not in instance:
                errs.append(f"{path}: falta '{req}'")
        props = schema.get("properties", {})
        if schema.get("additionalProperties") is False:
            for k in instance:
                if k not in props:
                    errs.append(f"{path}: propiedad no permitida '{k}'")
        for k, v in instance.items():
            if k in props:
                errs.extend(validate(v, props[k], f"{path}.{k}"))
    if isinstance(instance, list):
        if "minItems" in schema and len(instance) < schema["minItems"]:
            errs.append(f"{path}: menos de {schema['minItems']} elementos")
        if "maxItems" in schema and len(instance) > schema["maxItems"]:
            errs.append(f"{path}: más de {schema['maxItems']} elementos")
        if schema.get("uniqueItems") and len({json.dumps(x, sort_keys=True) for x in instance}) != len(instance):
            errs.append(f"{path}: elementos duplicados")
        if "items" in schema:
            for i, v in enumerate(instance):
                errs.extend(validate(v, schema["items"], f"{path}[{i}]"))
    return errs


def load_schema(name: str) -> dict[str, Any]:
    return json.loads((SCHEMAS_DIR / f"{name}.schema.json").read_text(encoding="utf-8"))


def check_schemas(rep: Report) -> None:
    files = sorted(SCHEMAS_DIR.glob("*.schema.json"))
    rep.check(len(files) >= 4, "faltan esquemas en schemas/")
    for f in files:
        try:
            s = json.loads(f.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            rep.check(False, f"{f.name}: JSON no válido ({exc})")
            continue
        rep.check(s.get("$id") == f.name, f"{f.name}: $id debe ser el nombre del fichero")
        rep.check("data_origin" in json.dumps(s) or f.name == "combination.schema.json",
                  f"{f.name}: debe incluir data_origin")
    sel = load_schema("selection")
    expected = {
        "event_id", "sport", "competition", "match", "kickoff", "market", "pick", "odds",
        "odds_source", "odds_retrieved_at", "implied_prob", "model_prob", "model_prob_low",
        "model_prob_high", "edge", "justification", "risks",
    }
    missing = expected - set(sel["required"])
    rep.check(not missing, f"selection.schema.json: campos mínimos del encargo no obligatorios: {sorted(missing)}")


# --------------------------------------------------------------------------- config

STRICTER_IS_HIGHER = ["min_leg_model_prob", "min_leg_edge_low", "min_joint_prob",
                      "min_combo_ev_low", "min_ev_if_probs_minus_2pts"]
STRICTER_IS_LOWER = ["max_leg_prob_width", "max_legs", "max_legs_per_match", "max_odds_age_minutes"]


def check_config(rep: Report) -> tuple[dict[str, Any], dict[str, Any]]:
    risk = json.loads((CONFIG_DIR / "risk_profiles.json").read_text(encoding="utf-8"))
    markets = json.loads((CONFIG_DIR / "markets.json").read_text(encoding="utf-8"))
    profiles, bounds = risk["profiles"], risk["custom_bounds"]
    rep.check(set(profiles) == {"conservative", "moderate", "high"}, "risk_profiles: perfiles esperados")
    keys = set(bounds)
    for name, prof in profiles.items():
        rep.check(set(prof) == keys, f"risk_profiles.{name}: claves distintas de custom_bounds")
        for k, v in prof.items():
            lo, hi = bounds.get(k, (-math.inf, math.inf))
            rep.check(lo <= v <= hi, f"risk_profiles.{name}.{k}={v} fuera de [{lo}, {hi}]")
        rep.check(prof["min_combo_ev"] > 0, f"risk_profiles.{name}: min_combo_ev debe ser > 0")
        rep.check(prof["max_legs"] >= 2, f"risk_profiles.{name}: max_legs < 2")
    order = ["conservative", "moderate", "high"]
    for a, b in zip(order, order[1:]):
        for k in STRICTER_IS_HIGHER:
            rep.check(profiles[a][k] >= profiles[b][k], f"risk_profiles: {a}.{k} debería ser ≥ {b}.{k}")
        for k in STRICTER_IS_LOWER:
            rep.check(profiles[a][k] <= profiles[b][k], f"risk_profiles: {a}.{k} debería ser ≤ {b}.{k}")
        rep.check(profiles[a]["stake_pct_bankroll"] >= profiles[b]["stake_pct_bankroll"],
                  f"risk_profiles: más riesgo no debe implicar más stake ({a} vs {b})")
    football = markets["sports"]["football"]["markets"]
    for key, m in football.items():
        if m["mvp_status"] == "enabled":
            rep.check(m["model"] != "none_yet", f"markets.{key}: habilitado sin modelo")
        rep.check(m["same_match_bet365"] in {"unknown", "allowed", "not_allowed"},
                  f"markets.{key}: same_match_bet365 no válido")
    return risk, markets


# --------------------------------------------------------------------------- ejemplos

def check_examples(rep: Report, risk: dict[str, Any], markets: dict[str, Any]) -> None:
    req_path, rep_path = EXAMPLES_DIR / "request.json", EXAMPLES_DIR / "report.json"
    rep.check(req_path.exists() and rep_path.exists(), "faltan ejemplos sintéticos")
    if not rep_path.exists():
        return
    request = json.loads(req_path.read_text(encoding="utf-8"))
    report = json.loads(rep_path.read_text(encoding="utf-8"))
    for e in validate(request, load_schema("analysis_request")):
        rep.check(False, f"examples/request.json: {e}")
    for e in validate(report, load_schema("analysis_report")):
        rep.check(False, f"examples/report.json: {e}")
    rep.check(report["data_origin"] == "synthetic", "el ejemplo debe estar marcado synthetic")
    rep.check(all(s["data_origin"] == "synthetic" for s in report["selections"]),
              "selecciones del ejemplo deben ser synthetic")
    rep.check(report["candidates"] or report["empty_reason"], "informe vacío sin empty_reason")
    football = markets["sports"]["football"]["markets"]
    tol = 1e-6
    sels = {s["selection_id"]: s for s in report["selections"]}
    for s in sels.values():
        sid = s["selection_id"]
        rep.check(s["market"] in football, f"{sid}: mercado desconocido {s['market']}")
        rep.check(s["market"] in report["request"]["markets_allowed"], f"{sid}: mercado no permitido")
        rep.check(abs(s["implied_prob"] - 1 / s["odds"]) < tol, f"{sid}: implied_prob ≠ 1/odds")
        rep.check(abs(s["edge"] - (s["model_prob"] * s["odds"] - 1)) < tol, f"{sid}: edge incoherente")
        rep.check(abs(s["edge_low"] - (s["model_prob_low"] * s["odds"] - 1)) < tol, f"{sid}: edge_low incoherente")
        rep.check(s["model_prob_low"] <= s["model_prob"] <= s["model_prob_high"], f"{sid}: intervalo incoherente")
    req = report["request"]
    profile = risk["profiles"][req["risk_profile"]] if req["risk_profile"] != "custom" else req["custom_risk"]
    for c in report["candidates"]:
        cid = c["combination_id"]
        legs = [sels[i] for i in c["selection_ids"]]
        events = [s["event_id"] for s in legs]
        same_match = len(set(events)) < len(events)
        if same_match:
            rep.check(c["joint_prob_method"] != "product_independent", f"{cid}: mismo partido tratado como independiente")
            rep.check(c["total_odds_method"] != "product_independent_matches", f"{cid}: cuota de mismo partido multiplicada")
        else:
            rep.check(abs(c["total_odds"] - math.prod(s["odds"] for s in legs)) < tol, f"{cid}: total_odds incoherente")
            rep.check(abs(c["joint_prob"] - math.prod(s["model_prob"] for s in legs)) < tol, f"{cid}: joint_prob incoherente")
        rep.check(c["n_matches"] == len(set(events)), f"{cid}: n_matches incoherente")
        rep.check(abs(c["fail_prob"] - (1 - c["joint_prob"])) < tol, f"{cid}: fail_prob incoherente")
        rep.check(abs(c["expected_value"] - (c["joint_prob"] * c["total_odds"] - 1)) < tol, f"{cid}: EV incoherente")
        rep.check(len(legs) == req["n_selections"], f"{cid}: nº de selecciones distinto del pedido")
        rep.check(req["odds"]["min"] <= c["total_odds"] <= req["odds"]["max"], f"{cid}: cuota total fuera de rango")
        if c["passes_profile"]:
            rep.check(not c.get("rejection_reasons"), f"{cid}: aprobada con motivos de rechazo")
            rep.check(c["expected_value"] >= profile["min_combo_ev"], f"{cid}: aprobada con EV bajo el mínimo")
            rep.check(c["joint_prob"] >= profile["min_joint_prob"], f"{cid}: aprobada con prob. conjunta baja")
        else:
            rep.check(bool(c.get("rejection_reasons")), f"{cid}: rechazada sin motivo")


# --------------------------------------------------------------------------- CLAUDE.md

def check_claude_md(rep: Report) -> None:
    f = ROOT / "CLAUDE.md"
    rep.check(f.exists(), "falta CLAUDE.md")
    if not f.exists():
        return
    for token in re.findall(r"`([^`\s]+)`", f.read_text(encoding="utf-8")):
        if "<" in token or "*" in token or not re.match(r"^(docs|schemas|config|examples|src|tools|tests)/", token):
            continue
        rep.check((ROOT / token.split("§")[0].rstrip("/")).exists(), f"CLAUDE.md: ruta inexistente {token}")


def run() -> Report:
    rep = Report()
    skills = check_skills(rep)
    check_agents(rep, skills)
    check_schemas(rep)
    risk, markets = check_config(rep)
    check_examples(rep, risk, markets)
    check_claude_md(rep)
    return rep


def main() -> int:
    rep = run()
    quiet = "--quiet" in sys.argv
    for w in rep.warnings:
        print(f"AVISO  {w}")
    for e in rep.errors:
        print(f"ERROR  {e}")
    if not quiet or rep.errors:
        print(f"\n{rep.checks} comprobaciones · {len(rep.errors)} errores · {len(rep.warnings)} avisos")
    return 1 if rep.errors else 0


if __name__ == "__main__":
    sys.exit(main())
