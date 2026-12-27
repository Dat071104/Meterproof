# L0.4 — Cross-Product Source Ownership and Enforced Import Boundary

**Status:** IN_PROGRESS — scaffold and boundary guard evidence complete; advisor review and LG0 owner signoff pending
**Milestone / Gate:** L0 / LG0

## Scope and current scaffold

L0.4 establishes the package ownership boundary between `products/lite/**` and Core packages before any Lite
CLI/engine implementation begins. Created scaffold files:

- `products/lite/__init__.py` — exports `LITE_PACKAGE_VERSION = "0.1.0-dev"`,
  `LITE_REPORT_SCHEMA_ID = "meterproof.lite_audit_report.v1"`, and
  `GUARANTEE_TIER = "LITE_LOCAL_EXPORT_ONLY"`.
- `products/lite/boundary.py` — typed boundary constants, schema loader, AST import scanner, and verifier:
  - `ALLOWED_SHARED_PREFIXES = ("contracts", "contracts.jsonschema")`
  - `FORBIDDEN_IMPORT_PREFIXES = ("independent_oracle", "pipelines", "services", "core.comparator", "core.replay", "core.publication", "products.atlas")`
  - `CORE_PACKAGES = ("core", "services", "pipelines", "independent_oracle")`
  - `load_lite_report_schema()` loads `contracts/jsonschema/lite_audit_report.v1.schema.json`
  - `scan_python_imports(path)` AST inspector returning imported module names
  - `check_lite_import_boundaries(repo_root)` returning structured `BoundaryViolation` dictionaries
- `products/lite/ARCHITECTURE_BOUNDARY.md` — preserved module boundary marker (status line updated to L0
  spec + scaffold; CLI/engine remains planned for L1–L3).

## Allowed shared contracts and dependencies

| Allowed for `products/lite/**` | How it is consumed | Restrictions |
|---|---|---|
| Shared wire schemas in `contracts/jsonschema/` | Loaded as JSON data/schema with stdlib `json` and path resolution; `lite_audit_report.v1.schema.json` is the report contract; future adapters reuse declared shared contract concepts. | Data/schema loading only; no import of Core executable reducers or pipeline code. |
| Python standard library | `json`, `csv`, `decimal`, `datetime`, `pathlib`, `html`, `sqlite3`, `ast`, etc. | No network or subprocess calls in default audit path. |
| Explicit Lite dependencies (per ADR-009) | DuckDB primary embedded local engine with stdlib SQLite fallback, pinned in packaging (`uvx`/PyPI) for L1–L3. | No hidden dependency on Core services, oracle, Kafka/Flink, or Docker. |
| Future Lite-internal modules | Submodules under `products/lite/**` and local tests. | Must still avoid all forbidden prefixes below. |

## Forbidden imports

### From `products/lite/**`

`products/lite/**` is forbidden from importing any of these prefixes (exact module or submodule):

- `independent_oracle` (test-only reference reducer/oracle; never production Lite calculation)
- `pipelines` (dbt/Debezium/Flink production transformations)
- `services` (Core ingestion/durable worker/verification/publication services)
- `core.comparator` (Core comparison/diff execution)
- `core.replay` (Core replay orchestration)
- `core.publication` (Core report versions/CAS pointer writer)
- `products.atlas` (read-only Atlas product; must not couple Lite to Atlas)

### From Core packages

`core/**`, `services/**`, `pipelines/**`, and `independent_oracle/**` MUST have zero imports from
`products.lite` or `products.atlas` (including submodules such as `products.lite.boundary`).

## Dependency direction

```text
                    contracts/jsonschema/lite_audit_report.v1.schema.json
                                      ^  (read-only JSON data load)
                                      |
products/lite/__init__.py, products/lite/boundary.py (stdlib only)
     |
     |  X  forbidden -> independent_oracle, pipelines, services,
     |                 core.comparator, core.replay, core.publication, products.atlas
     v
   (no dependency on Core runtime packages)

core/**, services/**, pipelines/**, independent_oracle/**
     |
     |  X  forbidden -> products.lite, products.atlas
     v
   Core remains runnable with Lite/Atlas absent
```

Direction rule: contracts are shared downward as data/versioned schema; Core never imports products; Lite never
imports Core production reducers/oracle/services or Atlas. Future shared *human-readable policy* or schema
files remain data, not an executable shared reducer.

## Enforcement and verification

- `check_lite_import_boundaries(repo_root)` scans all Python files under `products/lite/**` for
  `LITE_FORBIDDEN_IMPORT` violations and all Python files under `core/**`, `services/**`, `pipelines/**`,
  and `independent_oracle/**` for `CORE_FORBIDDEN_PRODUCT_IMPORT` violations. Each violation is structured
  with `path`, `line`, `module`, `rule`, and `message`.
- `tests/unit/test_lite_package_boundaries.py` asserts:
  - current repository scan returns `[]`;
  - synthetic Lite modules importing `independent_oracle`, `services.publication.cas`, `pipelines.dbt`,
    `core.comparator`, `core.replay`, `core.publication`, or `products.atlas` fail closed;
  - synthetic Core modules (`core`, `services`, `pipelines`, `independent_oracle`) importing
    `products.lite` or `products.atlas` fail closed;
  - `load_lite_report_schema()` returns a schema passing `Draft202012Validator.check_schema`.
- Lite cannot modify Core report state: boundary scaffold has no Core imports and no Core write path; L1–L3
  are forbidden from adding `core.publication`/`services` imports and must keep the Core packages clean.
- Core remains runnable without Lite: Core packages contain zero imports from `products.lite` and
  `products.atlas`, verified by the same scanner and negative controls.

## Package and schema version contract

| Identifier | Current value | Versioning rule |
|---|---|---|
| `LITE_PACKAGE_VERSION` | `0.1.0-dev` | SemVer for the Lite package; `-dev` is pre-release for L0/L1 work; breaking package API changes require major version, additive changes minor, fixes patch. |
| `LITE_REPORT_SCHEMA_ID` | `meterproof.lite_audit_report.v1` | Report schema version is pinned in the JSON `schema_version`; breaking shape changes require a new version file/ID (`v2`) and changelog entry, never silent mutation of `v1`. |
| `GUARANTEE_TIER` | `LITE_LOCAL_EXPORT_ONLY` | Constant tier label for every Lite report; changing guarantee tier requires ADR + Core non-interference/Security review. |
| `lite_audit_report.v1.schema.json` | Draft 2020-12 additive schema | Additive fields need compatibility review/changelog; frozen Core v1 schemas (`source_receipt`, `replay_manifest`, `verification_decision`, `published_read_report`) are untouched. |

## Limitations

- The boundary check is static AST inspection for Python imports; it does not execute dynamic/reflective
  loading, subprocess use, or non-Python file references (those remain code review / later security tests).
- Packages with no Python files today (for example `pipelines/**` dbt/Flink sources) are still in scope for
  future `.py` files under our scanner, but non-Python pipeline code is governed by separate Core review.
- This scaffold provides no CLI, audit engine, or report emit behavior; those are L1–L3 deliverables.
