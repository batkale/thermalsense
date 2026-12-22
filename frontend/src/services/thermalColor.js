// -----------------------------------------------------------------------------
// Colour scale: transparent → blue-green → yellow → orange-red
// -----------------------------------------------------------------------------
// Shared by the 2D heatmap (ThermalMap.jsx) and the 3D view (Thermal3D.jsx),
// so a cell and the column standing on it are the same colour.
//
// The breaks are set by what the model actually returns, not by the 0-1 range
// it could. The backend serves percentages fitted to scored forecasts
// (data/calibration.py): a cell at 20% is one where, of the aircraft the
// training labels count (climbing in a turn, or flying straight and sinking),
// about a fifth would be climbing. Of the cells flown and scored in Nov-Dec
// 2026, one in a hundred read above 46%. Until then the numbers were about
// twice as high, with the breaks at 35 and 65% and full red at 100%. These put
// the same colours on the same share of those cells, so a map looks much as it
// did.
//
// Only an exact zero is skipped, which is what the night guard sends; a low
// probability is drawn, in the "low" colour. (Measured 15 Nov 2026: a 5%
// floor left holes, one grid drew 932 of its 40,401 cells, and a completed
// scan looked like no scan.)

/** Blue below this, green to yellow up to RAMP_HIGH. */
export const RAMP_LOW  = 0.17;
/** Yellow to red from here up to RAMP_FULL. */
export const RAMP_HIGH = 0.30;
/** Fully red and fully opaque from here. */
export const RAMP_FULL = 0.45;

/** [r, g, b], 0-255, for a probability. */
export function thermalRGB(p) {
  if (p < RAMP_LOW) {
    const t = p / RAMP_LOW;
    return [20, Math.round(120 + t * 135), 255];
  }
  if (p < RAMP_HIGH) {
    const t = (p - RAMP_LOW) / (RAMP_HIGH - RAMP_LOW);
    return [Math.round(20 + t * 235), 255, Math.round(255 - t * 255)];
  }
  const t = Math.min(1, (p - RAMP_HIGH) / (RAMP_FULL - RAMP_HIGH));
  return [255, Math.round(255 - t * 230), 0];
}

/** CSS colour for one heatmap cell, or null for a cell left unpainted. */
export function thermalColor(p) {
  if (!(p > 0)) return null;
  const [r, g, b] = thermalRGB(p);
  return `rgba(${r}, ${g}, ${b}, ${0.34 + Math.min(1, p / RAMP_FULL) * 0.40})`;
}
