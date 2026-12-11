import { useConfirm } from 'primevue/useconfirm'
import { useI18n } from 'vue-i18n'

// Asks before a task is marked done.
export function useConfirmComplete() {
  const confirm = useConfirm()
  const { t } = useI18n()
  return (complete: () => unknown) =>
    confirm.require({
      header: t('tasks.complete'),
      message: t('tasks.completeConfirm'),
      icon: 'iconify lucide--circle-check',
      rejectLabel: t('common.no'),
      rejectProps: { text: true },
      acceptLabel: t('common.yes'),
      accept: () => void complete(),
    })
}
