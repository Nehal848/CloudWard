import { useState } from 'react';
import { Link } from 'react-router-dom';
import { cardMotionProps } from '../utils/cardMotion';

const CHECKLIST_ITEMS = [
  ['1. Enable daily CUR Parquet in S3', 'Configure AWS Data Exports (CUR 2.0) to deliver daily Parquet files to a private KMS encrypted S3 bucket.'],
  ['2. Activate user:Project cost allocation tag', 'Enable the user:Project tag in AWS Billing so spend groups cleanly per team, lab, or club.'],
  ['3. Deploy DynamoDB rules and notification state tables', 'Deploy RulesTable and StateTable via deploy/template.yaml with conditional writes and DETECTED -> PENDING -> SENT lifecycle tracking.'],
  ['4. Configure EventBridge Scheduler and Athena query Lambda', 'Schedule daily checks with least-privilege IAM roles and attach an SQS dead letter queue.'],
  ['5. Verify SES sender and Cognito admin pool', 'Verify your SES identity for owner emails and assign users to Cognito FinOps or Viewer groups.'],
];

const FAQS = [
  ['How are shared AWS accounts separated by project?', 'Resources are tagged with the user:Project cost allocation tag. Athena queries daily Cost and Usage Report 2.0 Parquet rows by that tag and AWS account ID so each team sees its own budget utilization.'],
  ['Why use CUR Parquet and Athena instead of the Cost Explorer API?', 'Cost Explorer API charges per paginated request across projects and dimensions. Querying partitioned S3 Parquet files with Athena stays fast, auditable, and inexpensive for daily monitoring.'],
  ['How does SHA 256 breach fingerprinting prevent alert fatigue?', 'CloudWard uses compute_breach_id to hash project_id | billing_period into a single breach identity per project and month, separated from notification severity (DETECTED -> PENDING -> SENT). Once a severity tier is marked SENT, repeat checks and top cost driver shifts update summaries silently without duplicate alerts until severity escalates (for example WATCH -> WARN, FORECAST_CRIT -> CRIT).'],
  ['How does month end forecasting work?', 'After at least 7 elapsed days in the billing period (MIN_FORECAST_DAYS = 7), CloudWard applies a linear run-rate extrapolation (actual spend / days elapsed * days in billing month) alongside a data-maturity indicator (INSUFFICIENT_DATA, PROVISIONAL, ESTABLISHED).'],
  ['What happens to untagged AWS spend?', 'Any cost line item without a tracked user:Project tag is grouped under unassigned and surfaced in Tag Coverage metrics for FinOps review in AWS Billing or IaC.'],
  ['How is billing data secured?', 'CUR files stay inside your private KMS encrypted S3 bucket. Each Lambda function runs with a least-privilege IAM role, and API routes enforce Cognito JWT groups (Viewer read-only vs FinOps read/write).'],
  ['How are failed daily checks or email errors handled?', 'Failed project evaluations route to an SQS dead letter queue with CloudWatch alarms. Notification delivery follows DETECTED -> PENDING -> SENT so SES/SNS failures remain retryable without duplicate successful emails.'],
  ['What is the monthly operating cost?', 'Roughly $1 to $3 per month for daily checks across ~50 projects. Confirm exact estimates for your AWS region using scripts/cost_estimate.py and the AWS Pricing Calculator.'],
];

export default function DocsPage() {
  const [checked, setChecked] = useState([false, false, false, false, false]);
  const doneCount = checked.filter(Boolean).length;

  function toggleItem(idx) {
    setChecked((prev) => prev.map((v, i) => (i === idx ? !v : v)));
  }

  return (
    <div className="pt-32 pb-20 px-4 sm:px-6 max-w-4xl mx-auto space-y-16">
      <header className="max-w-[680px] space-y-3">
        <nav aria-label="Breadcrumb" className="caption-3 text-inkMuted flex items-center gap-2">
          <Link to="/" className="hover:text-inkPrimary transition-colors duration-300">Overview</Link>
          <span>/</span>
          <span className="text-cobalt">Docs and FAQ</span>
        </nav>
        <h1 className="heading-2 text-inkPrimary">Deployment checklist and FAQ</h1>
        <p className="body-3 text-inkSecondary">
          Follow the five step AWS setup sequence below and review answers matching CloudWard&apos;s Phase 1–4 implementation.
        </p>
      </header>

      <section {...cardMotionProps} className="cloud-hover-card bg-card border border-line rounded-2xl p-6 space-y-5">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2 className="title-2 text-inkPrimary">Deployment checklist (local browser tracking)</h2>
            <p className="caption-2 text-inkSecondary">Track each configuration milestone as you deploy CloudWard in your AWS account.</p>
          </div>
          <span className="px-3 py-1 rounded-lg bg-inset border border-line caption-3 font-mono text-navyDeep">
            {doneCount} of {CHECKLIST_ITEMS.length} completed
          </span>
        </div>

        <div className="h-2 w-full rounded-full bg-inset overflow-hidden">
          <div className="h-full bg-cobalt bar-fill" style={{ transform: `scaleX(${doneCount / CHECKLIST_ITEMS.length})` }} />
        </div>

        <div className="space-y-3">
          {CHECKLIST_ITEMS.map(([title, desc], idx) => (
            <label key={title} className="flex items-start gap-3 rounded-xl bg-subtle border border-line p-4 cursor-pointer hover:bg-inset transition-colors duration-300">
              <input type="checkbox" checked={checked[idx]} onChange={() => toggleItem(idx)} className="mt-1 w-4 h-4 accent-navyMid" />
              <div>
                <div className="title-4 text-inkPrimary">{title}</div>
                <div className="caption-2 text-inkSecondary">{desc}</div>
              </div>
            </label>
          ))}
        </div>
      </section>

      <section className="space-y-6">
        <h2 className="heading-3 text-inkPrimary">Frequently asked questions</h2>
        <div className="space-y-3">
          {FAQS.map(([q, a]) => (
            <details key={q} {...cardMotionProps} className="cloud-hover-card bg-card border border-line rounded-2xl p-5">
              <summary className="flex items-center justify-between gap-4 cursor-pointer title-3 text-inkPrimary list-none focus-visible:outline-2 focus-visible:outline-cobalt rounded">
                <span>{q}</span>
                <span className="faq-plus text-navyMid text-xl font-mono" aria-hidden="true">+</span>
              </summary>
              <p className="body-6 text-inkSecondary mt-3">{a}</p>
            </details>
          ))}
        </div>
      </section>

      <section {...cardMotionProps} className="cloud-hover-card bg-card border border-lineStrong rounded-2xl p-6 space-y-4">
        <h2 className="title-2 text-inkPrimary">Deployment artifacts in repository</h2>
        <p className="body-6 text-inkSecondary">
          All infrastructure templates, SAM stack definitions, and Athena queries live directly in the repository under <code className="font-mono text-navyDeep">deploy/template.yaml</code> and <code className="font-mono text-navyDeep">README.md</code>.
        </p>
        <div className="rounded-lg bg-inset border border-line p-4 font-mono caption-4 text-navyDeep space-y-1.5">
          <div># Local React + Python server</div>
          <div>cd frontend &amp;&amp; npm run build &amp;&amp; cd .. &amp;&amp; python scripts/serve.py --port 8080</div>
          <div className="pt-2"># AWS SAM serverless deployment</div>
          <div>sam build -t deploy/template.yaml &amp;&amp; sam deploy --guided</div>
        </div>
      </section>
    </div>
  );
}
