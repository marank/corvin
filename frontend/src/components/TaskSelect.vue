<script setup lang="ts">
import Select from 'primevue/select'
import { computed, ref, watch } from 'vue'
import { tasksApi, type Task } from '../api'

// The open tasks of a customer (without one: all open tasks), plus the selected one.
// `all` offers finished tasks too, `exclude` leaves one task out (a task is not its own parent).
const props = defineProps<{
  customerId?: string | null
  all?: boolean
  exclude?: string
  placeholder?: string
}>()
const emit = defineEmits<{ select: [task: Task | null] }>()
const model = defineModel<string | null>()
const tasks = ref<Task[]>([])

const options = computed(() =>
  tasks.value
    .filter(
      (task) =>
        task.id !== props.exclude &&
        (props.all || task.status !== 'done' || task.id === model.value),
    )
    .map((task) => ({ id: task.id, label: [task.number, task.title].filter(Boolean).join(' ') })),
)

async function load() {
  const params = props.customerId ? `customer=${props.customerId}&` : ''
  tasks.value = (await tasksApi.list(`${params}page_size=500&ordering=-created_at`)).results
  // A task of another customer can't stay selected once the customer changes.
  if (model.value && !tasks.value.some((task) => task.id === model.value)) model.value = null
}

function onChange(id: string | null) {
  emit('select', tasks.value.find((task) => task.id === id) ?? null)
}

watch(() => props.customerId, load, { immediate: true })
</script>

<template>
  <!-- eslint-disable-next-line vuejs-accessibility/form-control-has-label -- a wrapper: the caller labels it (AppFormField). -->
  <Select
    v-model="model"
    :options="options"
    option-label="label"
    option-value="id"
    :placeholder="placeholder"
    filter
    show-clear
    class="w-full"
    @update:model-value="onChange"
  />
</template>
