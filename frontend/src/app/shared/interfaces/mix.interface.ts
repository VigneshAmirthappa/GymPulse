import { PlanAction } from './target_plan_reply.interface';

// Share of the gap for each action, in %, such as { renewals: 40, ... }
export type Mix = Record<PlanAction['lever'], number>;

// Same, while typing; null means an empty box
export type MixDraft = Record<PlanAction['lever'], number | null>;
