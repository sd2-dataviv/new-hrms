import os

import httpx


BASE_URL = os.getenv("HR_API_BASE_URL", "http://localhost:8020/api")

# Generous default; some endpoints (payroll, document generation) are slow.
TIMEOUT = httpx.Timeout(60.0)


def _plain(detail) -> str:
    """42: a field error list as "login_time: Enter at least one time", not a raw JSON dump."""
    if not isinstance(detail, list):
        return str(detail)
    out = []
    for x in detail:
        if not isinstance(x, dict):
            out.append(str(x))
            continue
        where = ".".join(str(p) for p in (x.get("loc") or []) if p not in ("body", "query", "path"))
        msg = str(x.get("msg", "")).replace("Value error, ", "")
        out.append(f"{where}: {msg}" if where else msg)
    return "; ".join(out)


class HRClient:
    """Thin async wrapper over the HR REST API.

    Every method takes the caller's JWT and sends it as `Authorization:
    Bearer <token>`, so the API enforces the same auth as the web app. One
    method per endpoint; failures raise a readable `API error <code>` that the
    tool layer turns into the standard envelope.
    """

    def __init__(self, base_url: str = BASE_URL):
        self.base_url = base_url

    def _headers(self, access_token: str) -> dict:
        return {"Authorization": f"Bearer {access_token}"}

    @staticmethod
    def _check(response: httpx.Response):
        if response.is_success:
            return
        try:
            detail = _plain(response.json().get("detail", response.text))
        except Exception:
            detail = response.text
        raise Exception(
            f"API error {response.status_code} for "
            f"{response.request.method} {response.request.url}: {detail}"
        )

    async def _request(self, method: str, path: str, access_token: str, **kwargs):
        # Drop None query params — httpx serialises them as empty strings
        # (e.g. `manager_id=`) which then fail the API's int/enum validation.
        if kwargs.get("params"):
            kwargs["params"] = {k: v for k, v in kwargs["params"].items() if v is not None}
        async with httpx.AsyncClient(timeout=TIMEOUT) as client:
            response = await client.request(
                method,
                f"{self.base_url}{path}",
                headers=self._headers(access_token),
                **kwargs,
            )
        self._check(response)
        # 204 No Content (e.g. delete) has an empty body.
        if response.status_code == 204 or not response.content:
            return None
        return response.json()

    # ---------------------------------------------------------- employees --

    async def list_employees(self, access_token: str, include_inactive: bool = False):
        return await self._request(
            "GET", "/employees", access_token,
            params={"include_inactive": str(include_inactive).lower()},
        )

    async def get_employee(self, access_token: str, employee_id: int):
        return await self._request("GET", f"/employees/{employee_id}", access_token)

    async def create_employee(self, access_token: str, payload: dict):
        return await self._request("POST", "/employees", access_token, json=payload)

    async def update_employee(self, access_token: str, employee_id: int, payload: dict):
        return await self._request("PUT", f"/employees/{employee_id}", access_token, json=payload)

    async def delete_employee(self, access_token: str, employee_id: int):
        return await self._request("DELETE", f"/employees/{employee_id}", access_token)

    async def list_employee_documents(self, access_token: str, employee_id: int):
        return await self._request("GET", f"/employees/{employee_id}/documents", access_token)

    # --------------------------------------------------------- attendance --

    async def get_today_attendance(self, access_token: str):
        return await self._request("GET", "/attendance/today", access_token)

    async def get_daily_punches(self, access_token: str, day: str | None = None):
        params = {"date": day} if day else None
        return await self._request("GET", "/attendance/daily-punches", access_token, params=params)

    async def get_attendance_summary(self, access_token: str, employee_id: int):
        return await self._request("GET", f"/attendance/summary/{employee_id}", access_token)

    async def get_monthly_report(self, access_token: str, employee_id: int, month: int, year: int):
        return await self._request(
            "GET", f"/attendance/monthly-report/{employee_id}", access_token,
            params={"month": month, "year": year},
        )

    async def log_attendance(self, access_token: str, payload: dict):
        return await self._request("POST", "/attendance/log", access_token, json=payload)

    # ------------------------------------------------------------- leaves --

    async def request_leave(self, access_token: str, payload: dict):
        return await self._request("POST", "/leaves/request", access_token, json=payload)

    async def list_leave_types(self, access_token: str):
        return await self._request("GET", "/leaves/types", access_token)

    async def approve_leave(self, access_token: str, leave_id: int):
        return await self._request("PUT", f"/leaves/{leave_id}/approve", access_token)

    async def reject_leave(self, access_token: str, leave_id: int):
        return await self._request("PUT", f"/leaves/{leave_id}/reject", access_token)

    async def get_leave_balance(self, access_token: str, employee_id: int):
        return await self._request("GET", f"/leaves/balance/{employee_id}", access_token)

    async def get_leave_history(self, access_token: str, employee_id: int):
        return await self._request("GET", f"/leaves/history/{employee_id}", access_token)

    async def get_pending_leaves(self, access_token: str):
        return await self._request("GET", "/leaves/pending", access_token)

    # ------------------------------------------------------------ payroll --

    async def compute_payroll(self, access_token: str, employee_id: int, month: int, year: int, payload: dict):
        return await self._request(
            "POST", f"/payroll/compute/{employee_id}/{month}/{year}", access_token, json=payload,
        )

    async def get_employee_payroll(self, access_token: str, employee_id: int):
        return await self._request("GET", f"/payroll/{employee_id}", access_token)

    async def get_payroll_record(self, access_token: str, record_id: int):
        return await self._request("GET", f"/payroll/record/{record_id}", access_token)

    async def my_payslips(self, access_token: str, params: dict | None = None):
        return await self._request("GET", "/payroll/me", access_token, params=params)

    # --------------------------------------------- analytics (org-wide) --

    async def get_dashboard(self, access_token: str):
        return await self._request("GET", "/analytics/dashboard", access_token)

    async def get_productivity(self, access_token: str, month=None, year=None):
        return await self._request("GET", "/analytics/productivity", access_token,
                                   params={"month": month, "year": year})

    async def get_anomalies(self, access_token: str):
        return await self._request("GET", "/analytics/anomalies", access_token)

    async def get_attrition(self, access_token: str):
        return await self._request("GET", "/analytics/attrition", access_token)

    # ------------------------------------------------- analytics (self) --

    async def get_my(self, access_token: str, sub: str, params: dict | None = None):
        return await self._request("GET", f"/analytics/me/{sub}", access_token, params=params)

    # -------------------------------------------- analytics (org filters) --

    async def get_org(self, access_token: str, sub: str, params: dict | None = None):
        return await self._request("GET", f"/analytics/org/{sub}", access_token, params=params)

    # -------------------------------------------------------- hr policies --

    async def list_policies(self, access_token: str, params: dict | None = None):
        return await self._request("GET", "/hr-policies", access_token, params=params)

    async def create_policy(self, access_token: str, payload: dict):
        return await self._request("POST", "/hr-policies", access_token, json=payload)

    async def update_policy(self, access_token: str, policy_id: int, payload: dict):
        return await self._request("PUT", f"/hr-policies/{policy_id}", access_token, json=payload)

    async def delete_policy(self, access_token: str, policy_id: int):
        return await self._request("DELETE", f"/hr-policies/{policy_id}", access_token)

    # -------------------------------------------------------------- goals --

    async def get_my_goals(self, access_token: str):
        return await self._request("GET", "/goals/me", access_token)

    async def get_team_goals(self, access_token: str):
        return await self._request("GET", "/goals/team", access_token)

    async def list_goals(self, access_token: str, params: dict | None = None):
        return await self._request("GET", "/goals", access_token, params=params)

    async def create_goal(self, access_token: str, payload: dict):
        return await self._request("POST", "/goals", access_token, json=payload)

    async def update_goal(self, access_token: str, goal_id: int, payload: dict):
        return await self._request("PUT", f"/goals/{goal_id}", access_token, json=payload)

    async def update_goal_progress(self, access_token: str, goal_id: int, current_value: float):
        return await self._request("PATCH", f"/goals/{goal_id}/progress", access_token,
                                   json={"current_value": current_value})

    # -------------------------------------------------------------- tasks --

    async def get_my_tasks(self, access_token: str):
        return await self._request("GET", "/tasks/me", access_token)

    async def list_tasks(self, access_token: str, params: dict | None = None):
        return await self._request("GET", "/tasks", access_token, params=params)

    async def create_task(self, access_token: str, payload: dict):
        return await self._request("POST", "/tasks", access_token, json=payload)

    async def update_task(self, access_token: str, task_id: int, payload: dict):
        return await self._request("PUT", f"/tasks/{task_id}", access_token, json=payload)

    async def update_task_status(self, access_token: str, task_id: int, status: str):
        return await self._request("PATCH", f"/tasks/{task_id}/status", access_token,
                                   json={"status": status})

    async def delete_task(self, access_token: str, task_id: int):
        return await self._request("DELETE", f"/tasks/{task_id}", access_token)

    # --------------------------------------------------------------- team --

    async def get_team(self, access_token: str, sub: str, params: dict | None = None):
        return await self._request("GET", f"/team/{sub}", access_token, params=params)

    async def get_team_member(self, access_token: str, employee_id: int):
        return await self._request("GET", f"/team/member/{employee_id}", access_token)

    # ---------------------------------------------------------- documents --

    async def generate_document(self, access_token: str, payload: dict):
        return await self._request("POST", "/documents/generate", access_token, json=payload)

    async def list_documents(self, access_token: str, params: dict | None = None):
        return await self._request("GET", "/documents", access_token, params=params)

    async def list_employee_docs(self, access_token: str, employee_id: int):
        return await self._request("GET", f"/documents/list/{employee_id}", access_token)

    async def document_action(self, access_token: str, document_id: int, action: str):
        # action in {publish, revoke, archive, sign}
        return await self._request("POST", f"/documents/{document_id}/{action}", access_token)

    async def verify_document(self, access_token: str, document_id: int):
        return await self._request("GET", f"/documents/{document_id}/verify", access_token)

    async def document_versions(self, access_token: str, document_id: int):
        return await self._request("GET", f"/documents/{document_id}/versions", access_token)

    # ------------------------------------------------------ notifications --

    async def get_my_notifications(self, access_token: str):
        return await self._request("GET", "/notifications/me", access_token)

    async def get_unread_count(self, access_token: str):
        return await self._request("GET", "/notifications/me/unread-count", access_token)

    async def mark_notification_read(self, access_token: str, notification_id: int):
        return await self._request("POST", f"/notifications/me/{notification_id}/read", access_token)

    async def mark_all_read(self, access_token: str):
        return await self._request("POST", "/notifications/me/read-all", access_token)

    async def send_notification(self, access_token: str, payload: dict):
        return await self._request("POST", "/notifications", access_token, json=payload)

    # -------------------------------------------------------------- audit --

    async def get_audit_logs(self, access_token: str, params: dict | None = None):
        return await self._request("GET", "/audit/logs", access_token, params=params)

    async def get_security_events(self, access_token: str, params: dict | None = None):
        return await self._request("GET", "/audit/security-events", access_token, params=params)

    # ------------------------------------------------------------- alerts --

    async def preview_alerts(self, access_token: str):
        return await self._request("GET", "/alerts/preview", access_token)

    async def run_alerts(self, access_token: str):
        return await self._request("POST", "/alerts/run", access_token)

    # ------------------------------------------------------------- agents --  47 B

    async def get_agent_reports(self, access_token: str, limit: int = 10):
        return await self._request("GET", "/agents/runs", access_token, params={"limit": limit})

    async def list_agent_items(self, access_token: str, state: str = "open"):
        return await self._request("GET", "/agents/items", access_token, params={"state": state})

    # -------------------------------------------------------- departments --

    async def list_departments(self, access_token: str):
        return await self._request("GET", "/departments", access_token)

    async def department_tree(self, access_token: str):
        return await self._request("GET", "/departments/tree", access_token)

    async def department_members(self, access_token: str, department_id: int):
        return await self._request("GET", f"/departments/{department_id}/members", access_token)

    async def create_department(self, access_token: str, payload: dict):
        return await self._request("POST", "/departments", access_token, json=payload)

    async def update_department(self, access_token: str, department_id: int, payload: dict):
        return await self._request("PUT", f"/departments/{department_id}", access_token, json=payload)

    async def delete_department(self, access_token: str, department_id: int):
        return await self._request("DELETE", f"/departments/{department_id}", access_token)

    async def create_team(self, access_token: str, payload: dict):
        return await self._request("POST", "/departments/teams", access_token, json=payload)

    async def assign_employee(self, access_token: str, employee_id: int, payload: dict):
        return await self._request("POST", f"/departments/assign/{employee_id}", access_token, json=payload)

    # ------------------------------------------------------------ hiring --  (roadmap 29 G)

    async def list_vacancies(self, access_token: str, params: dict | None = None):
        return await self._request("GET", "/recruit/vacancies", access_token, params=params)

    async def list_applicants(self, access_token: str, params: dict | None = None):
        return await self._request("GET", "/recruit/applicants", access_token, params=params)

    async def search_talent_pool(self, access_token: str, payload: dict):
        return await self._request("POST", "/recruit/pool/search", access_token, json=payload)

    async def list_interviews(self, access_token: str, params: dict | None = None):
        return await self._request("GET", "/recruit/interviews", access_token, params=params)

    async def hiring_report(self, access_token: str, name: str, params: dict | None = None):
        return await self._request("GET", f"/recruit/reports/{name}", access_token, params=params)

    # ------------------------------------------------------------ manpower plan --  (34 B)

    async def headcount_plan(self, access_token: str, params: dict | None = None):
        return await self._request("GET", "/manpower/current", access_token, params=params)

    # ------------------------------------------------------------ the app map --  (51)

    async def app_pages(self, access_token: str, params: dict | None = None):
        return await self._request("GET", "/app/pages", access_token, params=params)


client = HRClient()
