// English count with the right noun: plural(1, 'day') -> "1 day", plural(4, 'person', 'people') -> "4 people"
export const plural = (n, one, many = `${one}s`) => `${n ?? 0} ${Number(n) === 1 ? one : many}`
