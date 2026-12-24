-- Daily revenue mart (owner: analytics-eng)
-- Builds mart.daily_revenue from raw orders joined with captured payments
SELECT
  DATE(o.created_at) AS day,
  SUM(o.order_total) AS gross_revenue,
  SUM(IF(p.status = 'CAPTURED', p.amount, 0)) AS paid_revenue
FROM raw.orders AS o
LEFT JOIN raw.payments AS p ON p.order_id = o.order_id
WHERE o.created_at >= TIMESTAMP_SUB(CURRENT_TIMESTAMP(), INTERVAL 2 DAY)
GROUP BY day
