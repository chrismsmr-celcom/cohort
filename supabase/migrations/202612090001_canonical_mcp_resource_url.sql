-- Keep the OAuth audience aligned with the public custom MCP endpoint.
-- Existing grants remain valid; newly issued tokens use the canonical resource URL.
BEGIN;

UPDATE public.cohort_mcp_oauth_config
SET resource_url = 'https://mcp.cohort.cerbereag.site/mcp',
    updated_at = now()
WHERE singleton = TRUE
  AND resource_url = 'https://cerbere-cohort.onrender.com/mcp';

COMMIT;
