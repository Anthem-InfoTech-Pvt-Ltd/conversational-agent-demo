export const rupees = (n: number) => `₹${Math.round(n).toLocaleString('en-IN')}`

export const money = (n: number, currency?: string) =>
  currency === 'USD'
    ? `$${Math.round(n).toLocaleString('en-US')}`
    : `₹${Math.round(n).toLocaleString('en-IN')}`

export const paise = (n: number) =>
  `₹${n.toLocaleString('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`

/** "missing_slots" → "missing slots" */
export const words = (s: string) => s.replaceAll('_', ' ')

export const plural = (n: number, one: string) => `${n} ${one}${n === 1 ? '' : 's'}`
