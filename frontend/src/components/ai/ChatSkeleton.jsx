/* A chat on its way: the shape of a question and an answer. */
export default function ChatSkeleton({ label, compact = false, testid = 'ai-chat-loading' }) {
  const bar = 'animate-pulse rounded bg-slate-100 motion-reduce:animate-none'
  return (
    <div className="mx-auto max-w-3xl space-y-6" role="status" data-testid={testid}>
      <span className="sr-only">{label}</span>
      <div className="flex justify-end"><div className={`${bar} h-10 w-2/5 !rounded-2xl`} /></div>
      <div className="flex gap-3">
        {!compact && <div className={`${bar} h-8 w-8 shrink-0 !rounded-full`} />}
        <div className="flex-1 space-y-2.5 pt-1.5">
          <div className={`${bar} h-3 w-11/12`} />
          <div className={`${bar} h-3 w-4/5`} />
          <div className={`${bar} h-3 w-3/5`} />
        </div>
      </div>
    </div>
  )
}
