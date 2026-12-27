import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { Auth } from '../../shared/services/auth.service';
import { Members } from './members.component';

describe('Members', () => {
  let fixture: ComponentFixture<Members>;
  let page: HTMLElement;
  let backend: HttpTestingController; // pretend backend

  const branches = [{ id: 2, name: 'Velachery', city: 'Chennai' }];
  const asha = {
    id: 7,
    branch_id: 2,
    branch_name: 'Velachery',
    full_name: 'Asha',
    expiry_date: '2026-12-30',
    churn_score: 0.72,
    churn_risk: 'high',
  };
  const ravi = { ...asha, id: 8, full_name: 'Ravi', churn_score: null, churn_risk: null };

  function openAs(role: 'admin' | 'manager') {
    TestBed.configureTestingModule({ providers: [provideHttpClientTesting()] });
    const branch_id = role === 'admin' ? null : 2;
    TestBed.inject(Auth).user.set({ access_token: 'token', role, branch_id });
    fixture = TestBed.createComponent(Members);
    page = fixture.nativeElement;
    backend = TestBed.inject(HttpTestingController);
    fixture.detectChanges(); // show the page
    backend.expectOne('/api/branches').flush(branches);
  }

  function cells(row: string) {
    return Array.from(page.querySelectorAll(`${row} > *`), (cell) => cell.textContent!.trim());
  }

  // The open list is outside the component, so search the whole document
  function pick(filter: number, name: string) {
    page.querySelectorAll<HTMLElement>('.mat-mdc-select-trigger')[filter].click();
    fixture.detectChanges();
    const choices = Array.from(document.querySelectorAll<HTMLElement>('mat-option'));
    choices.find((choice) => choice.textContent!.trim() === name)!.click();
    fixture.detectChanges();
  }

  it('shows the admin every branch, with branch names', async () => {
    openAs('admin');
    backend.expectOne('/api/members?limit=50').flush([asha, ravi]);
    await fixture.whenStable();
    expect(cells('thead tr')).toEqual(['Name', 'Branch', 'Risk', 'Plan ends']);
    expect(cells('tbody tr:first-child')).toEqual(['Asha', 'Velachery', 'High', '30 Dec 2026']);
    expect(cells('tbody tr:last-child')).toEqual(['Ravi', 'Velachery', '–', '30 Dec 2026']);
  });

  it('asks again when a branch or a risk is picked', async () => {
    openAs('admin');
    backend.expectOne('/api/members?limit=50').flush([asha]);
    await fixture.whenStable();

    pick(0, 'Velachery');
    backend.expectOne('/api/members?limit=50&branch_id=2').flush([asha]);
    await fixture.whenStable();
    expect(cells('thead tr')).toEqual(['Name', 'Risk', 'Plan ends']);

    pick(1, 'Low');
    backend.expectOne('/api/members?limit=50&branch_id=2&risk=low').flush([]);
    await fixture.whenStable();
    expect(page.textContent).toContain('No members match these filters');
  });

  it('shows a manager only their own branch, and only the risk filter', async () => {
    openAs('manager');
    backend.expectOne('/api/members?limit=50&branch_id=2').flush([asha]);
    await fixture.whenStable();
    expect(page.querySelectorAll('mat-select').length).toBe(1);
    expect(cells('tbody tr')).toEqual(['Asha', 'High', '30 Dec 2026']);
    backend.verify(); // nothing was asked for twice
  });

  it('shows an error, and can try again', async () => {
    openAs('admin');
    backend.expectOne('/api/members?limit=50').flush('', { status: 500, statusText: 'Error' });
    await fixture.whenStable();
    expect(page.textContent).toContain('Could not load the members');

    page.querySelector('button')!.click();
    fixture.detectChanges();
    backend.expectOne('/api/members?limit=50').flush([asha]);
    await fixture.whenStable();
    expect(page.textContent).toContain('Asha');
  });
});
