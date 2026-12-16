// 15-Dec: limit 4 of the Isolation Forest on the Machine Health page: the data here is simulated. A static panel (no
// API call): what the plant would need to give for real use, and how the loop would run there.
import { ClipboardList, Database, Flag, GraduationCap, ScanSearch, UserRound } from 'lucide-react'
import { cn } from '@/lib/utils'
import { CAPTION, NOTE } from './maintenanceParts'

const NEEDS: { title: string; text: string }[] = [
  {
    title: 'Sensor readings',
    text: 'Temperature, spindle speed, torque, vibration and motor current, with a time stamp. Many CNC controllers already record these.',
  },
  { title: 'The maintenance log', text: 'Which machine, when, and why: the breakdowns, repairs and services as the technicians write them down.' },
  { title: 'A few months of both', text: 'Enough normal running to learn what normal looks like, and a few real faults to check against.' },
]

const STEPS: { icon: typeof Flag; title: string; text: string }[] = [
  { icon: Flag, title: 'Flag', text: 'The Isolation Forest raises an alarm after 3 unusual readings in a row.' },
  { icon: ScanSearch, title: 'Show the input', text: 'The page shows the reading furthest from normal, e.g. torque well above normal.' },
  { icon: UserRound, title: 'Technician records the cause', text: 'Confirm the fault with its cause, or mark a false alarm.' },
  { icon: GraduationCap, title: 'Retrain', text: 'The next ML run learns the confirmed causes and the false alarms.' },
]

export default function MaintenanceRealData({ className }: { className?: string }) {
  return (
    <div className={cn('flex min-w-0 flex-col gap-3', className)} data-real-data="">
      <h4 className="m-0 flex items-center gap-2 text-[13.5px] font-semibold text-heading">
        <Database aria-hidden="true" className="size-4 text-primary" />What we need from the plant for real use
      </h4>
      <ul className="m-0 grid list-none grid-cols-1 gap-2.5 p-0 @min-[900px]:grid-cols-3" aria-label="What we need from the plant">
        {NEEDS.map((n) => (
          <li key={n.title} className="flex min-w-0 flex-col gap-1 rounded-lg border border-border bg-muted px-3.5 py-3">
            <span className="flex items-center gap-1.5 font-semibold text-heading">
              <ClipboardList aria-hidden="true" className="size-4 flex-none text-muted-foreground" />{n.title}
            </span>
            <span className="text-[12.5px] leading-relaxed text-muted-foreground">{n.text}</span>
          </li>
        ))}
      </ul>
      <div className={CAPTION}>How it would run at the plant</div>
      <ol className="m-0 grid list-none grid-cols-1 gap-2.5 p-0 @min-[760px]:grid-cols-2 @min-[1100px]:grid-cols-4" aria-label="How it would run">
        {STEPS.map((s, i) => (
          <li key={s.title} className="flex min-w-0 items-start gap-2.5 rounded-lg border border-border px-3.5 py-3" data-step={i + 1}>
            <span aria-hidden="true" className="flex size-7 flex-none items-center justify-center rounded-full bg-primary-soft text-[12px] font-semibold text-primary">
              {i + 1}
            </span>
            <span className="min-w-0">
              <span className="flex items-center gap-1.5 font-semibold text-heading"><s.icon aria-hidden="true" className="size-3.5" />{s.title}</span>
              <span className="block text-[12.5px] leading-relaxed text-muted-foreground">{s.text}</span>
            </span>
          </li>
        ))}
      </ol>
      <p className={cn(NOTE, 'm-0')}>
        Until then every number on this page comes from simulated machines and a simulated fault - it shows the method,
        not the plant.
      </p>
    </div>
  )
}
