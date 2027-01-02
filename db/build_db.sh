#!/usr/bin/env bash
# Build the Market Intelligence database from scratch on PostgreSQL 16.
# Usage:
#   db/build_db.sh [dbname]        (default dbname: mi)
# Uses the usual libpq settings (PGHOST, PGPORT, PGUSER, PGPASSWORD).
# The user that runs it owns the tables; the app must connect with another
# role (see roles_and_grants.sql), or row-level security does not apply.
set -euo pipefail
cd "$(dirname "$0")"
DB="${1:-mi}"

if psql -XtAc "SELECT 1 FROM pg_database WHERE datname = '${DB}'" postgres | grep -q 1; then
  echo "Database ${DB} already exists; drop it first or pass another name." >&2
  exit 1
fi
createdb "${DB}"

FILES=(
  migrations/0001_schema.sql                # 10 schemas
  seeds/seed_reference.sql                  # units, HS/VSIC, provinces, licences
  migrations/0002_multi_sector.sql          # 4 industries, facilities, multi-source grain
  seeds/seed_sectors.sql                    # sectors, units, 12 indicators
  migrations/0003_collection_governance.sql # rights, retention, RLS, outbox, pins, lineage
  migrations/0004_registry_checks.sql       # registry gaps, can_fetch, approve_dataset
  seeds/seed_w1_export_catalog.sql          # week 1 export sources, pending review
  migrations/0005_coverage_gaps.sql         # FX, metrics, estimates, relationships, reviews, PDP register, eval
  migrations/0006_w1_registry_fixes.sql     # week 1 lags, mirror partners, TRADE_NEWS, narrower legal set
  migrations/0007_comtrade_vn_partners.sql  # Comtrade VN-reported: tracked markets only
  migrations/0008_nso_monthly_report.sql    # NSO monthly report: listing page
  migrations/0009_customs_pdf_tables.sql    # Customs PDF tables: groups, countries, connector
  migrations/0010_documents.sql             # FTA texts and news into doc.* and Qdrant
  migrations/0011_wb_macro_indicators.sql   # five more World Bank series (exports of goods and services, GDP, FDI)
  migrations/0012_legal_validity.sql        # legal texts: register, amendments, repeals, in force on a day
  migrations/0013_customs_group_hs.sql      # HS codes in each Customs commodity group (382/QD-CHQ)
  migrations/0014_evidence_for_numbers.sql  # an evidence row for every latest number
  migrations/0015_publisher_names.sql       # publisher names shown in citations
  migrations/0016_market_names.sql          # market names with Vietnamese accents
  migrations/0017_customs_imports.sql       # Customs import tables 016.T and 021.T
  migrations/0018_imports_like_exports.sql  # Comtrade imports, all HS chapters, half-month imports
  migrations/0019_mirror_hkg_can.sql        # Hong Kong and Canada in the Comtrade partner mirror
  migrations/0020_web_search.sql            # web search: domains, quota, excerpts
  migrations/0021_sector_data.sql           # maritime, e-commerce, food service: indicators and datasets
  migrations/0022_market_figures.sql        # Metric, YouNet ECI and iPOS: platform sales and food service
  migrations/0023_growth_of_indicators.sql  # which indicator is the published growth of which
  migrations/0024_indicator_definitions.sql # what some indicators count, for the model that chooses them
  migrations/0025_seaport_months.sql        # seaport cargo also has the first months of a year
  seeds/load_reference_csv.sql              # 34 + 63 provinces, crosswalk, HS, VSIC 2025 from db/reference/*.csv
  roles_and_grants.sql                      # mi_app, mi_ingest, mi_reviewer, mi_readonly
)
for f in "${FILES[@]}"; do
  echo "== ${f}"
  psql -X -q -v ON_ERROR_STOP=1 -d "${DB}" -f "${f}"
done

echo "== checks/check_db.sql (runs in a transaction and rolls back)"
psql -X -v ON_ERROR_STOP=1 -d "${DB}" -f checks/check_db.sql
echo "Done. Next: approve each week 1 dataset with catalog.approve_dataset(...) after reading its terms."
