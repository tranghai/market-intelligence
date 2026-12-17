#!/usr/bin/env bash
# Create the object-storage buckets for the data foundation.
# Draft by Claude, 2026-12-17. Uses plain S3 calls (aws-cli), so it works with
# MinIO or any other S3-compatible store. Safe to run more than once.
#
#   <prefix>-raw      immutable source bytes: raw/{source}/{dataset}/{yyyy}/{mm}/{dd}/{run_id}/{file}
#                     versioning on, so an overwrite never loses the original
#   <prefix>-parsed   parser output by parser version (ingest.parsed_artifacts)
#   <prefix>-archive  report packages: report.md, evidence.jsonl, snapshots
#   <prefix>-tenant   tenant uploads, kept apart so they can be deleted on request
set -euo pipefail
EP="${S3_ENDPOINT:-http://minio:9000}"
P="${MI_BUCKET_PREFIX:-mi}"
s3api() { aws --endpoint-url "${EP}" s3api "$@"; }

for i in $(seq 1 30); do
  if s3api list-buckets >/dev/null 2>&1; then break; fi
  echo "waiting for object storage at ${EP} (${i}/30)"; sleep 2
done
s3api list-buckets >/dev/null

for b in raw parsed archive tenant; do
  name="${P}-${b}"
  if s3api head-bucket --bucket "${name}" >/dev/null 2>&1; then
    echo "bucket ${name} exists"
  else
    s3api create-bucket --bucket "${name}" >/dev/null
    echo "bucket ${name} created"
  fi
done

for b in raw archive tenant; do
  s3api put-bucket-versioning --bucket "${P}-${b}" --versioning-configuration Status=Enabled
  echo "versioning on for ${P}-${b}"
done

# Every bucket stays private: no bucket policy is set, so only signed requests work.
echo "Buckets ready."
