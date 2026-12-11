import { useState } from 'react';
import { Link } from 'react-router-dom';
import { cardMotionProps } from '../utils/cardMotion';

const CHECKLIST_ITEMS = [
  ['1. Enable daily CUR Parquet in S3', 'Configure AWS Cost and Usage Report to deliver daily Parquet files to a private KMS encrypted S3 bucket.'],
  ['2. Activate user:Project cost allocation tag', 'Enable the user:Project tag in AWS Billing so spend groups cleanly per team, lab, or club.'],
  ['3. Deploy DynamoDB budgets and fingerprints tables', 'Create tables for project rules and SHA 256 breach keys with conditional write enforcement.'],
  ['4. Configure EventBridge Scheduler and Athena query Lambda', 'Schedule daily checks with least privilege IAM roles and attach an SQS dead letter queue.'],
  ['5. Verify SES sender and Cognito admin pool', 'Verify your SES domain for owner emails and add team leads to the Cognito admin group.'],
];

const FAQS = [
  ['How are shared AWS accounts separated by project?', 'Resources are tagged with the user:Project cost allocation tag. Athena aggregates daily Cost and Usage Report Parquet rows by that tag so each team or lab sees its own budget utilization.'],
  ['Why use CUR Parquet and Athena instead of the Cost Explorer API?', 'Cost Explorer API charges per paginated request and can get expensive across many projects. Querying partitioned S3 Parquet files with Athena stays fast and costs pennies per month.'],
  ['How does SHA 256 deduplication stop alert fatigue?', 'Every breach computes SHA 256(project | period | tier | top driver) and writes it to DynamoDB with a conditional write. If the key already exists, no repeat email is sent until the tier escalates or a new top driver takes over.'],
  ['How does month end forecasting escalate to CRIT?', 'Cost Watch extrapolates current spend across 30 days, such as $412 divided by 18 days multiplied by 30 equaling $687. Whenever the forecasted total reaches 100% or more of budget, the alert escalates to CRIT immediately.'],
  ['What happens to untagged AWS spend?', 'Any cost line item without a user:Project tag is grouped into an unassigned bucket so FinOps leads can review and attribute it from the Admin console.'],
  ['How is billing data secured?', 'CUR files stay inside your private KMS encrypted S3 bucket. Each Lambda function runs with a dedicated least privilege IAM role granted strictly read only access to billing data.'],
  ['How are failed daily checks caught?', 'Failed Lambda invocations are routed to an Amazon SQS dead letter queue and trigger CloudWatch alarms so operators can inspect and replay the job.'],
  ['What is the monthly operating cost?', 'About $1 to $3 per month for daily checks on roughly 50 projects. Always confirm exact estimates for your AWS region in the AWS Pricing Calculator.'],
];

export default function DocsPage() {
  const [checked, setChecked] = useState([false, false, false, false, false]);
  const [email, setEmail] = useState('');
  const [feedback, setFeedback] = useState({ text: '', isError: false });

  const doneCount = checked.filter(Boolean).length;

  function toggleItem(idx) {
    setChecked((prev) => prev.map((v, i) => (i === idx ? !v : v)));
  }

  function handleGuideSubmit(e) {
    e.preventDefault();
    const trimmed = email.trim();
    if (!trimmed || !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(trimmed)) {
      setFeedback({ text: 'Enter a valid work email address to continue.', isError: true });
      return;
    }
    setFeedback({ text: `Deployment guide sent to ${trimmed}.`, isError: false });
    setEmail('');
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
          Follow the five step AWS setup sequence below and review answers to the most common engineering and FinOps questions.
        </p>
      </header>

      <section {...cardMotionProps} className="cloud-hover-card bg-card border border-line rounded-2xl p-6 space-y-5">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2 className="title-2 text-inkPrimary">Interactive deployment checklist</h2>
            <p className="caption-2 text-inkSecondary">Check off each step as you configure Cost Watch in your AWS account.</p>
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
        <h2 className="title-2 text-inkPrimary">Request deployment guide</h2>
        <p className="body-6 text-inkSecondary">Get the complete Terraform module outline, Athena SQL queries, and IAM policy templates by email.</p>
        <form onSubmit={handleGuideSubmit} noValidate className="space-y-3 max-w-xl">
          <div className="flex flex-col sm:flex-row gap-3">
            <input
              type="email"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              placeholder="finops.lead@campuslab.edu"
              aria-label="Work email"
              className="flex-1 rounded-lg bg-subtle border border-lineStrong px-3 py-2 body-6 text-inkPrimary placeholder:text-inkMuted focus-visible:outline-2 focus-visible:outline-cobalt"
            />
            <button type="submit" className="btn-primary button-sm whitespace-nowrap">Request deployment guide</button>
          </div>
          <p role="status" aria-live="polite" className={`caption-2 min-h-[20px] ${feedback.isError ? 'text-critText' : 'text-calmText'}`}>
            {feedback.text}
          </p>
        </form>
      </section>
    </div>
  );
}
