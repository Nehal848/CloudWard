/**
 * Shared formatting and status badge helpers.
 * Strictly distinguishes 0 from null/undefined ("N/A").
 */

export function formatCurrency(value, { decimals = 2, signed = false } = {}) {
  if (value === null || value === undefined || typeof value !== 'number' || !Number.isFinite(value)) {
    return 'N/A';
  }
  const absFormatted = Math.abs(value).toLocaleString('en-US', {
    minimumFractionDigits: decimals,
    maximumFractionDigits: decimals,
  });
  if (value < 0) return `-$${absFormatted}`;
  if (signed && value > 0) return `+$${absFormatted}`;
  return `$${absFormatted}`;
}

export function formatBudget(value) {
  if (value === null || value === undefined || typeof value !== 'number' || !Number.isFinite(value)) {
    return 'N/A';
  }
  const hasCents = Math.round(value * 100) % 100 !== 0;
  return formatCurrency(value, { decimals: hasCents ? 2 : 0 });
}

export function formatPct(value, { decimals = 1, signed = false } = {}) {
  if (value === null || value === undefined || typeof value !== 'number' || !Number.isFinite(value)) {
    return 'N/A';
  }
  const prefix = signed && value > 0 ? '+' : '';
  return `${prefix}${value.toFixed(decimals)}%`;
}

export function formatTimestamp(value) {
  if (!value) return 'N/A';
  const str = String(value);
  if (str.length >= 19 && str.includes('T')) {
    return `${str.slice(0, 19).replace('T', ' ')} UTC`;
  }
  return str;
}

export function tierBadgeClass(tier) {
  if (tier === 'CRIT' || tier === 'FORECAST_CRIT' || tier === 'HIGH') {
    return 'bg-critBg border-critBorder text-critText';
  }
  if (tier === 'WARN' || tier === 'MEDIUM' || tier === 'DELAYED' || tier === 'INCOMPLETE') {
    return 'bg-warnBg border-warnBorder text-warnText';
  }
  if (tier === 'WATCH' || tier === 'PROVISIONAL' || tier === 'LOW' || tier === 'ACKNOWLEDGED') {
    return 'bg-watchBg border-watchBorder text-watchText';
  }
  if (tier === 'OK' || tier === 'CALM' || tier === 'CURRENT' || tier === 'ESTABLISHED' || tier === 'OPEN') {
    return 'bg-calmBg border-calmBorder text-calmText';
  }
  return 'bg-inset border-lineStrong text-inkSecondary';
}
