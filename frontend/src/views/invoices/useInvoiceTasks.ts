import { tasksApi, type Task } from '../../api'
import { useBillableItems } from './useBillableItems'

export const taskKey = (taskId: string) => `task:${taskId}`

// The completed tasks an invoice bills by their fixed hours (one line each).
export function useInvoiceTasks() {
  const items = useBillableItems<Task>(tasksApi.billable)

  // The request's tasks, with the user's texts by line key.
  function specs(texts: Record<string, string>) {
    return items.billed.value.map((task) => ({
      task_id: task.id,
      description: texts[taskKey(task.id)] ?? null,
    }))
  }

  return { ...items, specs }
}
