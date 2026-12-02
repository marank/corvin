<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import Button from 'primevue/button'
import Column from 'primevue/column'
import InputNumber from 'primevue/inputnumber'
import InputText from 'primevue/inputtext'
import Textarea from 'primevue/textarea'
import AppCheckboxField from './ui/AppCheckboxField.vue'
import AppDataTable from './ui/AppDataTable.vue'
import AppEnumSelect from './ui/AppEnumSelect.vue'
import AppFormField from './ui/AppFormField.vue'
import AppIconButton from './ui/AppIconButton.vue'
import AppModal from './ui/AppModal.vue'
import AppNumberDisplay from './ui/AppNumberDisplay.vue'
import { taxRulesApi, type TaxRule } from '../api'
import { useNotify } from '../composables/useNotify'
import { useConfirmDelete } from '../composables/useConfirmDelete'
import { tableStateKeys } from '../tableStateKeys'
import { taxCategoryValues } from '../utils/enums'

// How invoices are taxed: standard taxation, small business (§ 19 UStG), reverse charge …
const { t } = useI18n()
const notify = useNotify()
const confirmDelete = useConfirmDelete()
const rules = ref<TaxRule[]>([])
const modal = ref<InstanceType<typeof AppModal>>()
const editing = ref<TaxRule | null>(null)
const form = ref<Partial<TaxRule>>({})
const emptyForm = (): Partial<TaxRule> => ({
  name: '',
  category: 'S',
  rate: 19,
  note: '',
  is_default: false,
})

async function load() {
  rules.value = (await taxRulesApi.list('page_size=500')).results
}
onMounted(() => load().catch((e: unknown) => notify.error(e)))

function open(rule?: TaxRule) {
  editing.value = rule ?? null
  form.value = rule ? { ...rule, rate: Number(rule.rate) } : emptyForm()
  modal.value?.open()
}

async function save() {
  // Only the standard rate charges tax.
  const data = { ...form.value, rate: form.value.category === 'S' ? form.value.rate : 0 }
  try {
    if (editing.value) await taxRulesApi.update(editing.value.id, data)
    else await taxRulesApi.create(data)
    modal.value?.close()
    notify.ok(t('common.saved'))
    await load()
  } catch (e) {
    notify.error(e)
  }
}

function remove(rule: TaxRule) {
  confirmDelete(async () => {
    await taxRulesApi.remove(rule.id)
    await load()
  })
}
</script>

<template>
  <div>
    <div class="flex items-center gap-3 mb-2">
      <h3 class="font-semibold">{{ t('taxRules.title') }}</h3>
      <Button
        :label="t('taxRules.newRule')"
        icon="iconify lucide--plus"
        size="small"
        class="ms-auto"
        @click="open()"
      />
    </div>
    <AppDataTable :rows="rules" :state-key="tableStateKeys.taxRules" @row-click="open">
      <Column class="app-text" field="name" :header="t('common.name')" header-style="width: 9rem" />
      <Column field="is_default" :header="t('taxRules.default')" header-style="width: 5.5rem">
        <template #body="{ data }"
          ><i
            v-if="data.is_default"
            class="iconify lucide--check"
            :aria-label="t('taxRules.default')"
        /></template>
      </Column>
      <Column field="category" :header="t('taxRules.category')" header-style="width: 8rem">
        <template #body="{ data }">{{ t(`taxRules.categories.${data.category}`) }}</template>
      </Column>
      <Column class="app-num" field="rate" :header="t('taxRules.rate')" header-style="width: 8rem">
        <template #body="{ data }"
          ><AppNumberDisplay :value="data.rate" :maximum-fraction-digits="2" /> %</template
        >
      </Column>
      <Column class="app-text app-fill" field="note" :header="t('taxRules.note')" />
      <Column :reorderable-column="false">
        <template #body="{ data }">
          <AppIconButton
            icon="iconify lucide--trash-2"
            severity="danger"
            :label="t('common.delete')"
            @click.stop="remove(data)"
          />
        </template>
      </Column>
    </AppDataTable>

    <AppModal
      ref="modal"
      :form="form"
      :title="editing ? t('taxRules.editRule') : t('taxRules.newRule')"
      @confirm="save"
    >
      <div class="flex flex-col gap-4">
        <AppFormField field="name" :label="t('common.name')" required
          ><InputText v-model="form.name" class="w-full"
        /></AppFormField>
        <AppFormField field="category" :label="t('taxRules.category')" required>
          <AppEnumSelect
            v-model="form.category"
            :options="taxCategoryValues"
            label-prefix="taxRules.categories"
            class="w-full"
          />
        </AppFormField>
        <AppFormField v-if="form.category === 'S'" field="rate" :label="t('taxRules.rate')" required
          ><InputNumber v-model="form.rate" :min="0" :min-fraction-digits="2" class="w-full"
        /></AppFormField>
        <AppFormField field="note" :label="t('taxRules.note')"
          ><Textarea v-model="form.note" rows="3" class="w-full"
        /></AppFormField>
        <AppCheckboxField
          v-model="form.is_default"
          :label="t('taxRules.isDefault')"
          class="self-start!"
        />
      </div>
    </AppModal>
  </div>
</template>
