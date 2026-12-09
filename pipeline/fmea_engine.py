"""Reference FMEA engine (Python). Mirrors the JavaScript engine in index.html
so the browser result can be counter-checked offline.

Usage:  python pipeline/fmea_engine.py   ->  output/fmea_default.csv
"""
import csv, io, json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MONITORING = {"continuous_cm": "continuous_condition_monitoring", "periodic_cm": "periodic_condition_monitoring"}
RPN_HIGH, RPN_MED, SEV_HIGH = 200, 100, 9
FALLBACK_RULE = {"failure_class": "degraded", "mechanisms": "Unknown", "default_detection": "other_method",
                 "cm_detectable": "N", "hidden": "N", "task": "Check"}
COLUMNS = ["functional_location", "description", "plant_unit", "section_system", "class_code", "equipment_class",
           "equipment_type", "maintainable_item", "function", "fm_code", "failure_mode", "failure_class", "effect",
           "cause_mechanism", "mechanism_type", "current_control", "recommended_task", "recommended_action",
           "impact_hrs_effective", "S", "mtbf_hrs", "O", "D", "RPN", "priority"]


def rows(text):
    return [{k.strip(): (v or "").strip() for k, v in r.items()} for r in csv.DictReader(io.StringIO(text.strip()))]


def num(v):
    try:
        x = float(v)
        return x if x == x and abs(x) != float("inf") else None
    except (TypeError, ValueError):
        return None


def band(table, x, lo, hi):
    for r in table:
        if num(r[lo]) <= x < num(r[hi]):
            return int(num(r["score"]))
    scores = sorted(table, key=lambda r: num(r[lo]))
    return int(num((scores[0] if x < num(scores[0][lo]) else scores[-1])["score"]))


def fmt(x):
    return ("%.2f" % x).rstrip("0").rstrip(".")


def run(onto, inp):
    log, out = [], []
    classes = onto["classes"]
    sev, occ = rows(inp["severity"]), rows(inp["occurrence"])
    factor = {r["failure_class"]: num(r["factor"]) for r in rows(inp["severity_factor"])}
    det = {r["detection_method"]: int(num(r["score"])) for r in rows(inp["detection"])}
    rules = {r["fm_code"]: r for r in rows(inp["fm_rules"])}
    fm_by_key = onto["failure_modes"]
    for a in rows(inp["assets"]):
        fl = a.get("functional_location") or "(no FL)"
        key = (a.get("equipment_class") or "").lower()
        cls = next((c for c in classes.values() if key in (c["code"].lower(), c["label"].lower(),
                    c["rdl"].lower(), c["skos"].lower(), c["label"].lower().replace(" class", ""))), None)
        if not cls:
            log.append(["error", fl, f"Equipment class '{a.get('equipment_class')}' not found in Appendix A"]); continue
        tkey = (a.get("equipment_type") or "").lower()
        typ = next((t for t in cls["types"] if tkey and tkey in (t["code"].lower(), t["label"].lower())), None)
        if tkey and not typ:
            log.append(["warn", fl, f"Equipment type '{a.get('equipment_type')}' not found under {cls['label']}"])
        if typ:
            fm_keys = onto["allowed"].get(typ["rdl"], [])
        else:
            groups = sorted({t["rdl"] for t in cls["types"]} | {cls["rdl"]})
            fm_keys = []
            for g in groups:
                for k in onto["allowed"].get(g, []):
                    if k not in fm_keys: fm_keys.append(k)
        if not fm_keys:
            log.append(["gap", fl, f"No Appendix B failure-mode table for {cls['label']} ({cls['code']}) in supplied TTL"]); continue
        mtbf, imp = num(a.get("mtbf_hrs")), num(a.get("production_impact_hrs"))
        if mtbf is None or mtbf <= 0 or imp is None or imp < 0:
            log.append(["error", fl, "mtbf_hrs must be > 0 and production_impact_hrs ≥ 0"]); continue
        O = band(occ, mtbf, "min_mtbf_hrs", "max_mtbf_hrs")
        mon = MONITORING.get((a.get("monitoring") or "").lower())
        for k in fm_keys:
            fm = fm_by_key[k]
            rule = rules.get(fm["code"])
            if not rule:
                log.append(["warn", fl, f"No rule for {fm['code']} – fallback used"]); rule = FALLBACK_RULE
            f = factor.get(rule["failure_class"], 1.0)
            eff = imp * f
            S = band(sev, eff, "min_hrs", "max_hrs")
            dm = rule["default_detection"]
            D = det.get(dm, 10)
            if rule["cm_detectable"].upper() == "Y" and mon and det.get(mon, 99) < D:
                dm, D = mon, det[mon]
            rpn = S * O * D
            pr = "High" if rpn >= RPN_HIGH or S >= SEV_HIGH else "Medium" if rpn >= RPN_MED else "Low"
            mech = [onto["mechanisms"].get(m, {"label": m, "type": ""}) for m in rule["mechanisms"].split("|")]
            hidden = rule["hidden"].upper() == "Y"
            act = onto["activities"].get(rule["task"], {"label": rule["task"]})
            action = []
            if pr != "Low" and rule["cm_detectable"].upper() == "Y" and D > 4:
                action.append("Introduce condition monitoring")
            if pr != "Low" and hidden:
                action.append("Review functional test interval")
            if pr == "High" and S >= SEV_HIGH:
                action.append("Assess redundancy / spares")
            out.append({
                "functional_location": fl, "description": a.get("description", ""),
                "plant_unit": a.get("plant_unit", ""), "section_system": a.get("section_system", ""),
                "class_code": cls["code"], "equipment_class": cls["label"],
                "equipment_type": typ["label"] if typ else "",
                "maintainable_item": "Pending L8 TTL",
                "function": a.get("function") or f"Required function of {cls['label'].replace(' class', '')}",
                "fm_code": fm["code"], "failure_mode": fm["label"], "failure_class": rule["failure_class"],
                "effect": f"{rule['failure_class'].capitalize()} failure{' (hidden until demand)' if hidden else ''}; est. {fmt(eff)} h production impact",
                "cause_mechanism": ", ".join(m["label"] for m in mech),
                "mechanism_type": ", ".join(sorted({m["type"] for m in mech if m["type"]})),
                "current_control": onto["detection_methods"].get(dm, {"label": dm})["label"],
                "recommended_task": act["label"], "recommended_action": "; ".join(action),
                "impact_hrs_effective": fmt(eff), "S": S, "mtbf_hrs": fmt(mtbf), "O": O, "D": D, "RPN": rpn, "priority": pr})
    return out, log


def load_inputs():
    d = ROOT / "data"
    return {"assets": (d / "assets_erp.csv").read_text("utf-8"), "severity": (d / "severity_map.csv").read_text("utf-8"),
            "severity_factor": (d / "severity_factor.csv").read_text("utf-8"),
            "occurrence": (d / "occurrence_map.csv").read_text("utf-8"),
            "detection": (d / "detection_scale.csv").read_text("utf-8"), "fm_rules": (d / "fm_rule_map.csv").read_text("utf-8")}


if __name__ == "__main__":
    onto = json.loads((ROOT / "output" / "ontology.json").read_text("utf-8"))
    out, log = run(onto, load_inputs())
    with open(ROOT / "output" / "fmea_default.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=COLUMNS); w.writeheader(); w.writerows(out)
    print(f"{len(out)} FMEA rows; priorities:", {p: sum(r['priority'] == p for r in out) for p in ('High', 'Medium', 'Low')})
    for l in log: print(*l)
