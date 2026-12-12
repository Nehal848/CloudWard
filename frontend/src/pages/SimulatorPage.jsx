import { useEffect, useMemo, useState } from 'react';
import { Link } from 'react-router-dom';
import { cardMotionProps } from '../utils/cardMotion';

async function sha256Hex(message) {
  try {
    if (window.crypto && window.crypto.subtle) {
      const data = new TextEncoder().encode(message);
      const buf = await crypto.subtle.digest('SHA-256', data);
      return Array.from(new Uint8Array(buf))
        .map((b) => b.toString(16).padStart(2, '0'))
        .join('');
    }
  } catch {
    // Fallback below
  }
  let h = 2166136261;
  for (let i = 0; i < message.length; i += 1) {
    h ^= message.charCodeAt(i);
    h = Math.imul(h, 16777619);
  }
  return (h >>> 0).toString(16).padStart(8, '0').repeat(8);
}

const TIER_RANK = {
  OK: 0,
  WATCH: 1,
  WARN: 2,
  FORECAST_CRIT: 3,
  CRIT: 4,
};

const TIER_STYLES = {
  CRIT: 'bg-critBg border-critBorder text-critText',
  FORECAST_CRIT: 'bg-critBg border-critBorder text-critText',
  WARN: 'bg-warnBg border-warnBorder text-warnText',
  WATCH: 'bg-watchBg border-watchBorder text-watchText',
  OK: 'bg-calmBg border-calmBorder text-calmText',
};

export default function SimulatorPage() {
  const [budget, setBudget] = useState(500);
  const [day, setDay] = useState(18);
  const [ec2, setEc2] = useState(236);
  const [rds, setRds] = useState(98);
  const [s3, setS3] = useState(41);
  const [totalSpend, setTotalSpend] = useState(412);

  const [hash, setHash] = useState('Computing SHA 256...');
  const [copyStatus, setCopyStatus] = useState('');
  const [loading, setLoading] = useState(false);
  const [emailStatus, setEmailStatus] = useState('Ready to evaluate (local simulation)');
  const [emailSentBadge, setEmailSentBadge] = useState(null);
  // Maps breach identity SHA-256 -> highest notified severity rank (Phase 1 contract)
  const [storedStates, setStoredStates] = useState(() => ({}));
  const [ledger, setLedger] = useState([]);

  const state = useMemo(() => {
    const usedPct = Math.round((totalSpend / budget) * 100);
    const forecast = day >= 3 ? Math.round((totalSpend / day) * 30) : null;
    const forecastPct = forecast !== null ? Math.round((forecast / budget) * 100) : null;
    const actualTier =
      usedPct >= 100 ? 'CRIT' : usedPct >= 80 ? 'WARN' : usedPct >= 50 ? 'WATCH' : 'OK';
    const effectiveTier =
      actualTier !== 'CRIT' && forecastPct !== null && forecastPct >= 100
        ? 'FORECAST_CRIT'
        : actualTier;
    const ranked = [
      { name: 'EC2', cost: ec2 },
      { name: 'RDS', cost: rds },
      { name: 'S3', cost: s3 },
    ].sort((a, b) => b.cost - a.cost);
    const breachKind = effectiveTier === 'FORECAST_CRIT' ? 'forecast' : 'actual';
    const fpInput = `lab-ml|2026-11|${breachKind}`;
    return {
      usedPct,
      forecast: forecast ?? totalSpend,
      forecastPct: forecastPct ?? usedPct,
      tier: effectiveTier,
      ranked,
      topDriver: ranked[0].name,
      fpInput,
    };
  }, [budget, day, ec2, rds, s3, totalSpend]);

  useEffect(() => {
    let active = true;
    sha256Hex(state.fpInput).then((digest) => {
      if (active) setHash(digest);
    });
    return () => {
      active = false;
    };
  }, [state.fpInput]);

  const chart = useMemo(() => {
    const maxScale = Math.max(budget * 1.4, state.forecast * 1.15, totalSpend * 1.2, 600);
    const mapX = (d) => 48 + ((d - 1) / 29) * 452;
    const mapY = (usd) => Math.max(18, 162 - (usd / maxScale) * 138);
    const yBudget = mapY(budget);
    const xEnd = mapX(day);
    const yEnd = mapY(totalSpend);
    const xMid = mapX(Math.max(1.5, day * 0.5));
    const yMid = mapY(totalSpend * 0.45);
    const yFc = mapY(state.forecast);
    return {
      maxScale: Math.round(maxScale),
      midScale: Math.round(maxScale / 2),
      yBudget,
      xEnd,
      yEnd,
      yFc,
      actualPath: `M 48 158 Q ${xMid.toFixed(1)} ${yMid.toFixed(1)} ${xEnd.toFixed(1)} ${yEnd.toFixed(1)}`,
      forecastPath: `M ${xEnd.toFixed(1)} ${yEnd.toFixed(1)} L 500 ${yFc.toFixed(1)}`,
    };
  }, [budget, day, totalSpend, state.forecast]);

  function handleServiceChange(setter, value, otherA, otherB) {
    const num = Number(value);
    setter(num);
    setTotalSpend(Math.min(1800, Math.max(50, num + otherA + otherB + 37)));
  }

  async function executeCheck(overrideState) {
    const target = overrideState || {
      fpInput: state.fpInput,
      tier: state.tier,
      topDriver: state.topDriver,
    };
    const digest = await sha256Hex(target.fpInput);
    setHash(digest);
    setLoading(true);

    setTimeout(() => {
      setLoading(false);
      const prevRank = storedStates[digest] ?? 0;
      const curRank = TIER_RANK[target.tier] ?? 0;
      const shouldNotify = curRank > 0 && curRank > prevRank;
      if (shouldNotify) {
        setStoredStates((prev) => ({ ...prev, [digest]: curRank }));
        setEmailStatus('Simulated alert preview generated (SENT in lifecycle)');
        setEmailSentBadge(true);
      } else {
        setEmailStatus(
          curRank === 0
            ? 'OK tier — no breach notification needed'
            : 'Suppressed — highest notified tier already recorded (summary updated)'
        );
        setEmailSentBadge(false);
      }
      const now = new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', second: '2-digit' });
      setLedger((prev) => [
        { time: now, hash: digest, tier: target.tier, topDriver: target.topDriver, sent: shouldNotify },
        ...prev,
      ]);
    }, 250);
  }

  function runScenario(b, d, e, r, s, tot) {
    setBudget(b);
    setDay(d);
    setEc2(e);
    setRds(r);
    setS3(s);
    setTotalSpend(tot);

    const usedPct = Math.round((tot / b) * 100);
    const fc = d >= 3 ? Math.round((tot / d) * 30) : null;
    const fcPct = fc !== null ? Math.round((fc / b) * 100) : null;
    const actualTier = usedPct >= 100 ? 'CRIT' : usedPct >= 80 ? 'WARN' : usedPct >= 50 ? 'WATCH' : 'OK';
    const effectiveTier =
      actualTier !== 'CRIT' && fcPct !== null && fcPct >= 100 ? 'FORECAST_CRIT' : actualTier;
    const topDriver = [
      { name: 'EC2', cost: e },
      { name: 'RDS', cost: r },
      { name: 'S3', cost: s },
    ].sort((x, y) => y.cost - x.cost)[0].name;
    const breachKind = effectiveTier === 'FORECAST_CRIT' ? 'forecast' : 'actual';
    executeCheck({ fpInput: `lab-ml|2026-11|${breachKind}`, tier: effectiveTier, topDriver });
  }

  async function copyHash() {
    try {
      await navigator.clipboard.writeText(hash);
      setCopyStatus('SHA 256 fingerprint copied to clipboard.');
    } catch {
      setCopyStatus('Copy failed. Select the hash text directly.');
    }
    setTimeout(() => setCopyStatus(''), 2500);
  }

  return (
    <div className="pt-32 pb-20 px-4 sm:px-6 max-w-6xl mx-auto space-y-10">
      <header className="max-w-[680px] space-y-3">
        <nav aria-label="Breadcrumb" className="caption-3 text-inkMuted flex items-center gap-2">
          <Link to="/" className="hover:text-inkPrimary transition-colors duration-300">Overview</Link>
          <span>/</span>
          <span className="text-cobalt">Live simulator</span>
        </nav>
        <div className="inline-flex items-center gap-2 px-3 py-1 rounded-full bg-inset border border-line caption-4 font-mono text-navyMid">
          <span>Offline Client Simulation · Runs in browser only (no API/SES calls)</span>
        </div>
        <h1 className="heading-2 text-inkPrimary">lab-ml breach &amp; SHA 256 simulator</h1>
        <p className="body-3 text-inkSecondary">
          Adjust spend sliders or replay the 3-day sequence below to see CloudWard&apos;s driver-independent breach identity and severity-gated deduplication (notice Day 20&apos;s driver shift suppresses duplicate alert spam while Day 20&apos;s escalation or forecast vs actual distinction is tracked).
        </p>
      </header>

      <div className="flex flex-wrap items-center gap-3">
        <button type="button" onClick={() => runScenario(500, 18, 236, 98, 41, 412)} className="btn-primary button-sm">
          Day 18 First Breach
        </button>
        <button type="button" onClick={() => runScenario(500, 19, 248, 102, 44, 431)} className="btn-secondary button-sm">
          Day 19 Dedup Blocked
        </button>
        <button type="button" onClick={() => runScenario(500, 20, 172, 248, 38, 495)} className="btn-secondary button-sm">
          Day 20 RDS Shift (Same Severity)
        </button>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-12 gap-6 items-start">
        <div className="lg:col-span-6 space-y-6">
          <div {...cardMotionProps} className="cloud-hover-card bg-card border border-line rounded-2xl p-6 space-y-5">
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
              <div>
                <div className="flex items-center justify-between caption-1 text-inkPrimary mb-1">
                  <label htmlFor="sim-budget">Monthly budget</label>
                  <span className="font-mono text-navyBright">${budget}</span>
                </div>
                <input id="sim-budget" type="range" min="200" max="1500" step="50" value={budget} onChange={(e) => setBudget(Number(e.target.value))} className="w-full" />
              </div>
              <div>
                <div className="flex items-center justify-between caption-1 text-inkPrimary mb-1">
                  <label htmlFor="sim-day">Day of month</label>
                  <span className="font-mono text-navyBright">Day {day}</span>
                </div>
                <input id="sim-day" type="range" min="1" max="30" value={day} onChange={(e) => setDay(Number(e.target.value))} className="w-full" />
              </div>
            </div>

            <div>
              <div className="flex items-center justify-between caption-1 text-inkPrimary mb-1">
                <label htmlFor="sim-total">Total spend to date</label>
                <span className="font-mono text-navyDeep">${totalSpend}</span>
              </div>
              <input id="sim-total" type="range" min="50" max="1800" value={totalSpend} onChange={(e) => setTotalSpend(Number(e.target.value))} className="w-full" />
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
              <div>
                <div className="flex items-center justify-between caption-1 text-inkPrimary mb-1">
                  <label htmlFor="sim-ec2">EC2 spend</label>
                  <span className="font-mono text-navyDeep">${ec2}</span>
                </div>
                <input id="sim-ec2" type="range" min="0" max="600" value={ec2} onChange={(e) => handleServiceChange(setEc2, e.target.value, rds, s3)} className="w-full" />
              </div>
              <div>
                <div className="flex items-center justify-between caption-1 text-inkPrimary mb-1">
                  <label htmlFor="sim-rds">RDS spend</label>
                  <span className="font-mono text-navyDeep">${rds}</span>
                </div>
                <input id="sim-rds" type="range" min="0" max="600" value={rds} onChange={(e) => handleServiceChange(setRds, e.target.value, ec2, s3)} className="w-full" />
              </div>
              <div>
                <div className="flex items-center justify-between caption-1 text-inkPrimary mb-1">
                  <label htmlFor="sim-s3">S3 spend</label>
                  <span className="font-mono text-navyDeep">${s3}</span>
                </div>
                <input id="sim-s3" type="range" min="0" max="400" value={s3} onChange={(e) => handleServiceChange(setS3, e.target.value, ec2, rds)} className="w-full" />
              </div>
            </div>

            <div className="flex flex-wrap items-center gap-3 pt-1">
              <button type="button" onClick={() => executeCheck()} className="btn-primary button-md">Run check</button>
              <button
                type="button"
                onClick={() => {
                  setStoredStates({});
                  setLedger([]);
                  setEmailStatus('Ready to evaluate (local simulation)');
                  setEmailSentBadge(null);
                }}
                className="btn-secondary button-md"
              >
                Reset log
              </button>
              <span className="caption-4 font-mono text-inkMuted ml-auto">Other services fixed at $37</span>
            </div>
          </div>

          <div {...cardMotionProps} className="cloud-hover-card bg-card border border-line rounded-2xl p-6 space-y-4">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div>
                <h2 className="title-3 text-inkPrimary">30 day spend and forecast trajectory</h2>
                <p className="caption-4 text-inkMuted">Extrapolated month end total compared with monthly budget</p>
              </div>
              <div className="flex items-center gap-3 caption-5 font-mono text-inkSecondary">
                <span className="inline-flex items-center gap-1"><span className="w-2.5 h-0.5 bg-cobalt inline-block" />Actual</span>
                <span className="inline-flex items-center gap-1"><span className="w-2.5 h-0.5 bg-navyDeep inline-block" />Forecast</span>
                <span className="inline-flex items-center gap-1"><span className="w-2.5 h-0.5 bg-critText inline-block" />Budget</span>
              </div>
            </div>

            <div className="rounded-lg bg-ground border border-line p-3">
              <svg viewBox="0 0 520 200" className="w-full h-auto block" role="img" aria-label="30 day spend and forecast trajectory chart">
                <line x1="48" y1="24" x2="500" y2="24" stroke="#DCE8F8" strokeWidth="1" />
                <line x1="48" y1="70" x2="500" y2="70" stroke="#DCE8F8" strokeWidth="1" />
                <line x1="48" y1="116" x2="500" y2="116" stroke="#DCE8F8" strokeWidth="1" />
                <line x1="48" y1="162" x2="500" y2="162" stroke="#DCE8F8" strokeWidth="1" />
                <text x="42" y="28" textAnchor="end" fill="#5B708E" fontFamily="Geist Mono, monospace" fontSize="10">${chart.maxScale}</text>
                <text x="42" y="96" textAnchor="end" fill="#5B708E" fontFamily="Geist Mono, monospace" fontSize="10">${chart.midScale}</text>
                <text x="42" y="166" textAnchor="end" fill="#5B708E" fontFamily="Geist Mono, monospace" fontSize="10">$0</text>
                <text x="48" y="186" textAnchor="start" fill="#5B708E" fontFamily="Geist Mono, monospace" fontSize="10">Day 1</text>
                <text x="198" y="186" textAnchor="middle" fill="#5B708E" fontFamily="Geist Mono, monospace" fontSize="10">Day 10</text>
                <text x="349" y="186" textAnchor="middle" fill="#5B708E" fontFamily="Geist Mono, monospace" fontSize="10">Day 20</text>
                <text x="500" y="186" textAnchor="end" fill="#5B708E" fontFamily="Geist Mono, monospace" fontSize="10">Day 30</text>
                <line x1="48" y1={chart.yBudget} x2="500" y2={chart.yBudget} stroke="#991B1B" strokeWidth="1.25" strokeDasharray="5 4" />
                <text x="496" y={Math.max(14, chart.yBudget - 6)} textAnchor="end" fill="#991B1B" fontFamily="Geist Mono, monospace" fontSize="10">Budget ${budget}</text>
                <path d={chart.actualPath} fill="none" stroke="#1D4ED8" strokeWidth="2.5" strokeLinecap="round" />
                <path d={chart.forecastPath} fill="none" stroke="#051336" strokeWidth="2" strokeDasharray="5 4" strokeLinecap="round" />
                <circle cx={chart.xEnd} cy={chart.yEnd} r="4.5" fill="#1D4ED8" stroke="#FFFFFF" strokeWidth="1.5" />
                <circle cx="500" cy={chart.yFc} r="4.5" fill="#051336" stroke="#FFFFFF" strokeWidth="1.5" />
              </svg>
            </div>
          </div>
        </div>

        <div className="lg:col-span-6 space-y-6">
          <div {...cardMotionProps} className="cloud-hover-card bg-card border border-line rounded-2xl p-6 space-y-4">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h2 className="title-3 text-inkPrimary">Live tier and SHA 256 fingerprint</h2>
              <span className={`px-2.5 py-1 rounded-lg border caption-3 font-mono ${TIER_STYLES[state.tier]}`}>
                {state.tier}
              </span>
            </div>

            <div className="grid grid-cols-3 gap-3 font-mono">
              <div className="rounded-lg bg-inset border border-line p-3">
                <div className="caption-5 text-inkMuted">Budget used</div>
                <div className="title-2 text-navyDeep mt-0.5">{state.usedPct}%</div>
              </div>
              <div className="rounded-lg bg-inset border border-line p-3">
                <div className="caption-5 text-inkMuted">Forecast</div>
                <div className="title-2 text-critText mt-0.5">${state.forecast}</div>
              </div>
              <div className="rounded-lg bg-inset border border-line p-3">
                <div className="caption-5 text-inkMuted">Top driver</div>
                <div className="title-2 text-navyBright mt-0.5">{state.topDriver}</div>
              </div>
            </div>

            <div className="rounded-lg bg-inset border border-line p-3 space-y-1 font-mono">
              <div className="flex items-center justify-between">
                <span className="caption-5 text-inkMuted">Fingerprint input string</span>
                <button type="button" onClick={copyHash} className="caption-5 text-cobalt hover:underline">Copy SHA 256</button>
              </div>
              <div className="caption-4 text-navyDeep">{state.fpInput}</div>
              <div className="caption-5 text-inkMuted pt-1">SHA 256 hex digest</div>
              <div className="caption-5 text-cobalt break-all">{hash}</div>
              {copyStatus && <div className="caption-5 text-calmText pt-1">{copyStatus}</div>}
            </div>
          </div>

          {loading ? (
            <div className="bg-card border border-line rounded-2xl p-6 space-y-3" aria-hidden="true">
              <div className="h-5 w-2/5 rounded bg-inset skeleton-block" />
              <div className="h-16 w-full rounded-lg bg-inset skeleton-block" />
              <div className="h-10 w-full rounded-lg bg-inset skeleton-block" />
            </div>
          ) : (
            <article {...cardMotionProps} className="cloud-hover-card bg-card border border-line rounded-2xl p-6 space-y-3">
              <div className="flex flex-wrap items-center justify-between gap-2 pb-3 border-b border-line">
                <span className="title-4 text-inkPrimary">Simulated notification preview (no email sent)</span>
                <span
                  className={`px-2.5 py-0.5 rounded-lg border caption-4 font-mono ${
                    emailSentBadge === true
                      ? 'bg-calmBg border-calmBorder text-calmText'
                      : emailSentBadge === false
                      ? 'bg-inset border-lineStrong text-inkSecondary'
                      : 'bg-inset border-line text-inkSecondary'
                  }`}
                >
                  {emailStatus}
                </span>
              </div>
              <div className="space-y-1 font-mono caption-4">
                <div><span className="text-inkMuted">To:</span> <span className="text-navyDeep">maya.lin@example.edu</span></div>
                <div><span className="text-inkMuted">Subject:</span> <span className="text-navyDeep">[{state.tier}] lab-ml forecast at {state.forecastPct}% of ${budget} budget</span></div>
              </div>
              <div className="rounded-lg bg-subtle border border-line p-3 space-y-1 body-6 text-inkSecondary">
                <p>Day {day} spend reached ${totalSpend} ({state.usedPct}% of ${budget}). Extrapolated month end total is ${state.forecast} ({state.forecastPct}%), assigning tier {state.tier}.</p>
                <div className="font-mono caption-4 text-navyDeep pt-1">
                  Ranked drivers: 1. {state.ranked[0].name} ${state.ranked[0].cost} · 2. {state.ranked[1].name} ${state.ranked[1].cost} · 3. {state.ranked[2].name} ${state.ranked[2].cost}
                </div>
              </div>
            </article>
          )}

          <div {...cardMotionProps} className="cloud-hover-card bg-card border border-line rounded-2xl p-6 space-y-4">
            <div className="flex items-center justify-between gap-2">
              <h2 className="title-3 text-inkPrimary">DynamoDB conditional write ledger</h2>
              <span className="px-2.5 py-1 rounded-lg bg-inset border border-line caption-4 font-mono text-inkSecondary">
                {ledger.length} {ledger.length === 1 ? 'run' : 'runs'} logged
              </span>
            </div>

            {ledger.length === 0 ? (
              <div className="rounded-lg bg-inset border border-line p-5 text-center space-y-1">
                <div className="title-4 text-inkPrimary">No checks recorded yet</div>
                <p className="caption-2 text-inkSecondary">
                  Click Day 18 first breach to store the initial SHA 256 key, then click Day 19 repeat check to verify duplicate suppression.
                </p>
              </div>
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full text-left border-collapse font-mono caption-4">
                  <thead>
                    <tr className="text-inkMuted border-b border-line">
                      <th className="py-2 pr-3">Time</th>
                      <th className="py-2 pr-3">Fingerprint</th>
                      <th className="py-2 text-right">Result</th>
                    </tr>
                  </thead>
                  <tbody>
                    {ledger.map((item, idx) => (
                      <tr key={idx} className="border-b border-line last:border-b-0">
                        <td className="py-2.5 pr-3 text-inkMuted">{item.time}</td>
                        <td className="py-2.5 pr-3 text-navyDeep">{item.hash.slice(0, 12)}... ({item.tier}/{item.topDriver})</td>
                        <td className="py-2.5 text-right">
                          <span className={`px-2 py-0.5 rounded border caption-5 ${
                            item.sent ? 'bg-calmBg border-calmBorder text-calmText' : 'bg-inset border-lineStrong text-inkSecondary'
                          }`}>
                            {item.sent ? 'Alert sent' : 'Suppressed duplicate'}
                          </span>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
