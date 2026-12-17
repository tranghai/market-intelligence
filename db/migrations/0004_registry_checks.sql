-- =====================================================================
-- Migration 0004: registry checks and the approval step
-- Draft by Claude, 2026-12-17, for the project owner to review. Runs after 0003.
--
-- Why: the review Doc says a connector may run only for a dataset that is
-- APPROVED, has a rights row, an owner and a freshness target. This makes
-- that rule visible (catalog.v_registry_gaps) and gives one function that
-- records an approval together with its review (catalog.approve_dataset).
-- =====================================================================

-- What is still missing before a dataset may be fetched.
CREATE VIEW catalog.v_registry_gaps WITH (security_invoker = on) AS
SELECT d.dataset_code,
       d.license_status,
       array_remove(ARRAY[
         CASE WHEN d.owner_user_id IS NULL THEN 'no_owner' END,
         CASE WHEN r.dataset_id IS NULL THEN 'no_rights_row' END,
         CASE WHEN r.dataset_id IS NOT NULL AND r.reviewed_at IS NULL THEN 'rights_not_reviewed' END,
         CASE WHEN r.review_due_at < current_date THEN 'rights_review_overdue' END,
         CASE WHEN d.license_status <> 'APPROVED' THEN 'not_approved' END,
         CASE WHEN d.freshness_sla_days IS NULL AND d.frequency <> 'once' THEN 'no_freshness_sla' END,
         CASE WHEN NOT EXISTS (SELECT 1 FROM catalog.dataset_indicator_map m WHERE m.dataset_id = d.dataset_id)
               AND d.access_method NOT IN ('rss','crawl','manual_upload','web_search') THEN 'no_indicator_map' END,
         CASE WHEN c.dataset_id IS NULL AND d.access_method <> 'manual_upload' THEN 'no_connector_config' END,
         CASE WHEN a.dataset_id IS NULL AND d.access_method IN ('crawl','rss','file','api','pxweb') THEN 'no_access_policy' END
       ], NULL) AS gaps
FROM catalog.source_datasets d
LEFT JOIN catalog.dataset_rights r   ON r.dataset_id = d.dataset_id
LEFT JOIN catalog.connector_configs c ON c.dataset_id = d.dataset_id
LEFT JOIN catalog.access_policies a   ON a.dataset_id = d.dataset_id;

-- True when a connector may run for this dataset now.
CREATE FUNCTION catalog.can_fetch(p_dataset_id uuid) RETURNS boolean
LANGUAGE sql STABLE AS $$
  SELECT d.license_status = 'APPROVED'
     AND r.may_access
     AND r.reviewed_at IS NOT NULL
     AND COALESCE(r.review_due_at, current_date) >= current_date
  FROM catalog.source_datasets d
  JOIN catalog.dataset_rights r ON r.dataset_id = d.dataset_id
  WHERE d.dataset_id = p_dataset_id
$$;

-- One step that records the review, stamps the rights row and sets the status.
-- A person calls it; no agent or connector should hold EXECUTE on it.
CREATE FUNCTION catalog.approve_dataset(
  p_dataset_code text,
  p_reviewer     uuid,
  p_decision     catalog.license_status,
  p_terms_url    text,
  p_notes        text,
  p_review_months int DEFAULT 12
) RETURNS uuid LANGUAGE plpgsql AS $$
DECLARE v_dataset uuid; v_review uuid;
BEGIN
  SELECT dataset_id INTO v_dataset FROM catalog.source_datasets WHERE dataset_code = p_dataset_code;
  IF v_dataset IS NULL THEN
    RAISE EXCEPTION 'unknown dataset %', p_dataset_code;
  END IF;
  IF NOT EXISTS (SELECT 1 FROM catalog.dataset_rights WHERE dataset_id = v_dataset) THEN
    RAISE EXCEPTION 'dataset % has no rights row; fill catalog.dataset_rights first', p_dataset_code;
  END IF;
  IF p_decision = 'APPROVED' AND p_terms_url IS NULL THEN
    RAISE EXCEPTION 'approval of % needs the terms or licence URL that was read', p_dataset_code;
  END IF;

  INSERT INTO catalog.license_reviews (dataset_id, reviewed_by, decision, terms_url, notes)
  VALUES (v_dataset, p_reviewer, p_decision, p_terms_url, p_notes)
  RETURNING review_id INTO v_review;

  UPDATE catalog.dataset_rights
     SET reviewed_by = p_reviewer, reviewed_at = now(),
         review_due_at = (current_date + make_interval(months => p_review_months))::date
   WHERE dataset_id = v_dataset;

  UPDATE catalog.source_datasets
     SET license_status = p_decision,
         owner_user_id = COALESCE(owner_user_id, p_reviewer),
         updated_at = now()
   WHERE dataset_id = v_dataset;

  INSERT INTO ops.audit_events (actor, action, object_type, object_id, detail)
  VALUES ('user:' || p_reviewer, 'license_review', 'dataset', p_dataset_code,
          jsonb_build_object('decision', p_decision, 'review_id', v_review));
  RETURN v_review;
END $$;
