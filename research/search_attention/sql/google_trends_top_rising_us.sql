-- StockLens Search Attention: bounded Google Trends public-dataset discovery.
-- Always filter refresh_date: it is the partition column.
-- This is discovery data (top/rising terms), not an arbitrary-keyword time series.

DECLARE refresh_day DATE DEFAULT DATE_SUB(CURRENT_DATE(), INTERVAL 1 DAY);

-- A. US rising terms, breadth across DMAs, latest week in the selected refresh.
SELECT
  refresh_date,
  week,
  term,
  COUNT(DISTINCT dma_id) AS dma_breadth,
  AVG(percent_gain) AS avg_percent_gain,
  MAX(percent_gain) AS max_percent_gain
FROM \`bigquery-public-data.google_trends.top_rising_terms\`
WHERE refresh_date = refresh_day
  AND week = (
    SELECT MAX(week)
    FROM \`bigquery-public-data.google_trends.top_rising_terms\`
    WHERE refresh_date = refresh_day
  )
GROUP BY refresh_date, week, term
ORDER BY dma_breadth DESC, avg_percent_gain DESC
LIMIT 500;

-- B. US top terms for the latest week in the selected refresh.
SELECT
  refresh_date,
  week,
  term,
  COUNT(DISTINCT dma_id) AS dma_breadth,
  AVG(score) AS avg_score,
  MIN(rank) AS best_rank
FROM \`bigquery-public-data.google_trends.top_terms\`
WHERE refresh_date = refresh_day
  AND week = (
    SELECT MAX(week)
    FROM \`bigquery-public-data.google_trends.top_terms\`
    WHERE refresh_date = refresh_day
  )
GROUP BY refresh_date, week, term
ORDER BY dma_breadth DESC, avg_score DESC
LIMIT 500;

-- C. For the international tables, inspect the exact current schema in
-- BigQuery Explorer before adding country_code/region_code filters.
-- Do not assume schema parity with the US tables without verification.
