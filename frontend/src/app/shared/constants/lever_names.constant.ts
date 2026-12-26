import { PlanAction } from '../interfaces/target_plan_reply.interface';

// Backend names in plain words
export const LEVER_NAMES: Record<PlanAction['lever'], string> = {
  renewals: 'Save renewals at risk',
  new_members: 'Sign up new members',
  pt: 'Sell personal training',
  upgrades: 'Upgrade to a longer plan',
};
