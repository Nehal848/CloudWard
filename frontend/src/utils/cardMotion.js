/**
 * Shared pointer handlers for subtle 3D movable tilt, magnetic nudge,
 * and cursor-following light gradient sheen on cards.
 */
export function handleCardMove(e) {
  const el = e.currentTarget;
  const rect = el.getBoundingClientRect();
  if (!rect.width || !rect.height) return;

  const px = e.clientX - rect.left;
  const py = e.clientY - rect.top;
  const nx = (px / rect.width - 0.5) * 2; // -1 to 1
  const ny = (py / rect.height - 0.5) * 2; // -1 to 1

  el.style.setProperty('--mx', `${px}px`);
  el.style.setProperty('--my', `${py}px`);
  el.style.setProperty('--rx', `${(-ny * 2.4).toFixed(2)}deg`);
  el.style.setProperty('--ry', `${(nx * 2.4).toFixed(2)}deg`);
  el.style.setProperty('--tx', `${(nx * 3).toFixed(2)}px`);
  el.style.setProperty('--ty', `${(ny * 3 - 3).toFixed(2)}px`);
}

export function handleCardLeave(e) {
  const el = e.currentTarget;
  el.style.setProperty('--rx', '0deg');
  el.style.setProperty('--ry', '0deg');
  el.style.setProperty('--tx', '0px');
  el.style.setProperty('--ty', '0px');
}

export const cardMotionProps = {
  onMouseMove: handleCardMove,
  onMouseLeave: handleCardLeave,
};
