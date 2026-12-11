<script setup lang="ts">
import { computed, useId } from 'vue'
import { useI18n } from 'vue-i18n'
import InputNumber from 'primevue/inputnumber'
import AppFormField from './ui/AppFormField.vue'
import AppSegmented from './ui/AppSegmented.vue'
import AppDateInput from './ui/AppDateInput.vue'
import AppDurationDisplay from './ui/AppDurationDisplay.vue'
import type { Task } from '../api'

// A task's billing as a form section, like a visit's trip: nothing, fixed hours or its time
// entries. The hours field takes the fixed hours and shows the entries' sum otherwise.
const props = defineProps<{
  loggedMinutes?: number
  disabled?: boolean
  invoiceId?: string | null
  invoiceNumber?: string | null
}>()
const billing = defineModel<Task['billing']>('billing', { required: true })
const hours = defineModel<number | null | undefined>('hours', { required: true })
const completedOn = defineModel<string | null | undefined>('completedOn', { required: true })
const { t } = useI18n()
const headingId = useId()
const options = computed(() =>
  (['none', 'fixed', 'entries'] as const).map((value) => ({
    value,
    label: t(`tasks.billings.${value}`),
  })),
)

const fixed = computed(() => billing.value === 'fixed')
const shownHours = computed(() => {
  if (fixed.value) return hours.value ?? null
  return billing.value === 'entries' ? (props.loggedMinutes ?? 0) / 60 : null
})
</script>

<template>
  <section class="mt-4" :aria-labelledby="headingId">
    <!-- A heading on the line, like the legends of the other forms' fieldsets. -->
    <div class="flex items-center gap-2 mb-4">
      <span class="w-2 border-t border-surface-200 dark:border-surface-700" />
      <h3 :id="headingId" class="font-medium">{{ t('tasks.billing') }}</h3>
      <span class="flex-1 border-t border-surface-200 dark:border-surface-700" />
      <template v-if="invoiceId">
        <small class="text-surface-500">
          {{ t('tasks.billedOn') }}
          <router-link :to="`/invoices/${invoiceId}`" class="text-primary">{{
            invoiceNumber || invoiceId
          }}</router-link>
        </small>
        <span class="w-2 border-t border-surface-200 dark:border-surface-700" />
      </template>
    </div>
    <div class="grid grid-cols-2 md:grid-cols-[auto_minmax(0,1fr)_minmax(0,1fr)] gap-4 items-start">
      <AppFormField
        field="billing"
        :label="t('tasks.billingKind')"
        class="col-span-2 md:col-span-1"
      >
        <AppSegmented
          v-model="billing"
          :options="options"
          :disabled="disabled"
          class="whitespace-nowrap"
        />
      </AppFormField>
      <AppFormField field="fixed_hours" :label="t('tasks.fixedHours')">
        <InputNumber
          :model-value="shownHours"
          :min="0"
          :max-fraction-digits="2"
          :disabled="disabled || !fixed"
          suffix=" h"
          fluid
          @update:model-value="(value: number | null) => (hours = value)"
        />
        <small v-if="fixed && loggedMinutes" class="text-surface-500"
          >{{ t('tasks.logged') }}: <AppDurationDisplay :minutes="loggedMinutes"
        /></small>
      </AppFormField>
      <AppFormField field="completed_on" :label="t('tasks.completedOn')">
        <AppDateInput
          :model-value="completedOn ?? null"
          :disabled="disabled"
          @update:model-value="(value) => (completedOn = value)"
        />
      </AppFormField>
    </div>
  </section>
</template>
