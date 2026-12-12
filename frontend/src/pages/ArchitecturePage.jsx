import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { PIPELINE_STEPS } from '../data/pipelineSteps';
import { cardMotionProps } from '../utils/cardMotion';

const PHASES = [
  { id: 'all', label: 'All 9 steps' },
  { id: '1', label: 'Ingest & Query' },
  { id: '2', label: 'Evaluate & Forecast' },
  { id: '3', label: 'Deduplicate & Notify' },
];

export default function ArchitecturePage() {
  const [activePhase, setActivePhase] = useState('all');
  const [activeIdx, setActiveIdx] = useState(0);
  const [isRunning, setIsRunning] = useState(false);

  useEffect(() => {
    if (!isRunning) return undefined;
    const timer = setInterval(() => {
      setActiveIdx((prev) => {
        if (prev + 1 >= PIPELINE_STEPS.length) {
          setIsRunning(false);
          return prev;
        }
        return prev + 1;
      });
    }, 450);
    return () => clearInterval(timer);
  }, [isRunning]);

  const visibleSteps = activePhase === 'all'
    ? PIPELINE_STEPS
    : PIPELINE_STEPS.filter((s) => s.phase === activePhase);
  const currentStep = PIPELINE_STEPS[activeIdx];

  function handlePhaseClick(phaseId) {
    setActivePhase(phaseId);
    const first = phaseId === 'all' ? 0 : PIPELINE_STEPS.findIndex((s) => s.phase === phaseId);
    setActiveIdx(first >= 0 ? first : 0);
  }

  function handleRunCheck() {
    if (isRunning) return;
    setActivePhase('all');
    setActiveIdx(0);
    setIsRunning(true);
  }

  return (
    <div className="pt-32 pb-20 px-4 sm:px-6 max-w-6xl mx-auto space-y-16">
      <header className="max-w-[680px] space-y-3">
        <nav aria-label="Breadcrumb" className="caption-3 text-inkMuted flex items-center gap-2">
          <Link to="/" className="hover:text-inkPrimary transition-colors duration-300">Overview</Link>
          <span>/</span>
          <span className="text-cobalt">Architecture</span>
        </nav>
        <div className="inline-flex items-center gap-2 px-3 py-1 rounded-full bg-inset border border-line caption-4 font-mono text-navyMid">
          <span>Static Architecture Walkthrough · Client Visualization (no backend calls)</span>
        </div>
        <h1 className="heading-2 text-inkPrimary">Nine step serverless AWS pipeline</h1>
        <p className="body-3 text-inkSecondary">
          Every morning, EventBridge Scheduler triggers a read only Lambda check over daily S3 Parquet billing files, computes forecasts, ranks drivers, and tracks retryable alert states in DynamoDB.
        </p>
      </header>

      <section className="space-y-6">
        <div className="space-y-2">
          <h2 className="heading-4 text-inkPrimary">Role-based access &amp; navigation flow</h2>
          <p className="body-6 text-inkSecondary">
            Landing &rarr; Login &rarr; Role check (Cognito group) &rarr; Dashboard. Green views are available to all signed-in users; purple actions are FinOps-only and enforced with HTTP 403 on the server.
          </p>
        </div>

        <div className="rounded-2xl bg-card border border-line p-6 space-y-6">
          <div className="flex flex-wrap items-center justify-center gap-4 text-center font-mono caption-4">
            <div className="rounded-xl bg-inset border border-line px-4 py-2.5 text-navyDeep">Overview (/)</div>
            <span className="text-inkMuted">&rarr;</span>
            <div className="rounded-xl bg-inset border border-line px-4 py-2.5 text-navyDeep">Login (/login)</div>
            <span className="text-inkMuted">&rarr;</span>
            <div className="rounded-xl bg-watchBg border border-watchBorder px-4 py-2.5 text-watchText">
              Role check (Cognito group: Viewer / FinOps)
            </div>
            <span className="text-inkMuted">&rarr;</span>
            <div className="rounded-xl bg-calmBg border border-calmBorder px-4 py-2.5 text-calmText font-semibold">Dashboard</div>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-2 gap-4 font-mono caption-4">
            <div className="rounded-xl bg-calmBg/60 border border-calmBorder p-4 space-y-2">
              <div className="title-4 text-calmText">All signed-in users (Viewer + FinOps)</div>
              <ul className="space-y-1 text-inkSecondary caption-5">
                <li>• Dashboard (/), Project detail (/projects/:id)</li>
                <li>• Alerts (/alerts, tier filter) &amp; Alert summary (drivers, fingerprint, owner)</li>
                <li>• Unassigned spend (read-only), Budgets (/admin read-only)</li>
                <li>• FinOps Insights (/finops), Architecture, Simulator, Docs</li>
              </ul>
            </div>
            <div className="rounded-xl bg-watchBg/70 border border-watchBorder p-4 space-y-2">
              <div className="title-4 text-watchText">FinOps only (hidden from Viewer · 403 enforced)</div>
              <ul className="space-y-1 text-inkSecondary caption-5">
                <li>• Budgets: Edit budgets, thresholds, unassigned-spend ownership &amp; Change history</li>
                <li>• Run check (date picker + manual evaluation)</li>
                <li>• Cost Intelligence: Acknowledge, Dismiss &amp; Reopen recommendations</li>
              </ul>
            </div>
          </div>
        </div>
      </section>

      <section className="space-y-6">
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div role="tablist" aria-label="Pipeline phase filters" className="flex flex-wrap items-center gap-2">
            {PHASES.map((p) => {
              const sel = activePhase === p.id;
              return (
                <button
                  key={p.id}
                  type="button"
                  role="tab"
                  aria-selected={sel}
                  onClick={() => handlePhaseClick(p.id)}
                  className={`px-3 py-2 rounded-lg border caption-3 transition-colors duration-300 focus-visible:outline-2 focus-visible:outline-cobalt ${
                    sel
                      ? 'border-navyMid bg-navyMid text-white'
                      : 'border-line bg-card text-inkSecondary hover:bg-inset'
                  }`}
                >
                  {p.label}
                </button>
              );
            })}
          </div>

          <button
            type="button"
            disabled={isRunning}
            onClick={handleRunCheck}
            className="btn-primary button-sm inline-flex items-center gap-2"
          >
            <span>{isRunning ? 'Stepping through diagram...' : 'Animate pipeline flow'}</span>
          </button>
        </div>

        <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
          {visibleSteps.map((s) => {
            const idx = PIPELINE_STEPS.indexOf(s);
            const selected = idx === activeIdx;
            return (
              <button
                key={s.num}
                type="button"
                onClick={() => setActiveIdx(idx)}
                {...cardMotionProps}
                className={`cloud-hover-card text-left rounded-2xl p-5 border transition-colors duration-300 focus-visible:outline-2 focus-visible:outline-cobalt active:scale-[0.98] ${
                  selected ? 'bg-inset border-navyMid' : 'bg-card border-line hover:bg-inset'
                }`}
              >
                <div className="flex items-center justify-between gap-2 mb-3">
                  <span className="px-2 py-0.5 rounded bg-card border border-line caption-3 font-mono text-navyMid">{s.num}</span>
                  <span className="caption-5 font-mono text-cobalt">{s.service}</span>
                </div>
                <div className="title-3 text-inkPrimary mb-1">{s.title}</div>
                <p className="body-6 text-inkSecondary">{s.desc}</p>
              </button>
            );
          })}
        </div>

        <div {...cardMotionProps} className="cloud-hover-card bg-inset border border-lineStrong rounded-2xl p-4 sm:p-6 space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="flex items-center gap-3">
              <span className="px-2.5 py-1 rounded-lg bg-navyMid text-white caption-3 font-mono">Step {currentStep.num}</span>
              <h2 className="title-2 text-navyDeep">{currentStep.title}</h2>
            </div>
            <span className="px-3 py-1 rounded-lg bg-card border border-line caption-4 font-mono text-cobalt">{currentStep.service}</span>
          </div>

          <div className="grid grid-cols-1 lg:grid-cols-12 gap-4 items-start">
            <div className="lg:col-span-5 space-y-3">
              <div className="rounded-lg bg-card border border-line p-3 space-y-1">
                <div className="caption-5 font-mono text-inkMuted">Input</div>
                <div className="body-6 text-inkPrimary">{currentStep.input}</div>
              </div>
              <div className="rounded-lg bg-card border border-line p-3 space-y-1">
                <div className="caption-5 font-mono text-inkMuted">Output</div>
                <div className="body-6 text-inkPrimary">{currentStep.output}</div>
              </div>
            </div>
            <div className="lg:col-span-7 rounded-lg bg-card border border-line p-4 space-y-2">
              <div className="caption-5 font-mono text-inkMuted">{currentStep.label}</div>
              <pre className="caption-4 font-mono text-navyDeep whitespace-pre-wrap break-all m-0">{currentStep.code}</pre>
            </div>
          </div>
        </div>
      </section>

      <section className="space-y-6">
        <div className="max-w-[680px] space-y-2">
          <div className="caption-3 text-cobalt uppercase tracking-wider">Supporting features</div>
          <h2 className="heading-3 text-inkPrimary">Security, reliability, and scale built in</h2>
        </div>

        <div className="grid grid-cols-1 md:grid-cols-6 gap-6">
          <article {...cardMotionProps} className="cloud-hover-card md:col-span-3 bg-card border border-line rounded-2xl p-6 flex flex-col justify-between gap-4">
            <div className="space-y-2">
              <h3 className="title-2 text-inkPrimary">Admin side</h3>
              <p className="body-6 text-inkSecondary">A team lead signs in through Cognito and sets budgets through API Gateway and a config Lambda, which saves rules to DynamoDB.</p>
            </div>
            <div className="rounded-lg bg-inset border border-line p-3 flex flex-wrap items-center gap-2 font-mono caption-4 text-navyDeep">
              <span className="px-2 py-1 rounded bg-card border border-line">Cognito</span>
              <span className="text-inkMuted">→</span>
              <span className="px-2 py-1 rounded bg-card border border-line">API Gateway</span>
              <span className="text-inkMuted">→</span>
              <span className="px-2 py-1 rounded bg-card border border-line">Config Lambda</span>
              <span className="text-inkMuted">→</span>
              <span className="px-2 py-1 rounded bg-card border border-line">DynamoDB</span>
            </div>
          </article>

          <article {...cardMotionProps} className="cloud-hover-card md:col-span-3 bg-card border border-line rounded-2xl p-6 flex flex-col justify-between gap-4">
            <div className="space-y-2">
              <h3 className="title-2 text-inkPrimary">Security</h3>
              <p className="body-6 text-inkSecondary">Least privilege IAM role per function, KMS encryption at rest, and strictly read only access to billing data.</p>
            </div>
            <div className="rounded-lg bg-inset border border-line p-3 flex flex-wrap items-center gap-2 font-mono caption-4 text-navyDeep">
              <span className="px-2 py-1 rounded bg-card border border-line">IAM per function</span>
              <span className="px-2 py-1 rounded bg-card border border-line">KMS encrypted</span>
              <span className="px-2 py-1 rounded bg-card border border-line">Read only CUR</span>
            </div>
          </article>

          <article {...cardMotionProps} className="cloud-hover-card md:col-span-2 bg-card border border-line rounded-2xl p-6 flex flex-col justify-between gap-4">
            <div className="space-y-2">
              <h3 className="title-2 text-inkPrimary">Reliability</h3>
              <p className="body-6 text-inkSecondary">Failed checks route to an SQS dead letter queue and CloudWatch alarms notify operators.</p>
            </div>
            <div className="rounded-lg bg-inset border border-line p-3 flex items-center justify-between font-mono caption-4">
              <span className="text-navyDeep">SQS DLQ</span>
              <span className="px-2 py-0.5 rounded bg-calmBg border border-calmBorder text-calmText">CloudWatch OK</span>
            </div>
          </article>

          <article {...cardMotionProps} className="cloud-hover-card md:col-span-2 bg-card border border-line rounded-2xl p-6 flex flex-col justify-between gap-4">
            <div className="space-y-2">
              <h3 className="title-2 text-inkPrimary">Scale</h3>
              <p className="body-6 text-inkSecondary">Daily checks run in parallel per project so 50 or more teams evaluate in seconds.</p>
            </div>
            <div className="rounded-lg bg-inset border border-line p-3 space-y-1.5">
              <div className="h-1.5 w-full rounded bg-card overflow-hidden"><div className="h-full bg-cobalt bar-fill" style={{ transform: 'scaleX(0.92)' }} /></div>
              <div className="h-1.5 w-full rounded bg-card overflow-hidden"><div className="h-full bg-navyBright bar-fill" style={{ transform: 'scaleX(0.80)' }} /></div>
              <div className="h-1.5 w-full rounded bg-card overflow-hidden"><div className="h-full bg-navyMid bar-fill" style={{ transform: 'scaleX(0.86)' }} /></div>
            </div>
          </article>

          <article {...cardMotionProps} className="cloud-hover-card md:col-span-2 bg-card border border-line rounded-2xl p-6 flex flex-col justify-between gap-4">
            <div className="space-y-2">
              <h3 className="title-2 text-inkPrimary">Untagged spend</h3>
              <p className="body-6 text-inkSecondary">Any resource without a project tag routes to an unassigned bucket for FinOps review.</p>
            </div>
            <div className="rounded-lg bg-inset border border-line p-3 flex items-center justify-between font-mono caption-4">
              <span className="text-inkSecondary">No tag</span>
              <span className="px-2 py-0.5 rounded bg-warnBg border border-warnBorder text-warnText">unassigned</span>
            </div>
          </article>
        </div>
      </section>

      <section {...cardMotionProps} className="cloud-hover-card bg-card border border-lineStrong rounded-2xl p-6 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2 className="heading-5 text-inkPrimary">Transparent monthly cost breakdown</h2>
            <p className="body-6 text-inkSecondary">Estimated for daily checks on roughly 50 projects. Confirm exact numbers in the AWS Pricing Calculator.</p>
          </div>
          <span className="px-3 py-1 rounded-lg bg-inset border border-line font-mono title-4 text-navyDeep">$1 to $3 / month</span>
        </div>

        <div className="overflow-x-auto">
          <table className="w-full text-left border-collapse">
            <thead>
              <tr className="border-b border-line caption-3 text-inkMuted">
                <th className="py-3 pr-4">AWS service</th>
                <th className="py-3 pr-4">Role in pipeline</th>
                <th className="py-3 text-right">Estimated monthly cost</th>
              </tr>
            </thead>
            <tbody className="body-6 text-inkSecondary">
              {[
                ['Amazon S3', 'Private CUR Parquet storage and breach summary archive', '~$0.40'],
                ['Amazon Athena', 'Daily partitioned SQL queries over Parquet columns', '~$0.85'],
                ['AWS Lambda', 'Daily check evaluator and config API functions', '~$0.20'],
                ['Amazon DynamoDB', 'Project budget rules and SHA 256 conditional writes', '~$0.15'],
                ['Amazon SNS and SES', 'Owner email and optional SMS breach alerts', '~$0.10'],
              ].map(([svc, role, cost]) => (
                <tr key={svc} className="border-b border-line last:border-b-0">
                  <td className="py-3 pr-4 font-mono text-navyDeep">{svc}</td>
                  <td className="py-3 pr-4">{role}</td>
                  <td className="py-3 text-right font-mono text-navyDeep">{cost}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
    </div>
  );
}
