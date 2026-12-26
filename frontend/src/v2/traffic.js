// Helpers for the "Race the field" panel: request body and the sentences under the result.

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
