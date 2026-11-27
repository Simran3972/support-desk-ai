"""Initial schema (Phase 1): users, orders, tickets, messages, refunds, escalations,
escalation_decisions, conversation_states, audit_events.

Revision ID: 0001
Revises:
Create Date: 2026-11-27

Works on PostgreSQL and SQLite. Constraint/index names are explicit (op.f) and match the
naming convention in app/db.py. This migration is a snapshot: never edit it after release,
add 0002+ instead.
"""
from alembic import op
import sqlalchemy as sa

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None


def _ts(name: str) -> sa.Column:
    return sa.Column(name, sa.DateTime(timezone=True), nullable=False)


def upgrade() -> None:
    op.create_table(
        "users",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(100), nullable=False),
        sa.Column("email", sa.String(255), nullable=False),
        sa.Column("password_hash", sa.String(255), nullable=False),
        sa.Column("role", sa.String(20), nullable=False),
        _ts("created_at"), _ts("updated_at"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_users")),
        sa.CheckConstraint("role IN ('customer', 'staff', 'admin')", name=op.f("ck_users_role_valid")),
    )
    op.create_index("ix_users_email", "users", ["email"], unique=True)

    op.create_table(
        "orders",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("order_number", sa.String(32), nullable=False),
        sa.Column("customer_id", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("delivery_date", sa.Date(), nullable=True),
        sa.Column("total_amount", sa.Numeric(12, 2), nullable=False),
        sa.Column("item_category", sa.String(40), nullable=False),
        sa.Column("item_name", sa.String(200), nullable=False),
        _ts("created_at"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_orders")),
        sa.UniqueConstraint("order_number", name=op.f("uq_orders_order_number")),
        sa.ForeignKeyConstraint(["customer_id"], ["users.id"], name=op.f("fk_orders_customer_id_users")),
        sa.CheckConstraint("status IN ('placed', 'shipped', 'delivered', 'cancelled')", name=op.f("ck_orders_status_valid")),
        sa.CheckConstraint("total_amount >= 0", name=op.f("ck_orders_total_nonneg")),
    )
    op.create_index("ix_orders_customer_id", "orders", ["customer_id"])

    op.create_table(
        "tickets",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("customer_id", sa.Integer(), nullable=False),
        sa.Column("order_id", sa.Integer(), nullable=True),
        sa.Column("subject", sa.String(150), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("category", sa.String(30), nullable=False),
        sa.Column("status", sa.String(30), nullable=False),
        sa.Column("priority", sa.String(10), nullable=False),
        _ts("created_at"), _ts("updated_at"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_tickets")),
        sa.ForeignKeyConstraint(["customer_id"], ["users.id"], name=op.f("fk_tickets_customer_id_users")),
        sa.ForeignKeyConstraint(["order_id"], ["orders.id"], name=op.f("fk_tickets_order_id_orders")),
        sa.CheckConstraint("status IN ('open', 'in_progress', 'waiting_customer', 'escalated', 'resolved', 'closed')",
                           name=op.f("ck_tickets_status_valid")),
        sa.CheckConstraint("priority IN ('low', 'medium', 'high')", name=op.f("ck_tickets_priority_valid")),
    )
    op.create_index("ix_tickets_customer_id", "tickets", ["customer_id"])
    op.create_index("ix_tickets_order_id", "tickets", ["order_id"])
    op.create_index("ix_tickets_status", "tickets", ["status"])
    op.create_index("ix_tickets_priority", "tickets", ["priority"])

    op.create_table(
        "messages",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("ticket_id", sa.Integer(), nullable=False),
        sa.Column("sender_type", sa.String(20), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        _ts("created_at"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_messages")),
        sa.ForeignKeyConstraint(["ticket_id"], ["tickets.id"], name=op.f("fk_messages_ticket_id_tickets")),
        sa.CheckConstraint("sender_type IN ('customer', 'agent', 'staff', 'system', 'internal_note')",
                           name=op.f("ck_messages_sender_valid")),
    )
    op.create_index("ix_messages_ticket_id", "messages", ["ticket_id"])

    op.create_table(
        "refunds",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("order_id", sa.Integer(), nullable=False),
        sa.Column("ticket_id", sa.Integer(), nullable=True),
        sa.Column("amount", sa.Numeric(12, 2), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("requested_by", sa.Integer(), nullable=False),
        sa.Column("reviewed_by", sa.Integer(), nullable=True),
        sa.Column("idempotency_key", sa.String(120), nullable=False),
        sa.Column("payment_ref", sa.String(40), nullable=True),
        sa.Column("rejection_reason", sa.Text(), nullable=True),
        _ts("created_at"), _ts("updated_at"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_refunds")),
        sa.UniqueConstraint("idempotency_key", name=op.f("uq_refunds_idempotency_key")),
        sa.ForeignKeyConstraint(["order_id"], ["orders.id"], name=op.f("fk_refunds_order_id_orders")),
        sa.ForeignKeyConstraint(["ticket_id"], ["tickets.id"], name=op.f("fk_refunds_ticket_id_tickets")),
        sa.ForeignKeyConstraint(["requested_by"], ["users.id"], name=op.f("fk_refunds_requested_by_users")),
        sa.ForeignKeyConstraint(["reviewed_by"], ["users.id"], name=op.f("fk_refunds_reviewed_by_users")),
        sa.CheckConstraint("amount > 0", name=op.f("ck_refunds_amount_positive")),
        sa.CheckConstraint("status IN ('pending_review', 'processed', 'approved', 'rejected')",
                           name=op.f("ck_refunds_status_valid")),
    )
    op.create_index("ix_refunds_order_id_status", "refunds", ["order_id", "status"])
    op.create_index("ix_refunds_ticket_id", "refunds", ["ticket_id"])
    op.create_index("ix_refunds_status", "refunds", ["status"])

    op.create_table(
        "escalations",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("ticket_id", sa.Integer(), nullable=False),
        sa.Column("refund_id", sa.Integer(), nullable=True),
        sa.Column("summary", sa.Text(), nullable=False),
        sa.Column("priority", sa.String(10), nullable=False),
        sa.Column("assigned_to", sa.Integer(), nullable=True),
        sa.Column("decision", sa.String(20), nullable=False),
        sa.Column("internal_note", sa.Text(), nullable=True),
        _ts("created_at"), _ts("updated_at"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_escalations")),
        sa.ForeignKeyConstraint(["ticket_id"], ["tickets.id"], name=op.f("fk_escalations_ticket_id_tickets")),
        sa.ForeignKeyConstraint(["refund_id"], ["refunds.id"], name=op.f("fk_escalations_refund_id_refunds")),
        sa.ForeignKeyConstraint(["assigned_to"], ["users.id"], name=op.f("fk_escalations_assigned_to_users")),
        sa.CheckConstraint("decision IN ('pending', 'approved', 'rejected', 'more_info')", name=op.f("ck_escalations_decision_valid")),
        sa.CheckConstraint("priority IN ('low', 'medium', 'high')", name=op.f("ck_escalations_priority_valid")),
    )
    op.create_index("ix_escalations_ticket_id", "escalations", ["ticket_id"])
    op.create_index("ix_escalations_refund_id", "escalations", ["refund_id"])
    op.create_index("ix_escalations_decision", "escalations", ["decision"])

    op.create_table(
        "escalation_decisions",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("escalation_id", sa.Integer(), nullable=False),
        sa.Column("decided_by", sa.Integer(), nullable=False),
        sa.Column("decision", sa.String(20), nullable=False),
        sa.Column("note", sa.Text(), nullable=True),
        _ts("created_at"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_escalation_decisions")),
        sa.ForeignKeyConstraint(["escalation_id"], ["escalations.id"], name=op.f("fk_escalation_decisions_escalation_id_escalations")),
        sa.ForeignKeyConstraint(["decided_by"], ["users.id"], name=op.f("fk_escalation_decisions_decided_by_users")),
        sa.CheckConstraint("decision IN ('approved', 'rejected', 'more_info')", name=op.f("ck_escalation_decisions_decision_valid")),
    )
    op.create_index("ix_escalation_decisions_escalation_id", "escalation_decisions", ["escalation_id"])

    op.create_table(
        "conversation_states",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("ticket_id", sa.Integer(), nullable=False),
        sa.Column("customer_id", sa.Integer(), nullable=False),
        sa.Column("order_id", sa.Integer(), nullable=True),
        sa.Column("intent", sa.String(30), nullable=True),
        sa.Column("missing_information", sa.JSON(), nullable=True),
        sa.Column("current_step", sa.String(50), nullable=True),
        _ts("updated_at"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_conversation_states")),
        sa.UniqueConstraint("ticket_id", name=op.f("uq_conversation_states_ticket_id")),
        sa.ForeignKeyConstraint(["ticket_id"], ["tickets.id"], name=op.f("fk_conversation_states_ticket_id_tickets")),
        sa.ForeignKeyConstraint(["customer_id"], ["users.id"], name=op.f("fk_conversation_states_customer_id_users")),
        sa.ForeignKeyConstraint(["order_id"], ["orders.id"], name=op.f("fk_conversation_states_order_id_orders")),
    )
    op.create_index("ix_conversation_states_customer_id", "conversation_states", ["customer_id"])

    op.create_table(
        "audit_events",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("actor_id", sa.Integer(), nullable=True),
        sa.Column("event_type", sa.String(60), nullable=False),
        sa.Column("resource_type", sa.String(30), nullable=False),
        sa.Column("resource_id", sa.Integer(), nullable=True),
        sa.Column("metadata", sa.JSON(), nullable=True),
        _ts("created_at"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_audit_events")),
        sa.ForeignKeyConstraint(["actor_id"], ["users.id"], name=op.f("fk_audit_events_actor_id_users")),
    )
    op.create_index("ix_audit_events_actor_id", "audit_events", ["actor_id"])
    op.create_index("ix_audit_events_event_type", "audit_events", ["event_type"])
    op.create_index("ix_audit_events_resource", "audit_events", ["resource_type", "resource_id"])


def downgrade() -> None:
    """Drops everything (data loss by design for the initial revision). Reverse dependency order."""
    for table in ("audit_events", "conversation_states", "escalation_decisions", "escalations",
                  "refunds", "messages", "tickets", "orders", "users"):
        op.drop_table(table)  # indexes are dropped with their table
