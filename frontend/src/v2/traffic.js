// Helpers for the "Race the field" panel: request body and the sentences under the result.
import { planName } from './theme';

export function fieldBody(era, circuit, plan, start, driver) {
  const body = { era, circuit, start: Number(start), plan: { compounds: plan.compounds, pit_laps: plan.pit_laps } };
  if (driver) body.driver = driver;
  return body;
}

export function placeLine(p) {
  const mean = Math.round(p.mean);
  if (p.p10 === p.p90) return `P${p.p10} in almost every race`;
  return `P${mean} on average, P${p.p10}–P${p.p90} in most races`;
}

export function lossLine(loss) {
  if (loss.mean < 1) return 'Almost no time lost in traffic';
  return `About ${Math.round(loss.mean)} s lost stuck behind other cars`;
}

export function seatOptions(pace) {
  return [...(pace?.drivers || [])].sort((a, b) => a.gap - b.gap);
}

export function rankBody(era, circuit, start, driver) {
  const body = { era, circuit, start: Number(start) };
  if (driver) body.driver = driver;
  return body;
}

// rows: best finishing place first; time_rank 1 is the quickest plan on an empty track.
export function rankNote(rows) {
  if (!rows.length) return '';
  const fastest = rows.find((r) => r.time_rank === 1);
  if (!fastest || rows[0] === fastest) return 'The quickest plan on an empty track is also the best one in traffic from here.';
  const places = (fastest.position.mean - rows[0].position.mean).toFixed(1);
  return `In traffic, ${planName(rows[0])} finishes ${places} places higher on average than the quickest plan on an `
    + `empty track (${planName(fastest)}).`;
}
