/**
 * Offline client-side simulation logic mirroring CloudWard backend core rules:
 * - MIN_FORECAST_DAYS = 7 (config.py / forecast.py)
 * - Unrounded threshold boundaries 50% / 80% / 100% (tiers.py)
 * - Breach identity key = "project_id|billing_period" (fingerprint.py compute_breach_id)
 */

export const MIN_FORECAST_DAYS = 7;

export const TIER_RANK = {
  OK: 0,
  WATCH: 1,
  WARN: 2,
  FORECAST_CRIT: 3,
  CRIT: 4,
};

export function evaluateSimulationState({
  budget,
  day,
  ec2,
  rds,
  s3,
  totalSpend,
  projectId = 'lab-ml',
  billingPeriod = '2026-11',
  daysInMonth = 30,
}) {
  const usedPct = budget > 0 ? Math.round(((totalSpend / budget) * 100) * 1e9) / 1e9 : null;
  const forecast =
    day >= MIN_FORECAST_DAYS ? (Math.max(0, totalSpend) / day) * daysInMonth : null;
  const forecastPct =
    forecast !== null && budget > 0
      ? Math.round(((forecast / budget) * 100) * 1e9) / 1e9
      : null;

  const actualTier =
    usedPct === null
      ? totalSpend > 0
        ? 'CRIT'
        : 'OK'
      : usedPct >= 100
      ? 'CRIT'
      : usedPct >= 80
      ? 'WARN'
      : usedPct >= 50
      ? 'WATCH'
      : 'OK';

  const effectiveTier =
    actualTier !== 'CRIT' && forecastPct !== null && forecastPct >= 100
      ? 'FORECAST_CRIT'
      : actualTier;

  const displayTier = effectiveTier === 'FORECAST_CRIT' ? 'CRIT (forecast)' : effectiveTier;

  const ranked = [
    { name: 'EC2', cost: ec2 },
    { name: 'RDS', cost: rds },
    { name: 'S3', cost: s3 },
  ].sort((a, b) => b.cost - a.cost);

  const breachIdInput = `${projectId}|${billingPeriod}`;

  return {
    usedPct,
    forecast,
    forecastPct,
    actualTier,
    tier: effectiveTier,
    displayTier,
    ranked,
    topDriver: ranked[0].name,
    fpInput: breachIdInput,
  };
}
