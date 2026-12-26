"""§76 (§66 phase 10): supplies: categories, suppliers, items, stores, stock levels, requests, adjustments, orders,
order counters, budgets, staff and the append-only stock ledger (a PostgreSQL trigger refuses UPDATE / DELETE)

Revision ID: e4d9a8d35f23
Revises: 85226480d5d7
"""
import sqlalchemy as sa
from alembic import op

revision = "e4d9a8d35f23"
down_revision = "85226480d5d7"            # after §75 (merge into main)
branch_labels = None
depends_on = None

QTY = sa.Numeric(14, 3)
MONEY = sa.Numeric(16, 3)
COST = sa.Numeric(16, 4)

APPEND_ONLY = """
CREATE OR REPLACE FUNCTION hrms_supply_ledger_append_only() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  RAISE EXCEPTION USING ERRCODE = 'insufficient_privilege',
    MESSAGE = 'The stock ledger is append-only: ' || TG_OP || ' on ' || TG_TABLE_NAME || ' is refused';
END $$;
CREATE TRIGGER supply_ledger_append_only BEFORE UPDATE OR DELETE ON supply_ledger
  FOR EACH ROW EXECUTE FUNCTION hrms_supply_ledger_append_only();
CREATE TRIGGER supply_ledger_no_truncate BEFORE TRUNCATE ON supply_ledger
  FOR EACH STATEMENT EXECUTE FUNCTION hrms_supply_ledger_append_only();
"""
DROP_APPEND_ONLY = """
DROP TRIGGER IF EXISTS supply_ledger_append_only ON supply_ledger;
DROP TRIGGER IF EXISTS supply_ledger_no_truncate ON supply_ledger;
DROP FUNCTION IF EXISTS hrms_supply_ledger_append_only();
"""


def _id():
    return sa.Column("id", sa.Integer, primary_key=True)


def _fk(name, table, ondelete=None, nullable=True):
    return sa.Column(name, sa.Integer, sa.ForeignKey(f"{table}.id", ondelete=ondelete), nullable=nullable)


def _ix(table, *cols):
    for c in cols:
        op.create_index(f"ix_{table}_{c}", table, [c])


def upgrade():
    op.create_table(
        "supply_categories", _id(),
        sa.Column("name", sa.String(60), nullable=False, unique=True),
        sa.Column("sort", sa.Integer, nullable=False, server_default="0"),
        sa.Column("is_active", sa.Boolean, nullable=False, server_default=sa.true()),
        sa.Column("created_at", sa.DateTime, nullable=False),
    )
    _ix("supply_categories", "id")

    op.create_table(
        "supply_suppliers", _id(),
        _fk("entity_id", "legal_entities", nullable=False),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("contact", sa.String(120), nullable=True),
        sa.Column("email", sa.String(200), nullable=True),
        sa.Column("phone", sa.String(40), nullable=True),
        sa.Column("lead_time_days", sa.Integer, nullable=False, server_default="7"),
        sa.Column("is_active", sa.Boolean, nullable=False, server_default=sa.true()),
        sa.Column("created_at", sa.DateTime, nullable=False),
        sa.UniqueConstraint("entity_id", "name", name="uq_supply_supplier_name"),
    )
    _ix("supply_suppliers", "id", "entity_id")

    op.create_table(
        "supply_items", _id(),
        _fk("entity_id", "legal_entities", nullable=False),
        sa.Column("code", sa.String(30), nullable=False),
        sa.Column("name", sa.String(120), nullable=False),
        _fk("category_id", "supply_categories", "SET NULL"),
        sa.Column("unit", sa.String(12), nullable=False, server_default="piece"),
        sa.Column("pack_size", QTY, nullable=False, server_default="1"),
        sa.Column("price", COST, nullable=False, server_default="0"),
        _fk("supplier_id", "supply_suppliers", "SET NULL"),
        sa.Column("lead_time_days", sa.Integer, nullable=True),
        sa.Column("requestable", sa.Boolean, nullable=False, server_default=sa.true()),
        sa.Column("max_per_request", QTY, nullable=True),
        sa.Column("is_active", sa.Boolean, nullable=False, server_default=sa.true()),
        _fk("created_by", "employees", "SET NULL"),
        sa.Column("created_at", sa.DateTime, nullable=False),
        sa.Column("updated_at", sa.DateTime, nullable=False),
        sa.UniqueConstraint("entity_id", "code", name="uq_supply_item_code"),
    )
    _ix("supply_items", "id", "entity_id", "category_id")

    op.create_table(
        "supply_stores", _id(),
        _fk("location_id", "locations", nullable=False),
        sa.Column("name", sa.String(100), nullable=False),
        sa.Column("code", sa.String(20), nullable=True),
        _fk("department_id", "departments", "SET NULL"),
        sa.Column("is_default", sa.Boolean, nullable=False, server_default=sa.false()),
        sa.Column("is_active", sa.Boolean, nullable=False, server_default=sa.true()),
        _fk("created_by", "employees", "SET NULL"),
        sa.Column("created_at", sa.DateTime, nullable=False),
        sa.UniqueConstraint("location_id", "name", name="uq_supply_store_name"),
    )
    _ix("supply_stores", "id", "location_id")
    op.create_index("uq_supply_store_default", "supply_stores", ["location_id"], unique=True,
                    postgresql_where=sa.text("is_default"), sqlite_where=sa.text("is_default = 1"))

    op.create_table(
        "supply_stock_levels", _id(),
        _fk("store_id", "supply_stores", "CASCADE", False),
        _fk("item_id", "supply_items", "CASCADE", False),
        sa.Column("reorder_point", QTY, nullable=True),
        sa.Column("safety_stock", QTY, nullable=True),
        sa.Column("max_level", QTY, nullable=True),
        sa.Column("suppressed_until", sa.DateTime, nullable=True),
        _fk("updated_by", "employees", "SET NULL"),
        sa.Column("updated_at", sa.DateTime, nullable=True),
        sa.UniqueConstraint("store_id", "item_id", name="uq_supply_stock_level"),
    )
    _ix("supply_stock_levels", "id", "store_id", "item_id")

    op.create_table(
        "supply_requests", _id(),
        _fk("requester_id", "employees", nullable=False),
        _fk("store_id", "supply_stores", nullable=False),
        _fk("department_id", "departments"),
        sa.Column("status", sa.String(14), nullable=False, server_default="submitted"),
        sa.Column("note", sa.String(300), nullable=True),
        _fk("approver_id", "employees", "SET NULL"),
        _fk("decided_by", "employees", "SET NULL"),
        sa.Column("decided_at", sa.DateTime, nullable=True),
        sa.Column("decision_note", sa.String(300), nullable=True),
        sa.Column("submitted_at", sa.DateTime, nullable=False),
        sa.Column("issued_at", sa.DateTime, nullable=True),
        sa.Column("reminded_at", sa.DateTime, nullable=True),
    )
    _ix("supply_requests", "id", "requester_id")
    op.create_index("ix_supply_requests_store_status", "supply_requests", ["store_id", "status"])
    op.create_index("ix_supply_requests_approver_status", "supply_requests", ["approver_id", "status"])

    op.create_table(
        "supply_request_lines", _id(),
        _fk("request_id", "supply_requests", "CASCADE", False),
        _fk("item_id", "supply_items", nullable=False),
        sa.Column("qty_requested", QTY, nullable=False),
        sa.Column("qty_approved", QTY, nullable=True),
        sa.Column("qty_issued", QTY, nullable=False, server_default="0"),
        sa.Column("qty_returned", QTY, nullable=False, server_default="0"),
        sa.Column("status", sa.String(10), nullable=False, server_default="open"),
        sa.Column("cancel_reason", sa.String(300), nullable=True),
    )
    _ix("supply_request_lines", "id", "request_id", "item_id")

    op.create_table(
        "supply_adjustments", _id(),
        _fk("store_id", "supply_stores", nullable=False),
        _fk("item_id", "supply_items", nullable=False),
        sa.Column("kind", sa.String(10), nullable=False, server_default="count"),
        sa.Column("counted_at", sa.DateTime, nullable=True),
        sa.Column("book_qty", QTY, nullable=True),
        sa.Column("counted_qty", QTY, nullable=True),
        sa.Column("qty", QTY, nullable=False),
        sa.Column("unit_cost", COST, nullable=False, server_default="0"),
        sa.Column("value", MONEY, nullable=False, server_default="0"),
        sa.Column("reason", sa.String(300), nullable=False),
        sa.Column("status", sa.String(10), nullable=False, server_default="posted"),
        _fk("raised_by", "employees", nullable=False),
        sa.Column("raised_at", sa.DateTime, nullable=False),
        _fk("decided_by", "employees", "SET NULL"),
        sa.Column("decided_at", sa.DateTime, nullable=True),
        sa.Column("decision_note", sa.String(300), nullable=True),
    )
    _ix("supply_adjustments", "id", "item_id")
    op.create_index("ix_supply_adjustments_store_status", "supply_adjustments", ["store_id", "status"])

    op.create_table(
        "supply_orders", _id(),
        _fk("entity_id", "legal_entities", nullable=False),
        _fk("store_id", "supply_stores", nullable=False),
        _fk("supplier_id", "supply_suppliers", "SET NULL"),
        sa.Column("number", sa.String(20), nullable=True),
        sa.Column("status", sa.String(14), nullable=False, server_default="suggested"),
        sa.Column("source", sa.String(10), nullable=False, server_default="reorder"),
        _fk("department_id", "departments", "SET NULL"),
        sa.Column("currency", sa.String(3), nullable=False),
        sa.Column("total", MONEY, nullable=False, server_default="0"),
        _fk("raised_by", "employees", "SET NULL"),
        sa.Column("raised_at", sa.DateTime, nullable=False),
        _fk("approved_by", "employees", "SET NULL"),
        sa.Column("approved_at", sa.DateTime, nullable=True),
        sa.Column("budget_month", sa.Date, nullable=True),
        sa.Column("budget_amount", MONEY, nullable=True),
        sa.Column("committed_before", MONEY, nullable=True),
        sa.Column("expected_date", sa.Date, nullable=True),
        sa.Column("note", sa.String(300), nullable=True),
        sa.Column("decision_note", sa.String(300), nullable=True),
        _fk("closed_by", "employees", "SET NULL"),
        sa.Column("closed_at", sa.DateTime, nullable=True),
        sa.UniqueConstraint("entity_id", "number", name="uq_supply_order_number"),
    )
    _ix("supply_orders", "id", "entity_id", "store_id", "status")

    op.create_table(
        "supply_order_lines", _id(),
        _fk("order_id", "supply_orders", "CASCADE", False),
        _fk("item_id", "supply_items", nullable=False),
        sa.Column("qty", QTY, nullable=False),
        sa.Column("price", COST, nullable=False, server_default="0"),
        sa.Column("qty_received", QTY, nullable=False, server_default="0"),
        sa.Column("why", sa.String(300), nullable=True),
        sa.Column("basis", sa.JSON, nullable=True),
        _fk("edited_by", "employees", "SET NULL"),
    )
    _ix("supply_order_lines", "id", "order_id", "item_id")

    op.create_table(
        "supply_order_counters", _id(),
        _fk("entity_id", "legal_entities", "CASCADE", False),
        sa.Column("year", sa.Integer, nullable=False),
        sa.Column("last", sa.Integer, nullable=False, server_default="0"),
        sa.UniqueConstraint("entity_id", "year", name="uq_supply_order_counter"),
    )
    _ix("supply_order_counters", "id")

    op.create_table(
        "supply_budgets", _id(),
        _fk("entity_id", "legal_entities", "CASCADE", False),
        _fk("department_id", "departments", "CASCADE", False),
        sa.Column("month", sa.Date, nullable=False),
        sa.Column("amount", MONEY, nullable=False),
        _fk("set_by", "employees", "SET NULL"),
        sa.Column("set_at", sa.DateTime, nullable=False),
        sa.UniqueConstraint("entity_id", "department_id", "month", name="uq_supply_budget"),
    )
    _ix("supply_budgets", "id", "entity_id")

    op.create_table(
        "supply_staff", _id(),
        _fk("employee_id", "employees", "CASCADE", False),
        sa.Column("role", sa.String(12), nullable=False),
        _fk("store_id", "supply_stores", "CASCADE"),
        _fk("entity_id", "legal_entities", "CASCADE"),
        _fk("granted_by", "employees", "SET NULL"),
        sa.Column("granted_at", sa.DateTime, nullable=False),
        sa.CheckConstraint("(role = 'storekeeper' AND store_id IS NOT NULL AND entity_id IS NULL) OR "
                           "(role = 'buyer' AND entity_id IS NOT NULL AND store_id IS NULL)", name="ck_supply_staff_role"),
    )
    _ix("supply_staff", "id", "employee_id")
    op.create_index("uq_supply_staff_store", "supply_staff", ["employee_id", "store_id"], unique=True,
                    postgresql_where=sa.text("store_id IS NOT NULL"), sqlite_where=sa.text("store_id IS NOT NULL"))
    op.create_index("uq_supply_staff_entity", "supply_staff", ["employee_id", "entity_id"], unique=True,
                    postgresql_where=sa.text("entity_id IS NOT NULL"), sqlite_where=sa.text("entity_id IS NOT NULL"))

    op.create_table(
        "supply_ledger", _id(),
        _fk("store_id", "supply_stores", nullable=False),
        _fk("item_id", "supply_items", nullable=False),
        sa.Column("kind", sa.String(12), nullable=False),
        sa.Column("qty", QTY, nullable=False),
        sa.Column("unit_cost", COST, nullable=False),
        sa.Column("value", MONEY, nullable=False),
        sa.Column("currency", sa.String(3), nullable=False),
        _fk("request_id", "supply_requests"),
        _fk("request_line_id", "supply_request_lines"),
        _fk("order_id", "supply_orders"),
        _fk("order_line_id", "supply_order_lines"),
        _fk("adjustment_id", "supply_adjustments"),
        sa.Column("transfer_no", sa.String(16), nullable=True),
        _fk("issued_to_id", "employees"),
        _fk("department_id", "departments"),
        _fk("by_id", "employees", nullable=False),
        sa.Column("reason", sa.String(300), nullable=True),
        sa.Column("at", sa.DateTime, nullable=False),
        sa.CheckConstraint("kind NOT IN ('issue', 'return') OR request_line_id IS NOT NULL",
                           name="ck_supply_ledger_request_line"),
    )
    _ix("supply_ledger", "id", "request_id", "order_id")
    op.create_index("ix_supply_ledger_store_item", "supply_ledger", ["store_id", "item_id", "id"])
    op.create_index("ix_supply_ledger_kind_at", "supply_ledger", ["kind", "at"])

    if op.get_bind().dialect.name == "postgresql":
        op.execute(APPEND_ONLY)


def downgrade():
    if op.get_bind().dialect.name == "postgresql":
        op.execute(DROP_APPEND_ONLY)
    for t in ("supply_ledger", "supply_staff", "supply_budgets", "supply_order_counters", "supply_order_lines",
              "supply_orders", "supply_adjustments", "supply_request_lines", "supply_requests", "supply_stock_levels",
              "supply_stores", "supply_items", "supply_suppliers", "supply_categories"):
        op.drop_table(t)
