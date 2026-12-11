SELECT
  COALESCE(NULLIF(TRIM(resource_tags_user_project), ''), 'unassigned') AS project_id,
  line_item_product_code AS service,
  ROUND(SUM(line_item_unblended_cost), 4) AS spend
FROM "{database}"."{table}"
WHERE year = '{year}'
  AND month = '{month}'
  AND line_item_unblended_cost > 0
GROUP BY 1, 2
ORDER BY 1, 3 DESC;
