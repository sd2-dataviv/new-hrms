// 45 D / E: how salary is paid and the go-live day (also in the System Console)
export function OfficeSettings({ form, set, idPrefix = 'en' }) {
  return (
    <fieldset className="rounded-lg border border-slate-200 p-3 space-y-2" data-testid="office-settings">
      <legend className="px-1 text-xs font-semibold text-slate-600">Salary and Go-live</legend>
      <div role="radiogroup" aria-label="How salary is paid" className="space-y-1">
        <label className="flex items-start gap-2 text-sm"><input type="radio" name={`${idPrefix}-pay-mode`} className="mt-1" checked={form.pay_mode === 'fixed'} onChange={() => set('pay_mode', 'fixed')} data-testid={`${idPrefix}-pay-fixed`} />
          <span><b className="font-medium">Fixed Monthly</b><span className="block text-xs text-slate-500">Offices: every working day is paid, unless it is unpaid leave or HR marks an unpaid absence. A day without a punch shows "No Punch".</span></span></label>
        <label className="flex items-start gap-2 text-sm"><input type="radio" name={`${idPrefix}-pay-mode`} className="mt-1" checked={form.pay_mode === 'attendance'} onChange={() => set('pay_mode', 'attendance')} data-testid={`${idPrefix}-pay-attendance`} />
          <span><b className="font-medium">By Attendance</b><span className="block text-xs text-slate-500">Factories: a working day without a punch is absent and not paid.</span></span></label>
      </div>
      {form.pay_mode !== 'fixed' && (
        <div><label className="label" htmlFor={`${idPrefix}-needs-check-pay`}>"Needs Check" Days Are</label>
          <select id={`${idPrefix}-needs-check-pay`} className="input" value={form.needs_check_pay || 'paid'}
            onChange={(e) => set('needs_check_pay', e.target.value)} data-testid={`${idPrefix}-needs-check-pay`}>
            <option value="paid">Paid Until Checked</option>
            <option value="unpaid">Unpaid Until Checked</option>
          </select>
          <p className="text-xs text-slate-400 mt-1">A day without a punch while the site's entry camera was down shows "Needs Check" instead of absent, until HR or the employee settles it.</p></div>
      )}
      <div><label className="label" htmlFor={`${idPrefix}-go-live`}>Started Using HR Manager On</label>
        <input id={`${idPrefix}-go-live`} type="date" className="input" value={form.go_live || ''} onChange={(e) => set('go_live', e.target.value)} />
        <p className="text-xs text-slate-400 mt-1">Days before this are not absent and are paid. Leave it empty for a company that has always used it.</p></div>
    </fieldset>
  )
}
