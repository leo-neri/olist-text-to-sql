# Business definitions for the Olist dataset

Use these definitions unless the question clearly asks for something else.

- **Dataset period:** orders from 2016-09 to 2018-10. 2016 and the last months of
  2018 have very few orders; say so when a trend touches them.
- **Order date:** `orders.order_purchase_timestamp`.
- **Valid order:** `order_status NOT IN ('canceled', 'unavailable')`.
- **Revenue / GMV:** `SUM(order_items.price)` over valid orders. It excludes freight.
  Use `freight_value` only when the question asks about freight or shipping cost.
- **Payment value:** `order_payments.payment_value` (includes freight, may be split
  across several rows per order). Do not mix it with GMV.
- **Average order value (AOV):** GMV divided by the number of distinct valid orders.
- **Delivered late:** `order_delivered_customer_date > order_estimated_delivery_date`,
  only for `order_status = 'delivered'` with a delivery date.
- **Delivery time (days):** `date_diff('day', order_purchase_timestamp, order_delivered_customer_date)`.
- **Customer:** use `customers.customer_unique_id`, not `customer_id`
  (`customer_id` is per order).
- **Category:** use `products_en.category` (English name). Products without a
  category have NULL.
- **Review score:** `order_reviews.review_score`, 1 to 5. An order can have more
  than one review row.
- **State:** two-letter Brazilian state code (`customers.customer_state`,
  `sellers.seller_state`).
- **Money:** Brazilian reais (BRL).
