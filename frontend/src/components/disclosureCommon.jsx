/* §80 D7: shared by My Space → Disclosures and HR's Disclosures page */

// One person's answers, read-only; `labels` in the reader's language
export function AnswerList({ questions = [], answers = {}, labels }) {
  const L = labels
  return (
    <ol className="space-y-4" data-testid="p14-onb-answers">
      {questions.map((q, i) => {
        if (q.when_yes && answers[q.when_yes] !== true) return null
        const v = answers[q.key]
        return (
          <li key={q.key} className="space-y-1">
            <p className="text-sm font-medium text-slate-900 [overflow-wrap:anywhere]"><span className="text-slate-500 me-1">{i + 1}.</span> <bdi>{q.text}</bdi></p>
            {v === undefined || v === null || (Array.isArray(v) && !v.length) ? <p className="text-sm text-slate-500">{L.none}</p>
              : q.kind === 'yes_no' ? <p className="text-sm text-slate-800" data-testid={`p14-onb-answer-${q.key}`}>{v ? L.yes : L.no}</p>
                : q.kind === 'text' ? <p className="text-sm text-slate-800 whitespace-pre-line [overflow-wrap:anywhere]" data-testid={`p14-onb-answer-${q.key}`}><bdi>{v}</bdi></p>
                  : (
                    <div className="overflow-x-auto scroll-thin rounded-lg border border-slate-200" data-testid={`p14-onb-answer-${q.key}`}>
                      <table className="min-w-full text-sm">
                        <thead className="bg-slate-50"><tr>{(q.columns || []).map((c) => <th key={c} scope="col" className="px-3 py-2 text-start text-xs font-medium text-slate-600"><bdi>{c}</bdi></th>)}</tr></thead>
                        <tbody className="divide-y divide-slate-100">
                          {v.map((row, r) => <tr key={r}>{row.map((cell, c) => <td key={c} className="px-3 py-2 text-slate-800 [overflow-wrap:anywhere]"><bdi>{cell}</bdi></td>)}</tr>)}
                        </tbody>
                      </table>
                    </div>
                  )}
          </li>
        )
      })}
    </ol>
  )
}
