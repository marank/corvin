import { computed, ref, type Ref } from 'vue'

export interface BillableFilters {
  customer: string
  project: string | null
  dateFrom: string | null
  dateTo: string | null
  invoice: string | null
}

// What an invoice bills one line each (trips, tasks), and what "Positionen holen" offers:
// the customer's open ones not on the invoice yet, ticked when offered.
export function useBillableItems<T extends { id: string }>(
  fetchOpen: (params: string) => Promise<T[]>,
) {
  const billed = ref([]) as Ref<T[]>
  const open = ref([]) as Ref<T[]>
  const picked = ref(new Set<string>())
  const billedIds = computed(() => billed.value.map((item) => item.id))
  const offered = computed(() => open.value.filter((item) => !billedIds.value.includes(item.id)))

  let request = 0
  async function load(filters: BillableFilters) {
    const current = ++request
    const params = new URLSearchParams({ customer: filters.customer })
    if (filters.project) params.set('project', filters.project)
    if (filters.dateFrom) params.set('date_from', filters.dateFrom)
    if (filters.dateTo) params.set('date_to', filters.dateTo)
    if (filters.invoice) params.set('invoice', filters.invoice)
    const found = await fetchOpen(params.toString())
    if (current !== request) return
    open.value = found
    picked.value = new Set(offered.value.map((item) => item.id))
  }

  function toggle(item: T) {
    const next = new Set(picked.value)
    if (!next.delete(item.id)) next.add(item.id)
    picked.value = next
  }

  function takeOver() {
    billed.value = [...billed.value, ...offered.value.filter((item) => picked.value.has(item.id))]
  }

  function remove(id: string) {
    billed.value = billed.value.filter((item) => item.id !== id)
  }

  return { billed, billedIds, offered, picked, load, toggle, takeOver, remove }
}
