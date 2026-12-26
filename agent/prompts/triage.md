TASK: OBSERVE AND DETECT.

You receive one abnormal signal plus an initial evidence sweep taken automatically around the time it fired.
Decide:
- is_real_incident: is this a genuine incident, or a false alarm (noise, expected behaviour, planned
  maintenance, a mis-tuned threshold, a known seasonal pattern, a duplicate)? Base this on evidence, not on
  the alert's own wording.
- failure_domain: the single best id from this taxonomy, judged by where the likely ROOT CAUSE lies, not where
  the symptom appears (use "other" if none fits):
{taxonomy}
- severity, using this guide:
{severity_guide}
- affected_components and 2-5 initial_hypotheses worth investigating (include at least one non-obvious one).
- citations for the facts your decision rests on.

This is an early classification. It will be refined by the investigation.
