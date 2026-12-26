"""
§66 phase 10 (roadmap §76): supplies: catalogue, stores, the stock ledger, requests, counts, orders and budgets.

  SupplyCategory       shared by every company (Stationery, Pantry, ...)
  SupplySupplier       a company's supplier, with its lead time
  SupplyItem           a company's catalogue item: unit, pack size (the order multiple), price, supplier
  SupplyStore          a store at a site, with the department its orders are charged to
  SupplyStockLevel     a store x item: reorder point, safety stock, max level; locked by every movement
  SupplyLedger         append-only movements: on hand, value and average cost are sums (ADR 0013)
  SupplyRequest(Line)  an employee's request: manager -> store; issued in part or whole, the rest back-ordered
  SupplyAdjustment     a count difference, a loss or a find; above the company limit it waits for a buyer
  SupplyOrder(Line)    suggested by the app or raised by a storekeeper; approved by a buyer within the budget
  SupplyOrderCounter   order numbers per company and year, under a row lock
  SupplyBudget         per company, department and month
  SupplyStaff          a storekeeper per store, a buyer per company (never both in one company)

No column is named employee_id except SupplyStaff's (org_scope would scope the others by person). Nothing points
back at ledger rows, so a delete reaches the foreign key (409), never the append-only trigger.
"""
from datetime import datetime

from sqlalchemy import (JSON, Boolean, CheckConstraint, Column, Date, DateTime, ForeignKey, Index, Integer, Numeric,
                        String, UniqueConstraint, text)
from sqlalchemy.orm import relationship

from app.core.database import Base

QTY = Numeric(14, 3)
MONEY = Numeric(16, 3)
COST = Numeric(16, 4)

UNITS = ("piece", "box", "pack", "packet", "ream", "roll", "bottle", "can", "litre", "kg", "pair", "set", "carton")
LEDGER_KINDS = ("opening", "receipt", "issue", "return", "transfer_out", "transfer_in", "adjustment")
REQUEST_STATUSES = ("submitted", "approved", "rejected", "partly_issued", "issued", "cancelled")
LINE_STATUSES = ("open", "done", "cancelled")
ADJUST_KINDS = ("count", "damaged", "expired", "lost", "found", "other")
ADJUST_STATUSES = ("posted", "waiting", "rejected")
ORDER_STATUSES = ("suggested", "approved", "part_received", "received", "closed", "rejected", "cancelled")
ORDER_SOURCES = ("reorder", "forecast", "manual")
ROLES = ("storekeeper", "buyer")
DEFAULT_CATEGORIES = ("Stationery", "Pantry", "Cleaning", "Printer and IT Consumables", "Safety and PPE", "First Aid")


class SupplyCategory(Base):
    __tablename__ = "supply_categories"

    id         = Column(Integer, primary_key=True, index=True)
    name       = Column(String(60), nullable=False, unique=True)
    sort       = Column(Integer, nullable=False, default=0)
    is_active  = Column(Boolean, nullable=False, default=True)
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)


class SupplySupplier(Base):
    __tablename__ = "supply_suppliers"
    __table_args__ = (UniqueConstraint("entity_id", "name", name="uq_supply_supplier_name"),)

    id             = Column(Integer, primary_key=True, index=True)
    entity_id      = Column(Integer, ForeignKey("legal_entities.id"), nullable=False, index=True)
    name           = Column(String(120), nullable=False)
    contact        = Column(String(120), nullable=True)
    email          = Column(String(200), nullable=True)
    phone          = Column(String(40), nullable=True)
    lead_time_days = Column(Integer, nullable=False, default=7)
    is_active      = Column(Boolean, nullable=False, default=True)
    created_at     = Column(DateTime, nullable=False, default=datetime.utcnow)


class SupplyItem(Base):
    __tablename__ = "supply_items"
    __table_args__ = (UniqueConstraint("entity_id", "code", name="uq_supply_item_code"),)

    id              = Column(Integer, primary_key=True, index=True)
    entity_id       = Column(Integer, ForeignKey("legal_entities.id"), nullable=False, index=True)
    code            = Column(String(30), nullable=False)
    name            = Column(String(120), nullable=False)
    category_id     = Column(Integer, ForeignKey("supply_categories.id", ondelete="SET NULL"), nullable=True, index=True)
    unit            = Column(String(12), nullable=False, default="piece")
    pack_size       = Column(QTY, nullable=False, default=1)
    price           = Column(COST, nullable=False, default=0)          # expected unit price, company currency
    supplier_id     = Column(Integer, ForeignKey("supply_suppliers.id", ondelete="SET NULL"), nullable=True)
    lead_time_days  = Column(Integer, nullable=True)                   # empty: the supplier's
    requestable     = Column(Boolean, nullable=False, default=True)    # employees may ask for it
    max_per_request = Column(QTY, nullable=True)
    is_active       = Column(Boolean, nullable=False, default=True)
    created_by      = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    created_at      = Column(DateTime, nullable=False, default=datetime.utcnow)
    updated_at      = Column(DateTime, nullable=False, default=datetime.utcnow, onupdate=datetime.utcnow)


class SupplyStore(Base):
    __tablename__ = "supply_stores"
    __table_args__ = (UniqueConstraint("location_id", "name", name="uq_supply_store_name"),
                      Index("uq_supply_store_default", "location_id", unique=True,
                            postgresql_where=text("is_default"), sqlite_where=text("is_default = 1")))

    id            = Column(Integer, primary_key=True, index=True)
    location_id   = Column(Integer, ForeignKey("locations.id"), nullable=False, index=True)
    name          = Column(String(100), nullable=False)
    code          = Column(String(20), nullable=True)
    department_id = Column(Integer, ForeignKey("departments.id", ondelete="SET NULL"), nullable=True)   # orders' budget
    is_default    = Column(Boolean, nullable=False, default=False)     # the site's store for requests
    is_active     = Column(Boolean, nullable=False, default=True)
    created_by    = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    created_at    = Column(DateTime, nullable=False, default=datetime.utcnow)


class SupplyStockLevel(Base):
    __tablename__ = "supply_stock_levels"
    __table_args__ = (UniqueConstraint("store_id", "item_id", name="uq_supply_stock_level"),)

    id               = Column(Integer, primary_key=True, index=True)
    store_id         = Column(Integer, ForeignKey("supply_stores.id", ondelete="CASCADE"), nullable=False, index=True)
    item_id          = Column(Integer, ForeignKey("supply_items.id", ondelete="CASCADE"), nullable=False, index=True)
    reorder_point    = Column(QTY, nullable=True)
    safety_stock     = Column(QTY, nullable=True)                     # empty: daily use x lead time
    max_level        = Column(QTY, nullable=True)                     # empty: overstock months x forecast
    suppressed_until = Column(DateTime, nullable=True)                # a rejected suggestion: not again before
    updated_by       = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    updated_at       = Column(DateTime, nullable=True)


class SupplyRequest(Base):
    __tablename__ = "supply_requests"
    __table_args__ = (Index("ix_supply_requests_store_status", "store_id", "status"),
                      Index("ix_supply_requests_approver_status", "approver_id", "status"))

    id            = Column(Integer, primary_key=True, index=True)
    requester_id  = Column(Integer, ForeignKey("employees.id"), nullable=False, index=True)
    store_id      = Column(Integer, ForeignKey("supply_stores.id"), nullable=False)
    department_id = Column(Integer, ForeignKey("departments.id"), nullable=True)   # the requester's, when sent
    status        = Column(String(14), nullable=False, default="submitted")
    note          = Column(String(300), nullable=True)
    approver_id   = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)   # null: no manager
    decided_by    = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    decided_at    = Column(DateTime, nullable=True)
    decision_note = Column(String(300), nullable=True)
    submitted_at  = Column(DateTime, nullable=False, default=datetime.utcnow)
    issued_at     = Column(DateTime, nullable=True)                   # the last line done
    reminded_at   = Column(DateTime, nullable=True)

    lines = relationship("SupplyRequestLine", back_populates="request", cascade="all, delete-orphan",
                         order_by="SupplyRequestLine.id")


class SupplyRequestLine(Base):
    __tablename__ = "supply_request_lines"

    id            = Column(Integer, primary_key=True, index=True)
    request_id    = Column(Integer, ForeignKey("supply_requests.id", ondelete="CASCADE"), nullable=False, index=True)
    item_id       = Column(Integer, ForeignKey("supply_items.id"), nullable=False, index=True)
    qty_requested = Column(QTY, nullable=False)
    qty_approved  = Column(QTY, nullable=True)
    qty_issued    = Column(QTY, nullable=False, default=0)
    qty_returned  = Column(QTY, nullable=False, default=0)
    status        = Column(String(10), nullable=False, default="open")
    cancel_reason = Column(String(300), nullable=True)

    request = relationship("SupplyRequest", back_populates="lines")


class SupplyAdjustment(Base):
    __tablename__ = "supply_adjustments"
    __table_args__ = (Index("ix_supply_adjustments_store_status", "store_id", "status"),)

    id            = Column(Integer, primary_key=True, index=True)
    store_id      = Column(Integer, ForeignKey("supply_stores.id"), nullable=False)
    item_id       = Column(Integer, ForeignKey("supply_items.id"), nullable=False, index=True)
    kind          = Column(String(10), nullable=False, default="count")
    counted_at    = Column(DateTime, nullable=True)                   # a count: when it was counted (UTC)
    book_qty      = Column(QTY, nullable=True)                        # the ledger's at that time
    counted_qty   = Column(QTY, nullable=True)
    qty           = Column(QTY, nullable=False)                       # the change (+/-)
    unit_cost     = Column(COST, nullable=False, default=0)
    value         = Column(MONEY, nullable=False, default=0)
    reason        = Column(String(300), nullable=False)
    status        = Column(String(10), nullable=False, default="posted")
    raised_by     = Column(Integer, ForeignKey("employees.id"), nullable=False)
    raised_at     = Column(DateTime, nullable=False, default=datetime.utcnow)
    decided_by    = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    decided_at    = Column(DateTime, nullable=True)
    decision_note = Column(String(300), nullable=True)


class SupplyOrder(Base):
    __tablename__ = "supply_orders"
    __table_args__ = (UniqueConstraint("entity_id", "number", name="uq_supply_order_number"),)

    id               = Column(Integer, primary_key=True, index=True)
    entity_id        = Column(Integer, ForeignKey("legal_entities.id"), nullable=False, index=True)
    store_id         = Column(Integer, ForeignKey("supply_stores.id"), nullable=False, index=True)
    supplier_id      = Column(Integer, ForeignKey("supply_suppliers.id", ondelete="SET NULL"), nullable=True)
    number           = Column(String(20), nullable=True)              # PO-2027-0001, at approval
    status           = Column(String(14), nullable=False, default="suggested", index=True)
    source           = Column(String(10), nullable=False, default="reorder")
    department_id    = Column(Integer, ForeignKey("departments.id", ondelete="SET NULL"), nullable=True)
    currency         = Column(String(3), nullable=False)
    total            = Column(MONEY, nullable=False, default=0)
    raised_by        = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)  # null: the app
    raised_at        = Column(DateTime, nullable=False, default=datetime.utcnow)
    approved_by      = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    approved_at      = Column(DateTime, nullable=True)
    budget_month     = Column(Date, nullable=True)
    budget_amount    = Column(MONEY, nullable=True)                   # what it was approved against
    committed_before = Column(MONEY, nullable=True)
    expected_date    = Column(Date, nullable=True)
    note             = Column(String(300), nullable=True)
    decision_note    = Column(String(300), nullable=True)
    closed_by        = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    closed_at        = Column(DateTime, nullable=True)

    lines = relationship("SupplyOrderLine", back_populates="order", cascade="all, delete-orphan",
                         order_by="SupplyOrderLine.id")


class SupplyOrderLine(Base):
    __tablename__ = "supply_order_lines"

    id           = Column(Integer, primary_key=True, index=True)
    order_id     = Column(Integer, ForeignKey("supply_orders.id", ondelete="CASCADE"), nullable=False, index=True)
    item_id      = Column(Integer, ForeignKey("supply_items.id"), nullable=False, index=True)
    qty          = Column(QTY, nullable=False)
    price        = Column(COST, nullable=False, default=0)
    qty_received = Column(QTY, nullable=False, default=0)
    why          = Column(String(300), nullable=True)
    basis        = Column(JSON, nullable=True)                        # the inputs it was worked out from
    edited_by    = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)

    order = relationship("SupplyOrder", back_populates="lines")


class SupplyOrderCounter(Base):
    __tablename__ = "supply_order_counters"
    __table_args__ = (UniqueConstraint("entity_id", "year", name="uq_supply_order_counter"),)

    id        = Column(Integer, primary_key=True, index=True)
    entity_id = Column(Integer, ForeignKey("legal_entities.id", ondelete="CASCADE"), nullable=False)
    year      = Column(Integer, nullable=False)
    last      = Column(Integer, nullable=False, default=0)


class SupplyBudget(Base):
    __tablename__ = "supply_budgets"
    __table_args__ = (UniqueConstraint("entity_id", "department_id", "month", name="uq_supply_budget"),)

    id            = Column(Integer, primary_key=True, index=True)
    entity_id     = Column(Integer, ForeignKey("legal_entities.id", ondelete="CASCADE"), nullable=False, index=True)
    department_id = Column(Integer, ForeignKey("departments.id", ondelete="CASCADE"), nullable=False)
    month         = Column(Date, nullable=False)                      # the month's first day
    amount        = Column(MONEY, nullable=False)
    set_by        = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    set_at        = Column(DateTime, nullable=False, default=datetime.utcnow)


class SupplyStaff(Base):
    __tablename__ = "supply_staff"
    __table_args__ = (
        CheckConstraint("(role = 'storekeeper' AND store_id IS NOT NULL AND entity_id IS NULL) OR "
                        "(role = 'buyer' AND entity_id IS NOT NULL AND store_id IS NULL)", name="ck_supply_staff_role"),
        Index("uq_supply_staff_store", "employee_id", "store_id", unique=True,
              postgresql_where=text("store_id IS NOT NULL"), sqlite_where=text("store_id IS NOT NULL")),
        Index("uq_supply_staff_entity", "employee_id", "entity_id", unique=True,
              postgresql_where=text("entity_id IS NOT NULL"), sqlite_where=text("entity_id IS NOT NULL")),
    )

    id          = Column(Integer, primary_key=True, index=True)
    employee_id = Column(Integer, ForeignKey("employees.id", ondelete="CASCADE"), nullable=False, index=True)
    role        = Column(String(12), nullable=False)
    store_id    = Column(Integer, ForeignKey("supply_stores.id", ondelete="CASCADE"), nullable=True)
    entity_id   = Column(Integer, ForeignKey("legal_entities.id", ondelete="CASCADE"), nullable=True)
    granted_by  = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    granted_at  = Column(DateTime, nullable=False, default=datetime.utcnow)


class SupplyLedger(Base):
    """Append-only (ADR 0013): no route updates or deletes a row; PostgreSQL refuses it (trigger, runtime login)."""
    __tablename__ = "supply_ledger"
    __table_args__ = (
        CheckConstraint("kind NOT IN ('issue', 'return') OR request_line_id IS NOT NULL",
                        name="ck_supply_ledger_request_line"),
        Index("ix_supply_ledger_store_item", "store_id", "item_id", "id"),
        Index("ix_supply_ledger_kind_at", "kind", "at"),
    )

    id              = Column(Integer, primary_key=True, index=True)
    store_id        = Column(Integer, ForeignKey("supply_stores.id"), nullable=False)
    item_id         = Column(Integer, ForeignKey("supply_items.id"), nullable=False)
    kind            = Column(String(12), nullable=False)
    qty             = Column(QTY, nullable=False)                     # signed
    unit_cost       = Column(COST, nullable=False)
    value           = Column(MONEY, nullable=False)                   # signed
    currency        = Column(String(3), nullable=False)
    request_id      = Column(Integer, ForeignKey("supply_requests.id"), nullable=True, index=True)
    request_line_id = Column(Integer, ForeignKey("supply_request_lines.id"), nullable=True)
    order_id        = Column(Integer, ForeignKey("supply_orders.id"), nullable=True, index=True)
    order_line_id   = Column(Integer, ForeignKey("supply_order_lines.id"), nullable=True)
    adjustment_id   = Column(Integer, ForeignKey("supply_adjustments.id"), nullable=True)
    transfer_no     = Column(String(16), nullable=True)               # the two rows of one transfer
    issued_to_id    = Column(Integer, ForeignKey("employees.id"), nullable=True)
    department_id   = Column(Integer, ForeignKey("departments.id"), nullable=True)    # charged (the requester's)
    by_id           = Column(Integer, ForeignKey("employees.id"), nullable=False)
    reason          = Column(String(300), nullable=True)
    at              = Column(DateTime, nullable=False, default=datetime.utcnow)
