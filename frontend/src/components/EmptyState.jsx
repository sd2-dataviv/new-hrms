// 40 D: an empty list says what it is and what to do next
export default function EmptyState({ icon: Icon, title, text, action, testid, compact = false }) {
  return (
    <div className={`flex flex-col items-center text-center ${compact ? 'py-6' : 'py-12'} px-4`} data-testid={testid}>
      {Icon && (
        <div className={`mb-3 grid place-items-center rounded-full bg-slate-100 ${compact ? 'h-10 w-10' : 'h-12 w-12'}`}>
          <Icon size={compact ? 18 : 22} className="text-slate-500" aria-hidden="true" />
        </div>
      )}
      <p className="text-sm font-medium text-slate-900 text-balance">{title}</p>
      {text && <p className="mt-1 max-w-md text-sm text-slate-500 text-pretty">{text}</p>}
      {action && <div className="mt-4">{action}</div>}
    </div>
  )
}
