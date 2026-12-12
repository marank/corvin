import { describe, expect, it } from 'vitest'
import TaskDetailView from '../views/TaskDetailView.vue'
import type { Task, TimeEntry } from '../api'
import { mockApi, page, reply } from './helpers/api'
import { noAttachments, pickers } from './helpers/backend'
import {
  activeTab,
  answerConfirm,
  choose,
  click,
  dialog,
  screen,
  toasts,
  type,
} from './helpers/dom'
import { task, timeEntry } from './helpers/fixtures'
import { render, settle, t } from './helpers/render'

describe('TaskDetailView', () => {
  function backend(over: Partial<Task> = {}, entries: TimeEntry[] = []) {
    const api = noAttachments(pickers(mockApi()))
    const state = { task: task({ id: 't1', project: 'prj-1', ...over }), entries }
    api.get('/tasks/t1/', () => state.task)
    api.get('/tasks/', (call) => page(call.query.get('parent') ? [] : [state.task]))
    api.get('/time-tracking/', () => page(state.entries))
    return { api, state }
  }
  const open = () => render(TaskDetailView, { path: '/tasks/:id', url: '/tasks/t1' })
  const linked = timeEntry({ id: 'te-1', description: 'Skript angepasst', task: 't1' })

  it('shows the task with its time entries', async () => {
    const { api } = backend({ logged_minutes: 120 }, [linked])
    await open()
    expect(screen.text()).toContain('A-001 · Acme GmbH')
    expect(screen.input(t('tasks.task')).value).toBe('Backup prüfen')
    expect(activeTab('last').row('Skript angepasst').textContent).toContain('2:00 h')
    expect(api.requests('GET', '/time-tracking/')[0]!.query.get('task')).toBe('t1')
  })

  it('saves the edited task', async () => {
    const { api } = backend()
    api.put('/tasks/t1/', (call) => call.body)
    await open()
    await type(screen.input(t('tasks.task')), 'Backup testen')
    await choose(screen.field(t('common.status')), t('tasks.status.in_progress'))
    await click(screen.button(t('common.save')))
    expect(api.lastBody('PUT', '/tasks/t1/')).toMatchObject({
      title: 'Backup testen',
      status: 'in_progress',
    })
    expect(toasts()).toEqual([t('common.saved')])
  })

  it('completes the task with what the form bills after a yes', async () => {
    const { api } = backend()
    api.put('/tasks/t1/', (call) => ({
      ...(call.body as Task),
      completed_on: (call.body as Task).completed_on ?? '2026-11-23',
    }))
    await open()
    await click(screen.button(t('tasks.billings.fixed')))
    await type(screen.input(t('tasks.fixedHours')), '4')
    await click(screen.button(t('tasks.complete')))
    await answerConfirm(t('common.yes'))
    expect(api.lastBody('PUT', '/tasks/t1/')).toMatchObject({
      status: 'done',
      billing: 'fixed',
      fixed_hours: 4,
      completed_on: null,
    })
    // The day the server set, still editable.
    const day = screen.input(t('tasks.completedOn'))
    expect(day.disabled).toBe(false)
    expect(day.value).toBe('23.11.2026')
  })

  it('stays open when completing fails', async () => {
    const { api } = backend()
    api.put('/tasks/t1/', reply(400, { billing: ['Nope.'] }))
    await open()
    await click(screen.button(t('tasks.complete')))
    await answerConfirm(t('common.yes'))
    expect(api.lastBody('PUT', '/tasks/t1/')).toMatchObject({ status: 'done' })
    expect(screen.field(t('common.status')).textContent).toContain(t('tasks.status.open'))
  })

  it('links the invoice of a billed task and reports why it stays done', async () => {
    const { api } = backend({
      status: 'done',
      billing: 'fixed',
      fixed_hours: 3,
      completed_on: '2026-11-20',
      invoice: 'inv-1',
      invoice_number: 'RE-2026-001',
      billing_status: 'invoiced',
    })
    api.patch('/tasks/t1/', reply(400, { detail: ['Billed on RE-2026-001.'] }))
    await open()
    expect(screen.button('RE-2026-001').getAttribute('href')).toBe('/invoices/inv-1')
    expect(screen.input(t('tasks.fixedHours')).disabled).toBe(true)
    await click(screen.button(t('tasks.reopen')))
    expect(toasts().join()).toContain('Billed on RE-2026-001.')
  })

  it('changes what a finished task bills, edits its entries and deletes it', async () => {
    const { api } = backend(
      { status: 'done', billing: 'entries', logged_minutes: 120, billing_status: 'open' },
      [linked],
    )
    api.put('/tasks/t1/', (call) => call.body)
    api.delete('/tasks/t1/')
    const { router } = await open()
    // The entries' sum, not editable.
    const hours = screen.input(t('tasks.fixedHours'))
    expect(hours.disabled).toBe(true)
    expect(hours.value).toBe('2 h')
    await click(screen.button(t('tasks.billings.fixed')))
    expect(screen.input(t('tasks.fixedHours')).disabled).toBe(false)
    await type(screen.input(t('tasks.fixedHours')), '3')
    await click(screen.button(t('common.save')))
    expect(api.lastBody('PUT', '/tasks/t1/')).toMatchObject({ billing: 'fixed', fixed_hours: 3 })

    await click(activeTab('last').row('Skript angepasst'))
    expect(dialog(t('time.editEntry')).input(t('time.description')).value).toBe('Skript angepasst')
    await click(dialog(t('time.editEntry')).button(t('common.cancel')))

    await click(screen.button(t('common.delete')))
    await answerConfirm(t('common.delete'))
    expect(api.requests('DELETE', '/tasks/t1/')).toHaveLength(1)
    expect(router.currentRoute.value.path).toBe('/tasks')
  })

  it('reports a failed save and a failed unlink', async () => {
    const { api } = backend({}, [linked])
    api.put('/tasks/t1/', reply(400, { detail: ['Nope.'] }))
    api.patch('/time-tracking/te-1/', reply(400, { detail: ['Still nope.'] }))
    await open()
    await click(screen.button(t('common.save')))
    await click(
      activeTab('last')
        .row('Skript angepasst')
        .querySelector(`[aria-label="${t('tasks.unlink')}"]`)!,
    )
    expect(toasts().join()).toContain('Nope.')
    expect(toasts().join()).toContain('Still nope.')
  })

  it('locks a finished task, apart from its parent', async () => {
    const { api } = backend({
      status: 'done',
      completed_on: '2026-11-20',
      description: '**Fertig**',
    })
    api.get('/tasks/', page([task({ id: 't9', number: 'A-009', title: 'Neue Client-PCs' })]))
    api.put('/tasks/t1/', (call) => call.body)
    await open()
    expect(screen.input(t('tasks.task')).disabled).toBe(true)
    expect(screen.input(t('tasks.dueDate')).disabled).toBe(true)
    expect(screen.hasButton(t('time.new'))).toBe(false)
    await choose(screen.field(t('tasks.parent')), 'A-009 Neue Client-PCs')
    await click(screen.button(t('common.save')))
    expect(api.lastBody('PUT', '/tasks/t1/')).toMatchObject({ parent: 't9', status: 'done' })
    // The description is shown, not edited.
    await click(screen.button(t('time.description')))
    expect(screen.root.querySelector('strong')?.textContent).toBe('Fertig')
  })

  it('links its parent and lists its subtasks', async () => {
    const { api, state } = backend({
      parent: 't9',
      parent_number: 'A-009',
      parent_title: 'Neue Client-PCs',
    })
    api.get('/tasks/', (call) =>
      page(
        call.query.get('parent') === 't1'
          ? [task({ id: 't2', number: 'A-002', title: 'Recherche', status: 'done' })]
          : [task({ id: 't9', number: 'A-009', title: 'Neue Client-PCs' })],
      ),
    )
    api.get('/tasks/t2/', () => task({ id: 't2', number: 'A-002', title: 'Recherche' }))
    const { router } = await open()
    expect(screen.root.querySelector(`[aria-label="${t('tasks.openParent')}"]`)).not.toBeNull()
    // The subtasks come first, a click opens one on the same page.
    const subtask = activeTab('last').row('Recherche')
    expect(subtask.textContent).toContain(t('tasks.status.done'))
    state.task = task({ id: 't2', number: 'A-002', title: 'Recherche' })
    await click(subtask)
    await settle()
    expect(router.currentRoute.value.path).toBe('/tasks/t2')
    expect(screen.input(t('tasks.task')).value).toBe('Recherche')
  })

  it('says when a finished task has no description', async () => {
    backend({ status: 'done', completed_on: '2026-11-20', description: '' })
    await open()
    await click(screen.button(t('time.description')))
    expect(screen.text()).toContain(t('tasks.noDescription'))
  })

  it('reopens a finished task', async () => {
    const { api } = backend({ status: 'done', completed_on: '2026-11-20' })
    api.patch('/tasks/t1/', (call) => task({ id: 't1', ...(call.body as Partial<Task>) }))
    await open()
    await click(screen.button(t('tasks.reopen')))
    expect(api.lastBody('PATCH', '/tasks/t1/')).toEqual({ status: 'open' })
    expect(screen.hasButton(t('tasks.complete'))).toBe(true)
  })

  it('books new time on the task and unlinks entries', async () => {
    const { api, state } = backend({}, [linked])
    api.post('/time-tracking/', (call) => call.body)
    api.patch('/time-tracking/te-1/', (call) => {
      state.entries = []
      return call.body
    })
    await open()
    await click(screen.button(t('time.new')))
    const modal = dialog(t('time.new'))
    await type(modal.input(t('time.duration')), '1')
    await click(modal.button(t('common.save')))
    expect(api.lastBody('POST', '/time-tracking/')).toMatchObject({
      customer: 'cus-1',
      project: 'prj-1',
      task: 't1',
    })

    await click(
      activeTab('last')
        .row('Skript angepasst')
        .querySelector(`[aria-label="${t('tasks.unlink')}"]`)!,
    )
    expect(api.lastBody('PATCH', '/time-tracking/te-1/')).toEqual({ task: null })
    expect(activeTab('last').text()).not.toContain('Skript angepasst')
  })
})
