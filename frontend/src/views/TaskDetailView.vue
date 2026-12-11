<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { useRoute, useRouter } from 'vue-router'
import Button from 'primevue/button'
import InputText from 'primevue/inputtext'
import Tabs from 'primevue/tabs'
import TabList from 'primevue/tablist'
import Tab from 'primevue/tab'
import TabPanels from 'primevue/tabpanels'
import TabPanel from 'primevue/tabpanel'
import Column from 'primevue/column'
import AppLoadState from '../components/ui/AppLoadState.vue'
import AppPageHeader from '../components/ui/AppPageHeader.vue'
import AppFormField from '../components/ui/AppFormField.vue'
import AppFormTabs from '../components/ui/AppFormTabs.vue'
import AppMarkdown from '../components/ui/AppMarkdown.vue'
import AppMarkdownEditor from '../components/ui/AppMarkdownEditor.vue'
import AppEnumSelect from '../components/ui/AppEnumSelect.vue'
import AppDateInput from '../components/ui/AppDateInput.vue'
import AppDateTimeDisplay from '../components/ui/AppDateTimeDisplay.vue'
import AppDurationDisplay from '../components/ui/AppDurationDisplay.vue'
import AppDataTable from '../components/ui/AppDataTable.vue'
import AppIconButton from '../components/ui/AppIconButton.vue'
import AppStatusTag from '../components/ui/AppStatusTag.vue'
import AppModal from '../components/ui/AppModal.vue'
import NumberField from '../components/NumberField.vue'
import AttachmentList from '../components/AttachmentList.vue'
import CustomerSelect from '../components/CustomerSelect.vue'
import ProjectSelect from '../components/ProjectSelect.vue'
import TaskSelect from '../components/TaskSelect.vue'
import TaskCompleteDialog from '../components/TaskCompleteDialog.vue'
import TimeEntryForm from '../components/TimeEntryForm.vue'
import { tasksApi, timeTrackingApi, type Task, type TimeEntry } from '../api'
import { useNotify } from '../composables/useNotify'
import { useConfirmDelete } from '../composables/useConfirmDelete'
import { useLoadFailed } from '../composables/useLoadFailed'
import { useTabQuery } from '../composables/useTabQuery'
import { useUnsavedChanges } from '../composables/useUnsavedChanges'
import { tableStateKeys } from '../tableStateKeys'
import { priorityValues as priorities, taskStatusValues as statuses } from '../utils/enums'

const { t } = useI18n()
const tab = useTabQuery('entries', ['entries', 'attachments'])
const route = useRoute()
const router = useRouter()
const notify = useNotify()
const confirmDelete = useConfirmDelete()
const id = computed(() => route.params.id as string)
const task = ref<Task | null>(null)
const form = ref<Partial<Task>>({})
const { markSaved } = useUnsavedChanges(form)
const entries = ref<TimeEntry[]>([])
const subtasks = ref<Task[]>([])
const saving = ref(false)
const completeDialog = ref<InstanceType<typeof TaskCompleteDialog>>()
const entryModal = ref<InstanceType<typeof AppModal>>()
const entryForm = ref<InstanceType<typeof TimeEntryForm>>()
const editingEntry = ref<TimeEntry | null>(null)

const done = computed(() => task.value?.status === 'done')
// What a finished task bills: its fixed hours or its entries' time (none: nothing).
const billedMinutes = computed(() => {
  if (task.value?.billing === 'fixed') return (task.value.fixed_hours ?? 0) * 60
  return task.value?.billing === 'entries' ? task.value.logged_minutes : null
})

function show(loaded: Task) {
  task.value = loaded
  form.value = { ...loaded }
  markSaved()
}

async function loadEntries() {
  const page = await timeTrackingApi.list(`task=${id.value}&ordering=start_datetime&page_size=500`)
  entries.value = page.results
}

async function loadSubtasks() {
  subtasks.value = (await tasksApi.list(`parent=${id.value}&page_size=500&ordering=number`)).results
}

async function load() {
  const [loaded] = await Promise.all([tasksApi.get(id.value), loadEntries(), loadSubtasks()])
  show(loaded)
}
const loadFailed = useLoadFailed(load)
// Another task (its parent, a subtask) on the same page.
watch(id, async () => {
  task.value = null
  await load()
})

async function save() {
  saving.value = true
  try {
    show(await tasksApi.update(id.value, form.value))
    notify.ok(t('common.saved'))
  } catch (e) {
    notify.error(e)
  } finally {
    saving.value = false
  }
}

async function reopen() {
  try {
    show(await tasksApi.patch(id.value, { status: 'open' }))
  } catch (e) {
    notify.error(e)
  }
}

function openEntry(entry?: TimeEntry) {
  editingEntry.value = entry ?? null
  entryModal.value?.open()
}

// The entries changed: their sum and what is left to bill follow.
async function entriesChanged() {
  entryModal.value?.close()
  await loadEntries()
  task.value = await tasksApi.get(id.value)
}

async function unlink(entry: TimeEntry) {
  try {
    await timeTrackingApi.patch(entry.id, { task: null })
    await entriesChanged()
  } catch (e) {
    notify.error(e)
  }
}
</script>

<template>
  <div v-if="task">
    <AppPageHeader
      back-to="/tasks"
      :back-label="t('nav.tasks')"
      :title="task.title"
      :subtitle="[task.number, task.customer_name, task.project_name].filter(Boolean).join(' · ')"
    >
      <template #title-end>
        <AppStatusTag :status="task.status" :label="t(`tasks.status.${task.status}`)" />
      </template>
      <template #actions>
        <Button
          :label="t('common.delete')"
          text
          severity="danger"
          @click="
            confirmDelete(async () => {
              await tasksApi.remove(id)
              router.push('/tasks')
            })
          "
        />
        <Button v-if="done" :label="t('tasks.reopen')" severity="secondary" @click="reopen" />
        <Button
          v-else
          :label="t('tasks.complete')"
          icon="iconify lucide--circle-check"
          severity="secondary"
          @click="completeDialog?.open(task)"
        />
        <Button :label="t('common.save')" :loading="saving" @click="save" />
      </template>
    </AppPageHeader>

    <!-- Side by side once both fit, else stacked at full width. -->
    <div class="@container">
      <div class="grid items-start gap-6 @min-[77.5rem]:grid-cols-[minmax(0,48rem)_minmax(0,1fr)]">
        <AppFormTabs :report-label="t('time.description')" class="min-w-0">
          <template #details>
            <div class="grid grid-cols-1 md:grid-cols-2 gap-4">
              <NumberField v-model="form.number" :disabled="done" />
              <AppFormField field="title" :label="t('tasks.task')" required
                ><InputText v-model="form.title" class="w-full" :disabled="done"
              /></AppFormField>
              <AppFormField field="customer" :label="t('projects.customer')"
                ><CustomerSelect v-model="form.customer" :disabled="done"
              /></AppFormField>
              <AppFormField field="project" :label="t('projects.project')"
                ><ProjectSelect
                  v-model="form.project"
                  :customer-id="form.customer"
                  :disabled="done"
              /></AppFormField>
              <AppFormField field="parent" :label="t('tasks.parent')" class="md:col-span-2">
                <TaskSelect v-model="form.parent" all :exclude="id" />
                <router-link
                  v-if="task.parent"
                  :to="`/tasks/${task.parent}`"
                  class="text-sm text-primary"
                  >{{
                    [task.parent_number, task.parent_title].filter(Boolean).join(' ')
                  }}</router-link
                >
              </AppFormField>
              <AppFormField field="due_date" :label="t('tasks.dueDate')"
                ><AppDateInput v-model="form.due_date as any" :disabled="done"
              /></AppFormField>
              <div class="grid grid-cols-2 gap-4">
                <AppFormField :label="t('tasks.priority')">
                  <AppEnumSelect
                    v-model="form.priority"
                    :options="priorities"
                    label-prefix="tasks.priorities"
                    class="w-full"
                    :disabled="done"
                  />
                </AppFormField>
                <AppFormField field="status" :label="t('common.status')">
                  <AppEnumSelect
                    v-model="form.status"
                    :options="statuses"
                    label-prefix="tasks.status"
                    class="w-full"
                    :disabled="done"
                  />
                </AppFormField>
              </div>
            </div>
          </template>
          <template #report="{ fill }">
            <AppMarkdown v-if="done" :source="form.description ?? ''" class="p-1" />
            <AppMarkdownEditor
              v-else
              :model-value="form.description ?? ''"
              :rows="16"
              :label="t('time.description')"
              :fill="fill"
              @update:model-value="(text: string) => (form.description = text)"
            />
          </template>
        </AppFormTabs>

        <div class="flex flex-col gap-4 min-w-0">
          <div
            v-if="done || task.logged_minutes"
            class="grid gap-4 grid-cols-[repeat(auto-fill,minmax(12rem,1fr))]"
          >
            <div v-if="done" class="app-card p-4">
              <div class="flex items-center justify-between gap-2">
                <p class="text-sm text-surface-500">{{ t('tasks.billing') }}</p>
                <AppStatusTag
                  v-if="task.billing_status !== 'none'"
                  :status="task.billing_status"
                  :label="t(`tasks.billingStatus.${task.billing_status}`)"
                />
              </div>
              <p class="text-xl font-semibold mt-1">
                <AppDurationDisplay v-if="billedMinutes != null" :minutes="billedMinutes" />
                <template v-else>{{ t('tasks.billings.none') }}</template>
              </p>
              <p v-if="task.billing !== 'none'" class="text-sm text-surface-500 mt-1">
                {{ t(`tasks.billings.${task.billing}`) }}
              </p>
            </div>
            <div v-if="done" class="app-card p-4">
              <p class="text-sm text-surface-500">{{ t('tasks.completedOn') }}</p>
              <p class="text-xl font-semibold mt-1">
                <AppDateTimeDisplay :value="task.completed_on" />
              </p>
              <p v-if="task.invoice" class="text-sm text-surface-500 mt-1">
                {{ t('tasks.billedOn') }}
                <router-link :to="`/invoices/${task.invoice}`" class="text-primary">{{
                  task.invoice_number || task.invoice
                }}</router-link>
              </p>
              <button
                v-else
                type="button"
                class="text-sm text-primary mt-1"
                @click="completeDialog?.open(task)"
              >
                {{ t('tasks.changeBilling') }}
              </button>
            </div>
            <div v-if="task.logged_minutes && task.billing !== 'entries'" class="app-card p-4">
              <p class="text-sm text-surface-500">{{ t('tasks.logged') }}</p>
              <p class="text-xl font-semibold mt-1">
                <AppDurationDisplay :minutes="task.logged_minutes" />
              </p>
            </div>
          </div>

          <section v-if="subtasks.length" class="app-card">
            <h2 class="font-semibold px-4 py-2">{{ t('tasks.subtasks') }}</h2>
            <router-link
              v-for="subtask in subtasks"
              :key="subtask.id"
              :to="`/tasks/${subtask.id}`"
              class="flex items-center gap-3 px-4 py-2 border-t border-surface-100 dark:border-surface-800 text-sm hover:bg-surface-50 dark:hover:bg-surface-800"
            >
              <span class="w-16 shrink-0 tabular-nums text-surface-500">{{ subtask.number }}</span>
              <span class="flex-1 min-w-0 truncate">{{ subtask.title }}</span>
              <AppStatusTag
                v-if="subtask.billing_status !== 'none'"
                :status="subtask.billing_status"
                :label="t(`tasks.billingStatus.${subtask.billing_status}`)"
              />
              <AppStatusTag :status="subtask.status" :label="t(`tasks.status.${subtask.status}`)" />
            </router-link>
          </section>

          <Tabs v-model:value="tab">
            <TabList>
              <Tab value="entries">{{ t('time.title') }}</Tab>
              <Tab value="attachments">{{ t('customers.attachments') }}</Tab>
            </TabList>
            <TabPanels>
              <TabPanel value="entries" class="pt-4">
                <AppDataTable
                  :rows="entries"
                  :state-key="tableStateKeys.taskTimeEntries"
                  @row-click="openEntry"
                >
                  <template v-if="!done" #toolbar>
                    <Button
                      :label="t('time.new')"
                      icon="iconify lucide--plus"
                      size="small"
                      outlined
                      severity="secondary"
                      @click="openEntry()"
                    />
                  </template>
                  <Column
                    field="start_datetime"
                    :header="t('common.date')"
                    header-style="width: 9.5rem"
                    sortable
                    ><template #body="{ data }"
                      ><AppDateTimeDisplay :value="data.start_datetime" type="datetime" /></template
                  ></Column>
                  <Column
                    class="app-text"
                    field="description"
                    :header="t('time.description')"
                    sortable
                  />
                  <Column
                    class="app-num"
                    field="duration_minutes"
                    :header="t('time.duration')"
                    sortable
                  >
                    <template #body="{ data }"
                      ><AppDurationDisplay :minutes="data.duration_minutes"
                    /></template>
                  </Column>
                  <Column field="invoice_number" :header="t('time.invoiced')">
                    <template #body="{ data }">
                      <router-link
                        v-if="data.invoice"
                        :to="`/invoices/${data.invoice}`"
                        class="text-primary"
                        @click.stop
                        >{{ data.invoice_number }}</router-link
                      >
                    </template>
                  </Column>
                  <Column :reorderable-column="false">
                    <template #body="{ data }"
                      ><AppIconButton
                        v-if="!done"
                        icon="iconify lucide--x"
                        :label="t('tasks.unlink')"
                        :title="t('tasks.unlink')"
                        @click.stop="unlink(data)"
                    /></template>
                  </Column>
                </AppDataTable>
              </TabPanel>
              <TabPanel value="attachments" class="pt-4"
                ><AttachmentList model="task" :object-id="id"
              /></TabPanel>
            </TabPanels>
          </Tabs>
        </div>
      </div>
    </div>

    <TaskCompleteDialog ref="completeDialog" @done="show" />
    <AppModal
      ref="entryModal"
      :form="entryForm?.state"
      :loading="entryForm?.saving"
      :title="editingEntry ? t('time.editEntry') : t('time.new')"
      size="lg"
      @confirm="entryForm?.save()"
    >
      <TimeEntryForm ref="entryForm" :entry="editingEntry" :task="task" @saved="entriesChanged" />
    </AppModal>
  </div>
  <AppLoadState v-else :failed="loadFailed" back-to="/tasks" :back-label="t('nav.tasks')" />
</template>
