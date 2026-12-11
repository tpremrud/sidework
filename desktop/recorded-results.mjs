export const recordedResults = [
  {
    id: 'recorded-game-restore',
    kind: 'recorded',
    headline: 'Recorded · Snake score 1',
    outcome: 'Snake · Exact board and score restored',
    evidence: [
      'December 9, 2026 · The Snake verifier ran three rounds on Archil with Chrome on the Mac.',
      'In each round it saved at move 2 with score 1 and matched the saved bytes against the mounted Disk file.',
      'After the sandbox stopped and restarted, a fresh Chrome context recovered the exact board and displayed score 1 before the next move.',
      'Play continued to move 3 at score 1 in each round. Archil confirmed the final sandbox stop.',
      'Original verifier receipt SHA-256',
      'bd85ff0ff8224b90842c4a86e983176035c49de008cbd75c079ad05cace8f4a9',
      'Evidence excerpt from the standalone Snake verifier, revision 2e80e2b1f5f9a149a132a0bed9992715584dacb9.',
    ],
  },
  {
    id: 'recorded-treasury-handoff',
    kind: 'recorded',
    headline: 'Recorded · Treasury $711.354B',
    outcome: 'Treasury · $711.354B reproduced',
    evidence: [
      'A CPU model worker on Archil used a saved runbook to select the daily cash reconciliation. The baseline answered $845.261B.',
      'December 11, 2024 Treasury statement, in billions: $748.309 opening + $20.665 deposits − $57.620 withdrawals = $711.354 closing.',
      'After the model weights were removed, a fresh Archil worker opened the saved procedure and inputs on read-only mounts. It ran the same operation and reproduced $711.354B without loading a model.',
      'Saved operation: RUN headings day in-out included',
      'December trial · 0/10 baseline and 10/10 runbook answers within $1M of the printed balance. Across both trials: 40 model workers, up to four concurrent.',
      'Original verifier receipt SHA-256',
      '26528ace48a38ca6650e2dd74870b380ac9bf07c6ab14050dcb727ac5629f6af',
      'Evidence excerpt from the Treasury memory trial, revision 040ec0edbc14677a3c00c834b6ab33aa2851c952.',
    ],
  },
];
