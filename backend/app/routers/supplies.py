"""
§76 (§66 phase 10): Supplies. The rules are in services/supplies_*.py; who may do what in supplies_access.

  everyone       /me, /stores, /catalogue, /requests (send, mine, one, cancel)
  managers       /team-requests, /requests/{id}/approve|reject
  storekeepers   /issue-queue, /requests/{id}/issue, /request-lines/{id}/return|cancel, /transfers, /count-sheet.xlsx,
                 /counts, /adjustments, /opening-stock/check|apply, /orders (by hand), /orders/{id}/receive
  buyers         /orders/{id}/approve|reject|cancel|close|move-lines, /adjustments/{id}/approve|reject, /budgets,
                 /items, /suppliers, /categories
  readers        /stock, /stock-levels, /ledger(.xlsx), /orders, /forecast(.xlsx), /reports/{kind}(.xlsx)
  HR             /setup, /setup/stores, /setup/staff, /setup/settings, /setup/categories/defaults
"""
from datetime import date
from typing import Literal, Optional

from fastapi import APIRouter, Depends, File, Form, Request, Response, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.dependencies import get_current_user, require_admin
from app.models.employee import Employee
from app.models.supplies import ADJUST_KINDS, UNITS
from app.services import supplies_catalogue as cat
from app.services import supplies_forecast as fc
from app.services import supplies_orders as orders
from app.services import supplies_reports as reports
from app.services import supplies_requests as reqs
from app.services import supplies_stock as stock
from app.services.excel import XLSX

router = APIRouter(prefix="/supplies", tags=["Supplies"])
QTY = Field(..., gt=0, le=1_000_000)


def _file(data: bytes, name: str, media: str = XLSX) -> Response:
    return Response(data, media_type=media, headers={"Content-Disposition": f'attachment; filename="{name}"',
                                                     "Cache-Control": "no-store"})


# ─────────────────────────────────────────────────────────────── everyone

class LineIn(BaseModel):
    item_id: int
    qty: float = QTY


class RequestIn(BaseModel):
    store_id: Optional[int] = None
    note: Optional[str] = Field(None, max_length=300)
    lines: list[LineIn] = Field(..., min_length=1, max_length=100)


class DecideLine(BaseModel):
    id: int
    qty: float = Field(..., ge=0, le=1_000_000)


class ApproveIn(BaseModel):
    lines: Optional[list[DecideLine]] = Field(None, max_length=100)
    note: Optional[str] = Field(None, max_length=300)


class NoteIn(BaseModel):
    note: Optional[str] = Field(None, max_length=300)


@router.get("/me")
def me(db: Session = Depends(get_db), user: Employee = Depends(get_current_user)):
    return cat.me(db, user)


@router.get("/stores")
def stores(db: Session = Depends(get_db), user: Employee = Depends(get_current_user)):
    return reqs.stores(db, user)


@router.get("/catalogue")
def catalogue(store_id: Optional[int] = None, q: Optional[str] = None, category_id: Optional[int] = None,
              db: Session = Depends(get_db), user: Employee = Depends(get_current_user)):
    return reqs.catalogue(db, user, store_id, q, category_id)


@router.get("/requests")
def my_requests(db: Session = Depends(get_db), user: Employee = Depends(get_current_user)):
    return reqs.mine(db, user)


@router.post("/requests", status_code=201)
def send(body: RequestIn, request: Request, db: Session = Depends(get_db), user: Employee = Depends(get_current_user)):
    return reqs.send(db, user, body.model_dump(), request)


@router.get("/requests/{request_id}")
def one_request(request_id: int, db: Session = Depends(get_db), user: Employee = Depends(get_current_user)):
    return reqs.view(db, user, request_id)


@router.post("/requests/{request_id}/cancel")
def cancel_request(request_id: int, request: Request, db: Session = Depends(get_db),
                   user: Employee = Depends(get_current_user)):
    return reqs.cancel(db, user, request_id, request)


# ─────────────────────────────────────────────────────────────── managers

@router.get("/team-requests")
def team_requests(status: Optional[str] = None, db: Session = Depends(get_db),
                  user: Employee = Depends(get_current_user)):
    return reqs.team(db, user, status)


@router.post("/requests/{request_id}/approve")
def approve_request(request_id: int, request: Request, body: ApproveIn = ApproveIn(), db: Session = Depends(get_db),
                    user: Employee = Depends(get_current_user)):
    return reqs.approve(db, user, request_id, [x.model_dump() for x in body.lines] if body.lines else None, body.note,
                        request)


@router.post("/requests/{request_id}/reject")
def reject_request(request_id: int, request: Request, body: NoteIn = NoteIn(), db: Session = Depends(get_db),
                   user: Employee = Depends(get_current_user)):
    return reqs.reject(db, user, request_id, body.note, request)


# ─────────────────────────────────────────────────────────────── storekeepers

class IssueIn(BaseModel):
    lines: list[DecideLine] = Field(..., min_length=1, max_length=100)


class ReturnIn(BaseModel):
    qty: float = QTY
    reason: str = Field(..., min_length=1, max_length=300)


class ReasonIn(BaseModel):
    reason: str = Field(..., min_length=1, max_length=300)


class TransferIn(BaseModel):
    from_store_id: int
    to_store_id: int
    lines: list[LineIn] = Field(..., min_length=1, max_length=200)
    note: Optional[str] = Field(None, max_length=300)


class CountLine(BaseModel):
    item_id: int
    counted: float = Field(..., ge=0, le=10_000_000)
    reason: Optional[str] = Field(None, max_length=300)


class CountIn(BaseModel):
    store_id: int
    counted_at: Optional[str] = Field(None, max_length=40)
    lines: list[CountLine] = Field(..., min_length=1, max_length=2000)


class AdjustIn(BaseModel):
    store_id: int
    item_id: int
    qty: float = Field(..., ge=-1_000_000, le=1_000_000)
    kind: Literal[tuple(k for k in ADJUST_KINDS if k != "count")] = "other"
    reason: str = Field(..., min_length=1, max_length=300)


@router.get("/issue-queue")
def issue_queue(store_id: Optional[int] = None, db: Session = Depends(get_db),
                user: Employee = Depends(get_current_user)):
    return reqs.issue_queue(db, user, store_id)


@router.post("/requests/{request_id}/issue")
def issue(request_id: int, body: IssueIn, request: Request, db: Session = Depends(get_db),
          user: Employee = Depends(get_current_user)):
    return reqs.issue(db, user, request_id, [x.model_dump() for x in body.lines], request)


@router.post("/request-lines/{line_id}/return")
def return_line(line_id: int, body: ReturnIn, request: Request, db: Session = Depends(get_db),
                user: Employee = Depends(get_current_user)):
    return reqs.return_line(db, user, line_id, body.qty, body.reason, request)


@router.post("/request-lines/{line_id}/cancel")
def cancel_line(line_id: int, body: ReasonIn, request: Request, db: Session = Depends(get_db),
                user: Employee = Depends(get_current_user)):
    return reqs.cancel_line(db, user, line_id, body.reason, request)


@router.post("/transfers", status_code=201)
def transfer(body: TransferIn, request: Request, db: Session = Depends(get_db),
             user: Employee = Depends(get_current_user)):
    return stock.transfer(db, user, body.model_dump(), request)


@router.get("/count-sheet.xlsx")
def count_sheet(store_id: int, db: Session = Depends(get_db), user: Employee = Depends(get_current_user)):
    data, name = stock.count_sheet(db, user, store_id)
    return _file(data, name)


@router.post("/counts", status_code=201)
def count(body: CountIn, request: Request, db: Session = Depends(get_db), user: Employee = Depends(get_current_user)):
    return stock.count(db, user, body.model_dump(), request)


@router.post("/adjustments", status_code=201)
def adjust(body: AdjustIn, request: Request, db: Session = Depends(get_db), user: Employee = Depends(get_current_user)):
    return stock.adjust(db, user, body.model_dump(), request)


@router.get("/adjustments")
def adjustments(status: Optional[str] = None, store_id: Optional[int] = None, db: Session = Depends(get_db),
                user: Employee = Depends(get_current_user)):
    return stock.adjustments(db, user, status, store_id)


@router.post("/adjustments/{adj_id}/approve")
def approve_adjustment(adj_id: int, request: Request, body: NoteIn = NoteIn(), db: Session = Depends(get_db),
                       user: Employee = Depends(get_current_user)):
    return stock.decide_adjustment(db, user, adj_id, True, body.note, request)


@router.post("/adjustments/{adj_id}/reject")
def reject_adjustment(adj_id: int, request: Request, body: NoteIn = NoteIn(), db: Session = Depends(get_db),
                      user: Employee = Depends(get_current_user)):
    return stock.decide_adjustment(db, user, adj_id, False, body.note, request)


@router.post("/opening-stock/check")
async def opening_check(request: Request, store_id: int = Form(...), file: UploadFile = File(...),
                        db: Session = Depends(get_db), user: Employee = Depends(get_current_user)):
    return stock.opening_check(db, user, store_id, await file.read(stock.MAX_SHEET + 1))


@router.post("/opening-stock/apply")
async def opening_apply(request: Request, store_id: int = Form(...), file: UploadFile = File(...),
                        db: Session = Depends(get_db), user: Employee = Depends(get_current_user)):
    return stock.opening_apply(db, user, store_id, await file.read(stock.MAX_SHEET + 1), request)


# ─────────────────────────────────────────────────────────────── stock and ledger

class LevelsIn(BaseModel):
    reorder_point: Optional[float] = Field(None, ge=0, le=10_000_000)
    safety_stock: Optional[float] = Field(None, ge=0, le=10_000_000)
    max_level: Optional[float] = Field(None, ge=0, le=10_000_000)


@router.get("/stock")
def stock_view(store_id: int, db: Session = Depends(get_db), user: Employee = Depends(get_current_user)):
    return stock.stock_view(db, user, store_id)


@router.put("/stock-levels/{store_id}/{item_id}")
def set_levels(store_id: int, item_id: int, body: LevelsIn, request: Request, db: Session = Depends(get_db),
               user: Employee = Depends(get_current_user)):
    return stock.set_levels(db, user, store_id, item_id, body.model_dump(exclude_unset=True), request)


@router.get("/ledger.xlsx")
def ledger_xlsx(store_id: Optional[int] = None, item_id: Optional[int] = None, kind: Optional[str] = None,
                day_from: Optional[date] = None, day_to: Optional[date] = None, db: Session = Depends(get_db),
                user: Employee = Depends(get_current_user)):
    rows = stock.ledger_rows(db, user, store_id, item_id, kind, day_from, day_to, limit=5000)
    return _file(stock.ledger_xlsx(rows), "supplies-ledger.xlsx")


@router.get("/ledger")
def ledger(store_id: Optional[int] = None, item_id: Optional[int] = None, kind: Optional[str] = None,
           day_from: Optional[date] = None, day_to: Optional[date] = None, db: Session = Depends(get_db),
           user: Employee = Depends(get_current_user)):
    return stock.ledger_rows(db, user, store_id, item_id, kind, day_from, day_to)


# ─────────────────────────────────────────────────────────────── orders and budgets

class OrderLineIn(BaseModel):
    id: Optional[int] = None
    item_id: Optional[int] = None
    qty: float = QTY
    price: Optional[float] = Field(None, ge=0, le=100_000_000)


class OrderIn(BaseModel):
    store_id: int
    supplier_id: Optional[int] = None
    expected_date: Optional[date] = None
    note: Optional[str] = Field(None, max_length=300)
    lines: list[OrderLineIn] = Field(..., min_length=1, max_length=200)


class OrderEdit(BaseModel):
    supplier_id: Optional[int] = None
    department_id: Optional[int] = None
    expected_date: Optional[date] = None
    note: Optional[str] = Field(None, max_length=300)
    lines: Optional[list[OrderLineIn]] = Field(None, max_length=200)


class MoveIn(BaseModel):
    line_ids: list[int] = Field(..., min_length=1, max_length=200)
    supplier_id: int


class ReceiveLine(BaseModel):
    id: int
    qty: float = Field(..., ge=0, le=1_000_000)


class ReceiveIn(BaseModel):
    lines: list[ReceiveLine] = Field(..., min_length=1, max_length=200)
    delivery_note: Optional[str] = Field(None, max_length=100)


class BudgetIn(BaseModel):
    entity_id: int
    department_id: int
    months: list[str] = Field(..., min_length=1, max_length=24)
    amount: Optional[float] = Field(None, ge=0, le=1_000_000_000)


@router.get("/orders")
def list_orders(status: Optional[str] = None, store_id: Optional[int] = None, db: Session = Depends(get_db),
                user: Employee = Depends(get_current_user)):
    return orders.orders(db, user, status, store_id)


@router.post("/orders", status_code=201)
def new_order(body: OrderIn, request: Request, db: Session = Depends(get_db), user: Employee = Depends(get_current_user)):
    return orders.create_order(db, user, body.model_dump(), request)


@router.get("/orders/{order_id}.pdf")
def order_pdf(order_id: int, db: Session = Depends(get_db), user: Employee = Depends(get_current_user)):
    data, name = orders.order_pdf(db, user, order_id)
    return _file(data, name, "application/pdf")


@router.get("/orders/{order_id}")
def one_order(order_id: int, db: Session = Depends(get_db), user: Employee = Depends(get_current_user)):
    return orders.order_view(db, user, order_id)


@router.put("/orders/{order_id}")
def edit_order(order_id: int, body: OrderEdit, request: Request, db: Session = Depends(get_db),
               user: Employee = Depends(get_current_user)):
    data = body.model_dump(exclude_unset=True)
    if body.lines is not None:
        data["lines"] = [x.model_dump() for x in body.lines]
    return orders.edit_order(db, user, order_id, data, request)


@router.post("/orders/{order_id}/move-lines")
def move_lines(order_id: int, body: MoveIn, request: Request, db: Session = Depends(get_db),
               user: Employee = Depends(get_current_user)):
    return orders.move_lines(db, user, order_id, body.line_ids, body.supplier_id, request)


@router.post("/orders/{order_id}/approve")
def approve_order(order_id: int, request: Request, db: Session = Depends(get_db),
                  user: Employee = Depends(get_current_user)):
    return orders.approve(db, user, order_id, request)


@router.post("/orders/{order_id}/reject")
def reject_order(order_id: int, request: Request, body: NoteIn = NoteIn(), db: Session = Depends(get_db),
                 user: Employee = Depends(get_current_user)):
    return orders.reject(db, user, order_id, body.note, request)


@router.post("/orders/{order_id}/cancel")
def cancel_order(order_id: int, request: Request, body: NoteIn = NoteIn(), db: Session = Depends(get_db),
                 user: Employee = Depends(get_current_user)):
    return orders.cancel(db, user, order_id, body.note, request)


@router.post("/orders/{order_id}/close")
def close_order(order_id: int, request: Request, body: NoteIn = NoteIn(), db: Session = Depends(get_db),
                user: Employee = Depends(get_current_user)):
    return orders.close(db, user, order_id, body.note, request)


@router.post("/orders/{order_id}/receive")
def receive(order_id: int, body: ReceiveIn, request: Request, db: Session = Depends(get_db),
            user: Employee = Depends(get_current_user)):
    return orders.receive(db, user, order_id, [x.model_dump() for x in body.lines], body.delivery_note, request)


@router.get("/budgets")
def budgets(entity_id: int, year: Optional[int] = None, db: Session = Depends(get_db),
            user: Employee = Depends(get_current_user)):
    return orders.budgets(db, user, entity_id, year or date.today().year)


@router.put("/budgets")
def save_budget(body: BudgetIn, request: Request, db: Session = Depends(get_db),
                user: Employee = Depends(get_current_user)):
    return orders.save_budget(db, user, body.model_dump(), request)


# ─────────────────────────────────────────────────────────────── forecast and reports

class SuggestIn(BaseModel):
    store_id: int
    item_ids: Optional[list[int]] = Field(None, max_length=2000)


@router.get("/forecast.xlsx")
def forecast_xlsx(store_id: int, db: Session = Depends(get_db), user: Employee = Depends(get_current_user)):
    return _file(fc.forecast_xlsx(fc.forecast_view(db, user, store_id)), "supplies-forecast.xlsx")


@router.get("/forecast")
def forecast(store_id: int, db: Session = Depends(get_db), user: Employee = Depends(get_current_user)):
    return fc.forecast_view(db, user, store_id)


@router.post("/forecast/suggest")
def suggest(body: SuggestIn, request: Request, db: Session = Depends(get_db),
            user: Employee = Depends(get_current_user)):
    return fc.suggest(db, user, body.store_id, body.item_ids, request)


@router.get("/reports/{kind}.xlsx")
def report_xlsx(kind: str, entity_id: Optional[int] = None, store_id: Optional[int] = None,
                day_from: Optional[date] = None, day_to: Optional[date] = None, db: Session = Depends(get_db),
                user: Employee = Depends(get_current_user)):
    data = reports.report(db, user, kind, entity_id=entity_id, store_id=store_id, day_from=day_from, day_to=day_to)
    return _file(reports.report_xlsx(kind, data), f"supplies-{kind}.xlsx")


@router.get("/reports/{kind}")
def report(kind: str, entity_id: Optional[int] = None, store_id: Optional[int] = None,
           day_from: Optional[date] = None, day_to: Optional[date] = None, db: Session = Depends(get_db),
           user: Employee = Depends(get_current_user)):
    return reports.report(db, user, kind, entity_id=entity_id, store_id=store_id, day_from=day_from, day_to=day_to)


# ─────────────────────────────────────────────────────────────── catalogue (buyers and HR)

class CategoryIn(BaseModel):
    name: Optional[str] = Field(None, min_length=1, max_length=60)
    sort: Optional[int] = Field(None, ge=0, le=10000)
    is_active: Optional[bool] = None


class SupplierIn(BaseModel):
    entity_id: Optional[int] = None
    name: Optional[str] = Field(None, min_length=1, max_length=120)
    contact: Optional[str] = Field(None, max_length=120)
    email: Optional[str] = Field(None, max_length=200)
    phone: Optional[str] = Field(None, max_length=40)
    lead_time_days: Optional[int] = Field(None, ge=0, le=365)
    is_active: Optional[bool] = None


class ItemIn(BaseModel):
    entity_id: Optional[int] = None
    code: Optional[str] = Field(None, min_length=1, max_length=30)
    name: Optional[str] = Field(None, min_length=1, max_length=120)
    category_id: Optional[int] = None
    unit: Optional[Literal[UNITS]] = None
    pack_size: Optional[float] = Field(None, gt=0, le=100_000)
    price: Optional[float] = Field(None, ge=0, le=100_000_000)
    supplier_id: Optional[int] = None
    lead_time_days: Optional[int] = Field(None, ge=0, le=365)
    requestable: Optional[bool] = None
    max_per_request: Optional[float] = Field(None, gt=0, le=1_000_000)
    is_active: Optional[bool] = None


class CopyIn(BaseModel):
    from_entity_id: int
    to_entity_id: int


@router.get("/categories")
def categories(db: Session = Depends(get_db), user: Employee = Depends(get_current_user)):
    return cat.categories(db)


@router.post("/categories", status_code=201)
def new_category(body: CategoryIn, request: Request, db: Session = Depends(get_db),
                 user: Employee = Depends(get_current_user)):
    return cat.save_category(db, user, None, body.model_dump(exclude_unset=True), request)


@router.put("/categories/{cid}")
def edit_category(cid: int, body: CategoryIn, request: Request, db: Session = Depends(get_db),
                  user: Employee = Depends(get_current_user)):
    return cat.save_category(db, user, cid, body.model_dump(exclude_unset=True), request)


@router.get("/suppliers")
def suppliers(entity_id: int, db: Session = Depends(get_db), user: Employee = Depends(get_current_user)):
    return cat.suppliers(db, user, entity_id)


@router.post("/suppliers", status_code=201)
def new_supplier(body: SupplierIn, request: Request, db: Session = Depends(get_db),
                 user: Employee = Depends(get_current_user)):
    return cat.save_supplier(db, user, None, body.model_dump(exclude_unset=True), request)


@router.put("/suppliers/{sid}")
def edit_supplier(sid: int, body: SupplierIn, request: Request, db: Session = Depends(get_db),
                  user: Employee = Depends(get_current_user)):
    return cat.save_supplier(db, user, sid, body.model_dump(exclude_unset=True), request)


@router.get("/items")
def items(entity_id: int, q: Optional[str] = None, active: Optional[bool] = None, db: Session = Depends(get_db),
          user: Employee = Depends(get_current_user)):
    return cat.items(db, user, entity_id, q, active)


@router.post("/items/copy")
def copy_items(body: CopyIn, request: Request, db: Session = Depends(get_db), user: Employee = Depends(get_current_user)):
    return cat.copy_items(db, user, body.from_entity_id, body.to_entity_id, request)


@router.post("/items", status_code=201)
def new_item(body: ItemIn, request: Request, db: Session = Depends(get_db), user: Employee = Depends(get_current_user)):
    return cat.save_item(db, user, None, body.model_dump(exclude_unset=True), request)


@router.put("/items/{iid}")
def edit_item(iid: int, body: ItemIn, request: Request, db: Session = Depends(get_db),
              user: Employee = Depends(get_current_user)):
    return cat.save_item(db, user, iid, body.model_dump(exclude_unset=True), request)


# ─────────────────────────────────────────────────────────────── setup (HR)

class StoreIn(BaseModel):
    location_id: Optional[int] = None
    name: Optional[str] = Field(None, min_length=1, max_length=100)
    code: Optional[str] = Field(None, max_length=20)
    department_id: Optional[int] = None
    is_default: Optional[bool] = None
    is_active: Optional[bool] = None


class StaffIn(BaseModel):
    employee_id: int
    role: Literal["storekeeper", "buyer"]
    store_id: Optional[int] = None
    entity_id: Optional[int] = None


class SettingsIn(BaseModel):
    adjust_limit: Optional[float] = Field(None, ge=0, le=100_000_000)
    overstock_months: Optional[int] = Field(None, ge=1, le=24)
    default_lead_days: Optional[int] = Field(None, ge=0, le=365)


@router.get("/setup")
def setup(db: Session = Depends(get_db), hr: Employee = Depends(require_admin)):
    return cat.setup_view(db, hr)


@router.post("/setup/stores", status_code=201)
def new_store(body: StoreIn, request: Request, db: Session = Depends(get_db), hr: Employee = Depends(require_admin)):
    return cat.save_store(db, hr, None, body.model_dump(exclude_unset=True), request)


@router.put("/setup/stores/{sid}")
def edit_store(sid: int, body: StoreIn, request: Request, db: Session = Depends(get_db),
               hr: Employee = Depends(require_admin)):
    return cat.save_store(db, hr, sid, body.model_dump(exclude_unset=True), request)


@router.post("/setup/staff", status_code=201)
def grant(body: StaffIn, request: Request, db: Session = Depends(get_db), hr: Employee = Depends(require_admin)):
    return cat.grant(db, hr, body.model_dump(), request)


@router.delete("/setup/staff/{staff_id}", status_code=204)
def revoke(staff_id: int, request: Request, db: Session = Depends(get_db), hr: Employee = Depends(require_admin)):
    cat.revoke(db, hr, staff_id, request)
    return Response(status_code=204)


@router.put("/setup/settings/{entity_id}")
def save_settings(entity_id: int, body: SettingsIn, request: Request, db: Session = Depends(get_db),
                  hr: Employee = Depends(require_admin)):
    return cat.save_settings(db, hr, entity_id, body.model_dump(exclude_unset=True), request)


@router.post("/setup/categories/defaults")
def default_categories(request: Request, db: Session = Depends(get_db), hr: Employee = Depends(require_admin)):
    return cat.default_categories(db, hr, request)
