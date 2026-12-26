import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { provideRouter } from '@angular/router';
import { MemberTable } from './member_table.component';

describe('MemberTable', () => {
  let fixture: ComponentFixture<MemberTable>;
  let page: HTMLElement;
  let backend: HttpTestingController; // pretend backend

  const expiring = '/api/members?expiring_in_days=7&sort=expiry_date&limit=5';
  const highRisk = '/api/members?risk=high&active_only=true&sort=churn_score&limit=5';
  const asha = {
    id: 7,
    branch_id: 2,
    full_name: 'Asha',
    expiry_date: '2026-12-30',
    churn_score: 0.72,
  };

  function open(kind: 'expiring' | 'high_risk', branchId: number | null = null) {
    TestBed.configureTestingModule({
      providers: [provideHttpClientTesting(), provideRouter([])],
    });
    fixture = TestBed.createComponent(MemberTable);
    fixture.componentRef.setInput('kind', kind);
    fixture.componentRef.setInput('branchId', branchId);
    fixture.componentRef.setInput('branches', [{ id: 2, name: 'Velachery', city: null }]);
    page = fixture.nativeElement;
    backend = TestBed.inject(HttpTestingController);
    fixture.detectChanges(); // show the page
  }

  function cells(row: string) {
    return Array.from(page.querySelectorAll(`${row} > *`), (cell) => cell.textContent!.trim());
  }

  it('shows whose plan ends soon, with the branch name', async () => {
    open('expiring');
    backend.expectOne(expiring).flush([asha]);
    await fixture.whenStable();
    expect(cells('thead tr')).toEqual(['Name', 'Branch', 'Plan ends']);
    expect(cells('tbody tr')).toEqual(['Asha', 'Velachery', '30 Dec 2026']);
    expect(page.querySelector('a')!.getAttribute('href')).toBe('/members');
  });

  it('shows the chance of leaving, and no branch name for one branch', async () => {
    open('high_risk', 2);
    backend.expectOne(highRisk.replace('?', '?branch_id=2&')).flush([asha]);
    await fixture.whenStable();
    expect(cells('thead tr')).toEqual(['Name', 'Chance', 'Plan ends']);
    expect(cells('tbody tr')).toEqual(['Asha', '72%', '30 Dec 2026']);
  });

  it('says so when there is nobody to show', async () => {
    open('high_risk');
    backend.expectOne(highRisk).flush([]);
    await fixture.whenStable();
    expect(page.textContent).toContain('No member is marked as high risk');
    expect(page.querySelector('table')).toBeNull();
  });

  it('shows an error, and can try again', async () => {
    open('expiring');
    backend.expectOne(expiring).flush('', { status: 500, statusText: 'Error' });
    await fixture.whenStable();
    expect(page.textContent).toContain('Could not load the members');

    page.querySelector('button')!.click();
    fixture.detectChanges();
    backend.expectOne(expiring).flush([asha]);
    await fixture.whenStable();
    expect(page.textContent).toContain('Asha');
  });
});
