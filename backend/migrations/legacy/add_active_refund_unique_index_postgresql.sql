-- Run once against an existing PostgreSQL database after checking for duplicates.
-- Active statuses: pending_review, processed, approved.
CREATE UNIQUE INDEX IF NOT EXISTS uq_refunds_one_active_per_order
ON refunds (order_id)
WHERE status IN ('pending_review', 'processed', 'approved');
