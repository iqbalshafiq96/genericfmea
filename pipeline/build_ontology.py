"""Compile the ISO 14224 TTL files into one JSON graph used by the FMEA engine.

Run:  python pipeline/build_ontology.py
 - reads  ontology/*.ttl and data/*.csv
 - writes output/ontology.json
 - injects ontology + default inputs into index.html (between marker tags)
"""
import csv, json, re, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).parent))
from ttl_parser import parse, Literal  # noqa: E402

RDF_TYPE = "http://www.w3.org/1999/02/22-rdf-syntax-ns#type"
RDFS = "http://www.w3.org/2000/01/rdf-schema#"
SKOS = "http://www.w3.org/2004/02/skos/core#"
SKOSNS = "https://iso14224.org/skos/"
RDL = "https://iso14224.org/ontology/i14224/rdl/"
CMNS = "https://www.omg.org/spec/Commons/AnnotationVocabulary#"
SH = "http://www.w3.org/ns/shacl#"

# Explicit alignment where the SKOS Appendix A name does not equal the RDL class name
# used in the allowed-failure-mode file (everything else = strip trailing "Class").
SKOS_TO_RDL = {"PressureVesselClass": "Vessel"}
# Level-7 types of Fire & gas detector split into the Table B.9 helper classes
FG_SPLIT = {"FireDetector": ["SmokeCombustionFireDetector", "HeatFireDetector", "FlameFireDetector",
                             "ManualPushbuttonFireDetector", "OtherFireDetector"],
            "GasDetector": ["HydrocarbonGasDetector", "ToxicGasDetector", "OtherGasDetector"]}


def local(iri):
    return re.split(r"[/#]", iri)[-1]


def load(name):
    triples, _ = parse((ROOT / "ontology" / name).read_text(encoding="utf-8"))
    idx = {}
    for s, p, o in triples:
        idx.setdefault(s, {}).setdefault(p, []).append(o)
    return triples, idx


def lit(node, pred, idx, default=""):
    vals = [v for v in idx.get(node, {}).get(pred, []) if isinstance(v, Literal)]
    en = [v for v in vals if v.lang in ("en", "")]
    return (en or vals)[0].value if (en or vals) else default


def build():
    _, A = load("iso14224_skos_AppendixA.ttl")
    _, B = load("i14224_appendixB.ttl")
    _, C3 = load("i14224_skos_clause3.ttl")
    allowed_t, _ = load("i14224_appendixB_allowed_failure_modes.ttl")
    shapes_t, SHI = load("i14224_failure_mode_validation_shapes.ttl")

    # ---- Taxonomy levels (Appendix A, Clause 8 Fig 3)
    levels = []
    for n, props in A.items():
        lv = lit(n, SKOSNS + "taxonomicLevelNumber", A)
        if lv and SKOSNS + "taxonomicClassificationLevel" not in props:
            levels.append({"level": int(lv.split()[-1]), "label": lit(n, SKOS + "prefLabel", A),
                           "definition": lit(n, SKOS + "definition", A)})
    levels.sort(key=lambda x: x["level"])

    # ---- Allowed failure modes (Appendix B Tables B.6-B.10)
    allowed = {}
    for s, p, o in allowed_t:
        if p == RDL + "hasAllowedFailureMode":
            allowed.setdefault(local(s), []).append(local(o))

    # ---- Level 6 classes & Level 7 types
    classes = {}
    for n, props in A.items():
        if lit(n, SKOSNS + "taxonomicLevelNumber", A) == "Level 6" and SKOSNS + "taxonomicClassificationLevel" in props:
            skos_local = local(n)
            rdl = SKOS_TO_RDL.get(skos_local, re.sub(r"Class$", "", skos_local))
            code = lit(n, SKOS + "notation", A)
            cat = local(props.get(SKOSNS + "hasEquipmentCategory", [""])[0])
            classes[code] = {"code": code, "skos": skos_local, "label": lit(n, SKOS + "prefLabel", A),
                             "category": cat, "rdl": rdl, "types": {}}
    by_skos = {c["skos"]: c for c in classes.values()}
    unresolved_types = []
    for n, props in A.items():
        if lit(n, SKOSNS + "taxonomicLevelNumber", A) == "Level 7" and SKOSNS + "taxonomicClassificationLevel" in props:
            parent = local(props.get(SKOS + "broader", [""])[0])
            cls = by_skos.get(parent)
            t = {"code": lit(n, SKOS + "notation", A), "skos": local(n), "label": lit(n, SKOS + "prefLabel", A)}
            if cls is None:  # e.g. broader points to a name not declared at Level 6
                alt = parent.replace("Class", "")
                cls = next((c for c in classes.values() if c["skos"].replace("Class", "") == alt), None)
            if cls is None:
                unresolved_types.append(t["skos"] + " -> " + parent)
                continue
            t["rdl"] = next((g for g, members in FG_SPLIT.items() if t["skos"] in members), cls["rdl"])
            cls["types"][t["code"]] = t
    for c in classes.values():
        c["types"] = sorted(c["types"].values(), key=lambda t: t["code"])
        c["has_fm_table"] = c["rdl"] in allowed or any(t["rdl"] in allowed for t in c["types"])

    # ---- Failure mode codes, mechanisms, detection methods, maintenance activities (Appendix B)
    fms, mechs, dets, acts, mech_types = {}, {}, {}, {}, {}
    for n, props in B.items():
        types = [local(t) for t in props.get(RDF_TYPE, []) if isinstance(t, str)]
        sub = [local(t) for t in props.get(RDFS + "subClassOf", []) if isinstance(t, str)]
        if "FailureModeCode" in types:
            fms[local(n)] = {"key": local(n), "code": lit(n, SKOS + "notation", B),
                             "label": lit(n, RDFS + "label", B).replace("_", " ")}
        elif "FailureDetectionMethod" in types:
            k = local(n).replace("failure_detected_by_", "")
            lab = lit(n, RDFS + "label", B).replace("failure detected by ", "")
            dets[k] = {"key": k, "label": lab[:1].upper() + lab[1:]}
        elif "FailureMechanismByType" in types:
            mech_types[local(n)] = lit(n, SKOS + "definition", B)
        elif "FailureMechanism" in sub:
            k = re.sub(r"FailureMechanism$", "", local(n))
            mt = props.get(RDL + "hasFailureMechanismByType", [""])[0]
            mechs[k] = {"key": k, "label": lit(n, RDFS + "label", B).replace(" failure mechanism", ""),
                        "type_key": local(mt) if mt else ""}
        elif "MaintenanceActivity" in sub:
            acts[local(n)] = {"key": local(n), "label": lit(n, RDFS + "label", B),
                              "note": lit(n, CMNS + "explanatoryNote", B),
                              "usage": lit(n, CMNS + "usageNote", B)}
    for m in mechs.values():
        m["type"] = mech_types.get(m["type_key"], "")

    # ---- Clause 3 definitions used by the FMEA columns
    want = ["FailureMode", "FailureCause", "FailureMechanism", "FailureImpact", "DetectionMethod",
            "CriticalFailure", "DegradedFailure", "IncipientFailure", "HiddenFailure", "MaintainableItem",
            "EquipmentClass", "EquipmentType", "TagNumber", "RequiredFunction", "MeanTimeToFailure",
            "Downtime", "SubUnit"]
    terms = {k: {"label": lit(SKOSNS + k, SKOS + "prefLabel", C3), "definition": lit(SKOSNS + k, SKOS + "definition", C3)}
             for k in want if SKOSNS + k in C3}

    # ---- SHACL shapes (messages only; the engine implements the same rule in code)
    shapes = [{"name": local(s), "label": lit(s, RDFS + "label", SHI)}
              for s, p, o in shapes_t if p == RDF_TYPE and o == SH + "NodeShape"]
    msgs = [o.value for s, p, o in shapes_t if p == SH + "message"]
    for sh, m in zip(shapes, msgs):
        sh["message"] = m

    onto = {"levels": levels, "classes": classes, "allowed": allowed, "failure_modes": fms,
            "mechanisms": mechs, "detection_methods": dets, "activities": acts, "terms": terms,
            "shapes": shapes, "unresolved_types": unresolved_types,
            "sources": sorted(p.name for p in (ROOT / "ontology").glob("*.ttl"))}
    return onto


def read_csv_text(name):
    return (ROOT / "data" / name).read_text(encoding="utf-8").strip() + "\n"


def check(onto):
    """Counter-checks between the rule map and the ontology."""
    issues = []
    codes = {f["code"] for f in onto["failure_modes"].values()}
    rules = list(csv.DictReader(open(ROOT / "data" / "fm_rule_map.csv", encoding="utf-8")))
    rcodes = {r["fm_code"] for r in rules}
    if codes - rcodes: issues.append(f"FM codes without rule: {sorted(codes - rcodes)}")
    if rcodes - codes: issues.append(f"Rule codes not in TTL: {sorted(rcodes - codes)}")
    for r in rules:
        for m in r["mechanisms"].split("|"):
            if m not in onto["mechanisms"]: issues.append(f"{r['fm_code']}: unknown mechanism {m}")
        if r["default_detection"] not in onto["detection_methods"]:
            issues.append(f"{r['fm_code']}: unknown detection {r['default_detection']}")
        if r["task"] not in onto["activities"]:
            issues.append(f"{r['fm_code']}: unknown activity {r['task']}")
    det = {r["detection_method"] for r in csv.DictReader(open(ROOT / "data" / "detection_scale.csv", encoding="utf-8"))}
    if det != set(onto["detection_methods"]):
        issues.append(f"Detection scale mismatch: {sorted(det ^ set(onto['detection_methods']))}")
    for cls, fl in onto["allowed"].items():
        for k in fl:
            if k not in onto["failure_modes"]: issues.append(f"{cls}: allowed FM {k} not defined")
    return issues


def inject(onto):
    html_path = ROOT / "index.html"
    html = html_path.read_text(encoding="utf-8")
    payload = {"ontology": onto, "defaults": {
        "assets": read_csv_text("assets_erp.csv"), "severity": read_csv_text("severity_map.csv"),
        "severity_factor": read_csv_text("severity_factor.csv"), "occurrence": read_csv_text("occurrence_map.csv"),
        "detection": read_csv_text("detection_scale.csv"), "fm_rules": read_csv_text("fm_rule_map.csv")}}
    blob = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    new, n = re.subn(r'(<script id="fmea-data" type="application/json">)(.*?)(</script>)',
                     lambda m: m.group(1) + blob + m.group(3), html, flags=re.S)
    if n != 1:
        raise SystemExit("Marker <script id=\"fmea-data\"> not found in index.html")
    html_path.write_text(new, encoding="utf-8")


if __name__ == "__main__":
    onto = build()
    (ROOT / "output").mkdir(exist_ok=True)
    (ROOT / "output" / "ontology.json").write_text(json.dumps(onto, indent=1, ensure_ascii=False), encoding="utf-8")
    problems = check(onto)
    print(f"levels={len(onto['levels'])} classes={len(onto['classes'])} "
          f"with_FM_table={sum(c['has_fm_table'] for c in onto['classes'].values())} "
          f"FM codes={len(onto['failure_modes'])} mechanisms={len(onto['mechanisms'])} "
          f"detection={len(onto['detection_methods'])} activities={len(onto['activities'])}")
    print("unresolved L7 types:", onto["unresolved_types"])
    print("counter-check:", "OK" if not problems else problems)
    if "--no-inject" not in sys.argv:
        inject(onto)
        print("index.html updated")
