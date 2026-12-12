/**
 * Pure mapping and filtering helpers for project spend/budget tables.
 * Preserves null forecasts and distinguishes FORECAST_CRIT from actual CRIT.
 */

export const ADMIN_TIER_FILTERS = [
  { id: 'ALL', label: 'All' },
  { id: 'CRIT', label: 'Crit (actual)' },
  { id: 'FORECAST_CRIT', label: 'Crit (forecast)' },
  { id: 'WARN', label: 'Warn' },
  { id: 'WATCH', label: 'Watch' },
  { id: 'OK', label: 'OK' },
];

export function mapAdminProjectRow(project, rule = {}) {
  const thresholds =
    Array.isArray(rule.thresholds) && rule.thresholds.length === 3
      ? rule.thresholds
      : [50, 80, 100];
  const effectiveTier = project.effective_tier || 'OK';
  const displayTier =
    project.display_tier ||
    (effectiveTier === 'FORECAST_CRIT' ? 'CRIT (forecast)' : effectiveTier);

  return {
    tag: project.project_id,
    owner: rule.owner_email || project.owner_email || '',
    budget:
      typeof rule.monthly_budget === 'number'
        ? rule.monthly_budget
        : typeof project.monthly_budget === 'number'
        ? project.monthly_budget
        : null,
    snapshotBudget:
      typeof project.monthly_budget === 'number' ? project.monthly_budget : null,
    spend: typeof project.spend === 'number' ? project.spend : null,
    forecast: typeof project.forecast_spend === 'number' ? project.forecast_spend : null,
    actualTier: project.actual_tier || 'OK',
    effectiveTier,
    displayTier,
    driver: project.top_drivers?.[0]?.service || 'N/A',
    watch: thresholds[0],
    warn: thresholds[1],
    crit: thresholds[2],
  };
}

export function filterAdminProjects(projects, filterTier = 'ALL', search = '') {
  const q = String(search || '').trim().toLowerCase();
  return (projects || []).filter((p) => {
    const matchTier = filterTier === 'ALL' || p.effectiveTier === filterTier;
    const matchSearch =
      !q ||
      String(p.tag || '').toLowerCase().includes(q) ||
      String(p.owner || '').toLowerCase().includes(q);
    return matchTier && matchSearch;
  });
}

export function countActiveBreaches(projects) {
  return (projects || []).filter(
    (p) =>
      p.effectiveTier === 'CRIT' ||
      p.effectiveTier === 'FORECAST_CRIT' ||
      p.effectiveTier === 'WARN'
  ).length;
}
