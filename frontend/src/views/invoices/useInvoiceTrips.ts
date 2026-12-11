import { visitsApi, type Visit } from '../../api'
import { useBillableItems } from './useBillableItems'

export const tripKey = (visitId: string) => `travel:${visitId}`

// The trips an invoice bills (one line each).
export function useInvoiceTrips() {
  const items = useBillableItems<Visit>(visitsApi.billableTravel)

  // The request's trips, with the user's texts by line key.
  function specs(texts: Record<string, string>) {
    return items.billed.value.map((visit) => ({
      visit_id: visit.id,
      description: texts[tripKey(visit.id)] ?? null,
    }))
  }

  return { ...items, specs }
}
