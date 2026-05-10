/** EV, Kelly, and bankroll math — ported from analysis/edge.py and analysis/bankroll.py */

export function americanToDecimal(odds: number): number {
  return odds > 0 ? 1 + odds / 100 : 1 + 100 / Math.abs(odds);
}

export function impliedProb(americanOdds: number): number {
  return 1 / americanToDecimal(americanOdds);
}

export function vigAdjustedProbs(homeOdds: number, awayOdds: number): [number, number] {
  const rawHome = impliedProb(homeOdds);
  const rawAway = impliedProb(awayOdds);
  const total   = rawHome + rawAway;
  return [rawHome / total, rawAway / total];
}

export function calculateEV(winProb: number, americanOdds: number): number {
  const decimal = americanToDecimal(americanOdds);
  return decimal * winProb - (1 - winProb);
}

export function hasEdge(winProb: number, americanOdds: number, minEV = 0.04): boolean {
  return calculateEV(winProb, americanOdds) >= minEV;
}

export function kellyFraction(winProb: number, americanOdds: number): number {
  const b = americanToDecimal(americanOdds) - 1;
  const q = 1 - winProb;
  return b > 0 ? (b * winProb - q) / b : 0;
}

export function sizeBet(winProb: number, americanOdds: number, bankroll: number): number {
  const kf = kellyFraction(winProb, americanOdds);
  if (kf <= 0) return 0;
  const pct = Math.max(0.01, Math.min(0.03, kf * 0.25));
  return Math.round(bankroll * pct * 100) / 100;
}
