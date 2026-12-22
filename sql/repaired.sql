SELECT c.id, COUNT(o.id)
FROM customers AS c
LEFT JOIN orders AS o ON o.customer_id = c.id AND o.status = 'completed'
GROUP BY c.id
ORDER BY c.id;
