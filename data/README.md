# Data provenance and modelling assumptions

The CSV files in `data/raw/` are the datasets supplied with the Data Analytics I coursework. They are retained unchanged so every result can be reproduced from the original inputs.

- `part1/` contains the BikeStores operational tables used for dimensional modelling.
- `marketing_campaigns.csv` contains 10,000 campaign/customer observations used for cubing and generalized-profile analysis.

The source stock table has no observation date. The ETL therefore treats it as one inventory snapshot and records an explicit snapshot date. By default, this is the maximum order date (`2018-12-28`); callers can override it with `--snapshot-date`.

The 100,000-row benchmark workload is created by deterministic replication of the 10,000-row campaign dataset. This preserves a known expected cube while increasing workload size; it does not claim to add new observations or additional business diversity.

