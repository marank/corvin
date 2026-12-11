<script setup lang="ts">
import { computed, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import InputNumber from 'primevue/inputnumber'
import AppModal from './ui/AppModal.vue'
import AppFormField from './ui/AppFormField.vue'
import AppSegmented from './ui/AppSegmented.vue'
import AppDateInput from './ui/AppDateInput.vue'
import AppDurationDisplay from './ui/AppDurationDisplay.vue'
import { tasksApi, type Task } from '../api'
import { useNotify } from '../composables/useNotify'
import { isoDate } from '../dateTimeInput'

// Completes a task and sets what it bills: nothing, fixed hours or its time entries.
const emit = defineEmits<{ done: [task: Task] }>()
const { t } = useI18n()
const notify = useNotify()
const modal = ref<InstanceType<typeof AppModal>>()
const task = ref<Task | null>(null)
const saving = ref(false)
const form = ref<{
  billing: Task['billing']
  fixed_hours: number | null
  completed_on: string | null
}>({ billing: 'none', fixed_hours: null, completed_on: isoDate() })

// Fixed hours need a customer to bill, entries need entries.
const options = computed(() =>
  (['none', 'fixed', 'entries'] as const)
    .filter(
      (billing) =>
        billing === 'none' ||
        (billing === 'fixed' ? !!task.value?.customer : !!task.value?.logged_minutes),
    )
    .map((value) => ({ value, label: t(`tasks.billings.${value}`) })),
)

function suggested(row: Task): Task['billing'] {
  if (row.status === 'done') return row.billing
  if (row.logged_minutes) return 'entries'
  return row.customer ? 'fixed' : 'none'
}

function open(row: Task) {
  task.value = row
  form.value = {
    billing: suggested(row),
    fixed_hours: row.fixed_hours == null ? null : Number(row.fixed_hours),
    completed_on: row.completed_on ?? isoDate(),
  }
  modal.value?.open()
}

async function save() {
  if (!task.value) return
  saving.value = true
  try {
    const fixed = form.value.billing === 'fixed'
    const saved = await tasksApi.complete(task.value.id, {
      billing: form.value.billing,
      fixed_hours: fixed ? form.value.fixed_hours : null,
      completed_on: form.value.completed_on,
    })
    modal.value?.close()
    emit('done', saved)
  } catch (e) {
    notify.error(e)
  } finally {
    saving.value = false
  }
}

defineExpose({ open })
</script>

<template>
  <AppModal
    ref="modal"
    :title="t('tasks.completeTitle')"
    :confirm-label="t('tasks.complete')"
    :loading="saving"
    size="sm"
    @confirm="save"
  >
    <div class="flex flex-col gap-4">
      <AppFormField field="billing" :label="t('tasks.billing')">
        <AppSegmented v-model="form.billing" :options="options" fluid />
      </AppFormField>
      <div class="grid grid-cols-2 gap-3">
        <AppFormField
          v-if="form.billing === 'fixed'"
          field="fixed_hours"
          :label="t('tasks.fixedHours')"
          required
        >
          <InputNumber v-model="form.fixed_hours" :min="0" :max-fraction-digits="2" fluid />
        </AppFormField>
        <AppFormField field="completed_on" :label="t('tasks.completedOn')">
          <AppDateInput v-model="form.completed_on" />
        </AppFormField>
      </div>
      <p v-if="task?.logged_minutes" class="text-sm text-surface-500">
        {{ t('tasks.logged') }}: <AppDurationDisplay :minutes="task.logged_minutes" />
      </p>
    </div>
  </AppModal>
</template>
