# Commerce Analytics Cube

A reproducible portfolio project that turns two coursework datasets into:

- a clean DuckDB sales star schema and dated inventory snapshot fact;
- a correct Bottom-Up Cube (BUC) with count-based iceberg support;
- a genuinely bounded-memory, disk-backed cube implementation;
- a safe vectorized optimization proven to return identical cells;
- 20-run benchmarks on a 100,000-row workload; and
- AOI-inspired **generalized recurring profiles**, deliberately not overstated as association rules or a full concept-hierarchy AOI engine.

## Verified results

| Check | Result |
|---|---:|
| Sales fact grain | 4,722 order lines |
| Inventory snapshot grain | 939 product-store rows |
| Continuous date dimension | 1,093 days; 0 gaps |
| Source campaign rows | 10,000 |
| Support-qualified 3D cube cells | 100/100 |
| Concrete satisfaction values present | 1, 2, 3, 4 |
| Duplicate cube coordinates | 0 |
| In-memory, vectorized and external outputs | Identical |
| Benchmark workload | 100,000 rows; 20 timed runs/engine |
| In-memory BUC median (IQR) | 0.1755 s (0.0213 s) |
| Vectorized median (IQR) | 0.1282 s (0.0143 s) |
| Median speedup | 1.37x |

These timings describe the included run on one machine; rerun the benchmark before quoting results for another environment. The vectorized method is accepted as an optimization only after an equality gate confirms identical coordinates, counts, sums and averages.

## Architecture

```mermaid
flowchart LR
    P1["BikeStores CSVs"] --> STG["DuckDB staging tables"]
    STG --> ETL["Validated dimensional ETL"]
    ETL --> DW["Sales star schema"]
    DW --> OLAP["SQL / OLAP analysis"]

    P2["Campaign CSV"] --> BUC["In-memory BUC"]
    P2 --> VEC["Vectorized subset aggregation"]
    P2 --> EXT["Streaming CSV reader"]
    EXT --> SQLI["SQLite aggregate state"]
    SQLI --> CUBE["Bounded-memory cube CSV"]
    BUC --> EQ["Exact-output equality gate"]
    VEC --> EQ
    CUBE --> EQ
    P2 --> PROF["Quantile generalization"]
    PROF --> RP["Recurring profiles + support + lift"]
    EQ --> BENCH["20-run median / IQR benchmark"]
```

## Star schema

`fact_sales` has one row per order item and carries direct keys to every analysis dimension. Brand and category are flattened into `dim_product`. Inventory is modelled as a measurable snapshot fact rather than a dimension.

```mermaid
erDiagram
    DIM_DATE ||--o{ FACT_SALES : "order / required / shipped date"
    DIM_CUSTOMER ||--o{ FACT_SALES : customer
    DIM_PRODUCT ||--o{ FACT_SALES : product
    DIM_STORE ||--o{ FACT_SALES : store
    DIM_STAFF ||--o{ FACT_SALES : staff
    DIM_DATE ||--o{ FACT_INVENTORY_SNAPSHOT : snapshot_date
    DIM_PRODUCT ||--o{ FACT_INVENTORY_SNAPSHOT : product
    DIM_STORE ||--o{ FACT_INVENTORY_SNAPSHOT : store

    FACT_SALES {
        int order_id PK
        int item_id PK
        int order_date_key FK
        int customer_key FK
        int product_key FK
        int store_key FK
        int staff_key FK
        int quantity
        decimal gross_sales
        decimal discount_amount
        decimal net_sales
    }
    DIM_PRODUCT {
        int product_key PK
        int source_product_id
        string product_name
        string brand_name
        string category_name
    }
    FACT_INVENTORY_SNAPSHOT {
        int snapshot_date_key PK
        int product_key PK
        int store_key PK
        int quantity_on_hand
    }
```

The complete DDL is in [`sql/01_schema.sql`](sql/01_schema.sql); deterministic loading logic is in [`sql/02_load.sql`](sql/02_load.sql); and the assignment-aligned OLAP portfolio is in [`sql/03_olap_analysis.sql`](sql/03_olap_analysis.sql).

## SQL OLAP portfolio

The third SQL file executes directly against the generated DuckDB warehouse and demonstrates:

- `ROLLUP` with a year-to-quarter-to-month drill-down;
- `CUBE` across product category, store and year;
- targeted `GROUPING SETS` management views;
- top-five customer analysis;
- category revenue share and the top product within every category; and
- store contribution and staff ranking within each store.

`GROUPING`, `GROUPING_ID`, window functions and explicit aggregation-level labels distinguish true subtotal rows from missing dimension values. The automated suite executes all eight statements against a freshly built warehouse.

## Cube correctness and support semantics

All cube engines return the same schema:

| Field | Meaning |
|---|---|
| Dimension columns | Concrete value or `ALL` |
| `support_count` | Number of source rows in the cell |
| `measure_sum` | Sum of `Revenue_Generated` |
| `measure_avg` | Sum divided by support count |

`min_support` always means **row count**. It is used for anti-monotonic pruning; revenue is never reused as support.

The recursive BUC emits a result only after every dimension has been assigned, preventing missing final-dimension values and duplicate `ALL` records. Tests compare it against exhaustive pandas groupbys.

### Bounded-memory implementation

`ExternalMemoryCube.compute_to_csv` never loads the input or completed cube into a DataFrame. It:

1. streams the source with `csv.DictReader`;
2. expands each row into its `2^D` rollup coordinates;
3. caps the in-memory aggregate dictionary with `max_cells_in_memory`;
4. merges batches into an indexed SQLite table; and
5. streams support-qualified results to CSV.

The SQLite state file is intentionally visible when supplied through `--state-database`; this makes the paging mechanism auditable rather than simulated.

## Generalized recurring profiles

The profile module removes detailed identifiers from the analysis by selecting only generalized attributes. Budget, clicks, revenue and ROI are converted into Low/Medium/High bands using recorded 33rd and 66th percentile thresholds. Results include:

- support count and support fraction;
- expected support under marginal independence; and
- lift versus that independence baseline.

The default 0.5% support threshold returns 18 recurring combinations in this dataset. These are descriptive recurring profiles, not causal findings, predictive rules, or a complete AOI implementation with expert concept hierarchies and iterative threshold control.

## Reproduce the project

Python 3.10+ is required.

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -e .
python -m unittest discover -s tests -v
python -m commerce_analytics run-all --overwrite --runs 20 --rows 100000
```

On macOS/Linux, activate with `source .venv/bin/activate`; the remaining commands are unchanged.

Individual commands are also available:

```powershell
python -m commerce_analytics build-warehouse --raw-dir data/raw/part1 --database outputs/commerce_warehouse.duckdb --overwrite
python -m commerce_analytics cube --input data/raw/marketing_campaigns.csv --output outputs/cube_buc.csv --mode buc --min-support 100
python -m commerce_analytics cube --input data/raw/marketing_campaigns.csv --output outputs/cube_external.csv --mode external --min-support 100 --max-cells-in-memory 50 --state-database outputs/cube_state.sqlite
python -m commerce_analytics profiles --input data/raw/marketing_campaigns.csv --output outputs/recurring_profiles.csv --thresholds outputs/profile_thresholds.json --min-support 0.005
python -m commerce_analytics benchmark --input data/raw/marketing_campaigns.csv --detailed-output outputs/benchmark_runs.csv --summary-output outputs/benchmark_summary.json --runs 20 --rows 100000
```

## Tests

The eight automated tests cover:

- BUC equality with exhaustive groupby;
- final-dimension materialization and coordinate uniqueness;
- count support independent of high/low revenue;
- all 100 real-data cube cells;
- external-memory equality with a 10-cell buffer;
- profile support and threshold metadata; and
- DuckDB row grain, flattened product attributes, direct fact keys, measures and continuous dates; and
- successful execution of all eight `ROLLUP`, `CUBE`, `GROUPING SETS`, customer, product, store and staff OLAP queries.

## Project layout

```text
commerce-analytics-cube/
|-- data/raw/                  # unchanged assignment inputs
|-- outputs/                   # generated cubes, profiles and benchmark evidence
|-- sql/                       # DuckDB DDL and loading SQL
|-- src/commerce_analytics/    # warehouse, cube, profiles, benchmark and CLI
|-- tests/                     # correctness and integration tests
|-- pyproject.toml
`-- README.md
```

## Resume-ready summary

- Designed a DuckDB star schema with a 4,722-row sales fact, flattened conformed dimensions, a continuous calendar and a dated 939-row inventory snapshot fact.
- Implemented recursive BUC, vectorized cubing and SQLite-backed bounded-memory aggregation; validated identical 100-cell outputs against exhaustive groupby tests.
- Benchmarked 20 runs on 100,000 rows using median/IQR reporting; the safe vectorized path achieved a 1.37x median speedup while preserving exact results.
