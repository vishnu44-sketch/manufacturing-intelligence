// 22-Dec (owner's request items 3 and 6): the buttons in a Product Lifecycle stage popup that open the machine and
// quality popups (a second dialog on the same page, loaded lazily):
//   Quality at this stage        every stage (LifecycleQualityPopup.tsx);
//   Machine health and failures  the Production stage, beside its machine-health ML blocks (LifecycleMachinesPopup.tsx).
import { Gauge, ShieldCheck } from 'lucide-react'
import { Suspense, lazy, useEffect, useState } from 'react'
import { Button } from '@/components/ui/button'
import type { LifecycleMl, LifecycleStageKey } from '../lifecycleTypes'
import { CAPTION } from './LifecycleParts'
import type { Labels } from './LifecycleInsightParts'
import { type LifecycleScope, STAGE_TITLE } from './lifecycleData'

const MachinesPopup = lazy(() => import('./LifecycleMachinesPopup'))
const QualityPopup = lazy(() => import('./LifecycleQualityPopup'))

/** The ML blocks the machine popup belongs to (lifecycle_v2.ML_AT, Production). */
export const MACHINE_ML = ['machine_health', 'machine_anomaly']

export interface InsightLaunchProps {
  stageKey: LifecycleStageKey
  ml: LifecycleMl[]
  scope: LifecycleScope
  labels?: Labels
  onStage: (scope: LifecycleScope, stage: LifecycleStageKey) => void
}

export function InsightLaunch({ stageKey, ml, scope, labels, onStage }: InsightLaunchProps) {
  const [open, setOpen] = useState<'machines' | 'quality' | null>(null)
  useEffect(() => setOpen(null), [stageKey])
  const machines = stageKey === 'production' || ml.some((m) => MACHINE_ML.includes(m.key))
  return (
    <div className="flex min-w-0 flex-col gap-1.5 rounded-lg border border-dashed border-primary/40 px-3 py-2" data-insight-launch="">
      <span className={CAPTION}>KPIs and charts</span>
      <div className="flex min-w-0 flex-wrap gap-1.5">
        <Button type="button" variant="outline" size="xs" data-open-quality={stageKey}
          title={`Quality KPIs and charts of ${STAGE_TITLE[stageKey]}, with drill down to every record`}
          onClick={() => setOpen('quality')}>
          <ShieldCheck aria-hidden="true" />Quality at this stage
        </Button>
        {machines && (
          <Button type="button" variant="outline" size="xs" data-open-machines=""
            title="Each machine while running: readings, anomalies and the failure types that may occur"
            onClick={() => setOpen('machines')}>
            <Gauge aria-hidden="true" />Machine health and failures
          </Button>
        )}
      </div>
      {open && (
        <Suspense fallback={null}>
          {open === 'machines'
            ? <MachinesPopup scope={scope} labels={labels} onClose={() => setOpen(null)} onStage={onStage} />
            : <QualityPopup stage={stageKey} scope={scope} labels={labels} onClose={() => setOpen(null)} onStage={onStage} />}
        </Suspense>
      )}
    </div>
  )
}
