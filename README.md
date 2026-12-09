# Generic FMEA Generator (ISO 14224)

Class-level FMEA from an ERP asset register, the ISO 14224 ontology (TTL) and editable S/O/D maps.
Hosted with Streamlit; the interactive flow page is `index.html`.

## Repository layout
```
genericfmea/
├─ app.py                      # Streamlit host (renders index.html + Python counter-check)
├─ index.html                  # Flow page, editors, password-gated run, JS engine (self-contained)
├─ requirements.txt
├─ ontology/                   # ISO 14224 TTL sources (read-only in the app)
│  ├─ iso14224_skos_AppendixA.ttl          L1–L9 levels, L6 classes, L7 types
│  ├─ i14224_appendixB.ttl                 FM codes, mechanisms, detection methods, activities
│  ├─ i14224_appendixB_allowed_failure_modes.ttl   class → allowed FM (Tables B.6–B.10)
│  ├─ i14224_skos_clause3.ttl              definitions
│  └─ i14224_failure_mode_validation_shapes.ttl    SHACL rules (re-implemented in code)
├─ data/                       # Default inputs (editable in Editor Mode)
│  ├─ assets_erp.csv  severity_map.csv  severity_factor.csv
│  ├─ occurrence_map.csv  detection_scale.csv  fm_rule_map.csv
├─ pipeline/
│  ├─ ttl_parser.py            # dependency-free Turtle reader
│  ├─ build_ontology.py        # TTL + CSV → output/ontology.json, injects into index.html
│  └─ fmea_engine.py           # Python mirror of the JS engine (counter-check)
└─ output/ ontology.json, fmea_default.csv
```

## Logic per asset row
1. `equipment_class` (L6 code/label) → Appendix A class → RDL class → allowed failure modes (Appendix B).
   `equipment_type` (L7) narrows the set (needed for Fire & gas: fire vs gas detector).
2. Each allowed FM → rule map → failure class, mechanisms (cause), default detection, task.
3. **S** = severity band of `production_impact_hrs × failure-class factor`.
4. **O** = occurrence band of `mtbf_hrs` (asset level).
5. **D** = detection score of the FM's default method; if the FM is CM-detectable and the asset has
   `continuous_cm`/`periodic_cm`, the better (lower) score is used.
6. RPN = S×O×D. High if RPN ≥ 200 or S ≥ 9; Medium if RPN ≥ 100.

## Run locally
```
pip install -r requirements.txt
python pipeline/build_ontology.py   # only after changing ontology/ or data/
python pipeline/fmea_engine.py      # optional counter-check → output/fmea_default.csv
streamlit run app.py
```

## Deploy (Streamlit Community Cloud)
Push this folder to `github.com/iqbalshafiq96/genericfmea` → share.streamlit.io → New app →
repo `iqbalshafiq96/genericfmea`, branch `main`, file `app.py` → Deploy.

## Notes
- No LLM is needed for the run. If you later add Gemini (e.g. classifying free-text ERP descriptions),
  keep the key in Streamlit **secrets**, never in `index.html`.
- The run password is checked in the browser against a SHA-256 hash. It is a deterrent, not security.
- Level 8 maintainable items are not in the supplied TTL; the column shows "Pending L8 TTL".
- 22 of 44 L6 classes have an Appendix B failure-mode table in the supplied TTL; other classes are logged as gaps.
- `fm_rule_map.csv` is a starter engineering rule set (not ISO text) – review before use.
