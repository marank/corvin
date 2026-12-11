<script setup lang="ts">
import { computed, ref } from 'vue'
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
const id = route.params.id as string
const task = ref<Task | null>(null)
const form = ref<Partial<Task>>({})
const { markSaved } = useUnsavedChanges(form)
const entries = ref<TimeEntry[]>([])
const saving = ref(false)
const completeDialog = ref<InstanceType<typeof TaskCompleteDialog>>()
const entryModal = ref<InstanceType<typeof AppModal>>()
const entryForm = ref<InstanceType<typeof TimeEntryForm>>()
const editingEntry = ref<TimeEntry | null>(null)

const done = computed(() => task.value?.status === 'done')

function show(loaded: Task) {
  task.value = loaded
  form.value = { ...loaded }
  markSaved()
}

async function loadEntries() {
  const page = await timeTrackingApi.list(`task=${id}&ordering=start_datetime&page_size=500`)
  entries.value = page.results
}

async function load() {
  const [loaded] = await Promise.all([tasksApi.get(id), loadEntries()])
  show(loaded)
}
const loadFailed = useLoadFailed(load)

async function save() {
  saving.value = true
  try {
    show(await tasksApi.update(id, form.value))
    notify.ok(t('common.saved'))
  } catch (e) {
    notify.error(e)
  } finally {
    saving.value = false
  }
}

async function reopen() {
  try {
    show(await tasksApi.patch(id, { status: 'open' }))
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
  task.value = await tasksApi.get(id)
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
              <NumberField v-model="form.number" />
              <AppFormField field="title" :label="t('tasks.task')" required
                ><InputText v-model="form.title" class="w-full"
              /></AppFormField>
              <AppFormField field="customer" :label="t('projects.customer')"
                ><CustomerSelect v-model="form.customer"
              /></AppFormField>
              <AppFormField field="project" :label="t('projects.project')"
                ><ProjectSelect v-model="form.project" :customer-id="form.customer"
              /></AppFormField>
              <AppFormField field="due_date" :label="t('tasks.dueDate')"
                ><AppDateInput v-model="form.due_date as any"
              /></AppFormField>
              <div class="grid grid-cols-2 gap-4">
                <AppFormField :label="t('tasks.priority')">
                  <AppEnumSelect
                    v-model="form.priority"
                    :options="priorities"
                    label-prefix="tasks.priorities"
                    class="w-full"
                  />
                </AppFormField>
                <AppFormField field="status" :label="t('common.status')">
                  <AppEnumSelect
                    v-model="form.status"
                    :options="statuses"
                    label-prefix="tasks.status"
                    class="w-full"
                  />
                </AppFormField>
              </div>
            </div>
          </template>
          <template #report="{ fill }">
            <AppMarkdownEditor
              :model-value="form.description ?? ''"
              :rows="16"
              :label="t('time.description')"
              :fill="fill"
              @update:model-value="(text: string) => (form.description = text)"
            />
          </template>
        </AppFormTabs>

        <div class="flex flex-col gap-4 min-w-0">
          <section class="app-card p-4 flex flex-wrap items-center gap-x-6 gap-y-2">
            <div>
              <p class="text-sm text-surface-500">{{ t('tasks.logged') }}</p>
              <p class="text-xl font-semibold">
                <AppDurationDisplay :minutes="task.logged_minutes" />
              </p>
            </div>
            <div v-if="done">
              <p class="text-sm text-surface-500">{{ t('tasks.billing') }}</p>
              <p class="flex items-center gap-2">
                <span class="font-semibold">{{ t(`tasks.billings.${task.billing}`) }}</span>
                <AppDurationDisplay
                  v-if="task.fixed_hours != null"
                  :minutes="task.fixed_hours * 60"
                />
                <AppStatusTag
                  v-if="task.billing_status !== 'none'"
                  :status="task.billing_status"
                  :label="t(`tasks.billingStatus.${task.billing_status}`)"
                />
              </p>
            </div>
            <div v-if="done">
              <p class="text-sm text-surface-500">{{ t('tasks.completedOn') }}</p>
              <p><AppDateTimeDisplay :value="task.completed_on" /></p>
            </div>
            <p v-if="task.invoice" class="text-sm text-surface-500">
              {{ t('tasks.billedOn') }}
              <router-link :to="`/invoices/${task.invoice}`" class="text-primary">{{
                task.invoice_number || task.invoice
              }}</router-link>
            </p>
            <Button
              v-else-if="done"
              :label="t('tasks.changeBilling')"
              size="small"
              text
              class="ms-auto"
              @click="completeDialog?.open(task)"
            />
          </section>

          <Tabs v-model:value="tab">
            <TabList>
              <Tab value="entries">{{ t('time.title') }}</Tab>
              <Tab value="attachments">{{ t('customers.attachments') }}</Tab>
            </TabList>
            <TabPanels>
              <TabPanel value="entries" class="pt-4">
                <div class="flex justify-end mb-2">
                  <Button
                    :label="t('time.new')"
                    icon="iconify lucide--plus"
                    size="small"
                    text
                    @click="openEntry()"
                  />
                </div>
                <AppDataTable
                  :rows="entries"
                  :state-key="tableStateKeys.taskTimeEntries"
                  @row-click="openEntry"
                >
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
