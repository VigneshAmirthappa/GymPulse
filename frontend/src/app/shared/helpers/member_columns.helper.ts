import { formatDate } from '@angular/common';
import { Signal } from '@angular/core';
import { ColDef } from 'ag-grid-community';
import { ChoiceFilter } from '../components/choice_filter/choice_filter.component';
import { ChoiceFilterSettings, Member } from '../interfaces/member.interface';

// Order used when sorting by risk; not scored comes first
const RISK_ORDER = { low: 1, medium: 2, high: 3 };

// Dark enough to read on white
const RISK_COLORS: Record<string, string> = {
  low: '#1b6e33',
  medium: '#8a5300',
  high: 'var(--mat-sys-error)',
};

function riskNumber(risk: Member['churn_risk']) {
  return risk ? RISK_ORDER[risk] : 0;
}

// "high" is shown as "High"
function capitalize(text: string) {
  return text[0].toUpperCase() + text.slice(1);
}

// People who left go to the end; the rest keeps its order
export function activeFirst(rows: Member[]) {
  const today = formatDate(new Date(), 'yyyy-MM-dd', 'en-IN');
  const active = rows.filter((member) => member.expiry_date >= today);
  const ended = rows.filter((member) => member.expiry_date < today);
  return [...active, ...ended];
}

// Every different risk in the rows, highest first
export function differentRisks(rows: Member[]) {
  const risks = new Set(rows.map((member) => member.churn_risk)); // a Set drops repeats
  return [...risks].sort((a, b) => riskNumber(b) - riskNumber(a));
}

// Every different branch name in the rows, from A to Z
export function differentBranches(rows: Member[]) {
  return [...new Set(rows.map((member) => member.branch_name))].sort();
}

// Gives a column a dropdown instead of the text box
function dropdown(settings: ChoiceFilterSettings): ColDef<Member> {
  return {
    filter: 'agTextColumnFilter',
    floatingFilterComponent: ChoiceFilter,
    floatingFilterComponentParams: settings,
  };
}

// The columns of the members table; field is the name in Member
export function memberColumns(
  showBranch: boolean,
  branches: Signal<string[]>,
  risks: Signal<Member['churn_risk'][]>,
): ColDef<Member>[] {
  const name: ColDef<Member> = {
    field: 'full_name',
    headerName: 'Name',
    floatingFilterComponentParams: { filterPlaceholder: 'Search name' },
  };

  const branch: ColDef<Member> = {
    field: 'branch_name',
    headerName: 'Branch',
    ...dropdown({
      label: 'Filter by branch',
      anyText: 'Any branch',
      values: branches,
      textOf: (value) => value ?? '',
    }),
  };

  const risk: ColDef<Member> = {
    field: 'churn_risk',
    headerName: 'Risk',
    ...dropdown({
      label: 'Filter by risk',
      anyText: 'Any risk',
      values: risks,
      textOf: (value) => (value ? capitalize(value) : 'Not scored'),
    }),
    valueFormatter: ({ value }) => (value ? capitalize(value) : '–'),
    // Sort by how high the risk is, not by the alphabet
    comparator: (a, b) => riskNumber(a ?? null) - riskNumber(b ?? null),
    cellStyle: ({ value }) => (value ? { color: RISK_COLORS[value], fontWeight: 500 } : null),
  };

  const planEnds: ColDef<Member, string> = {
    field: 'expiry_date',
    headerName: 'Plan ends',
    cellDataType: 'dateString', // gives a date filter with a calendar
    valueFormatter: ({ value }) => (value ? formatDate(value, 'd MMM yyyy', 'en-IN') : ''),
  };

  // Branch is needed only when all branches are mixed
  return showBranch ? [name, branch, risk, planEnds] : [name, risk, planEnds];
}
