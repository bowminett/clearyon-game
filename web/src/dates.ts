/** "2026-12-13" (how the API sends dates) -> "13/12/2026". */
export function formatDate(iso: string): string {
  const [year, month, day] = iso.split('-')
  return `${day}/${month}/${year}`
}
