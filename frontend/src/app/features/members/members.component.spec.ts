import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { By } from '@angular/platform-browser';
import { provideGlobalGridOptions } from 'ag-grid-community';
import { Auth } from '../../shared/services/auth.service';
import { MemberUpload } from './member_upload/member_upload.component';
import { Members } from './members.component';

// Tests have no screen width, so ask AG Grid to draw every column
provideGlobalGridOptions({ suppressColumnVirtualisation: true });

describe('Members', () => {
  let fixture: ComponentFixture<Members>;
  let page: HTMLElement;
  let backend: HttpTestingController; // pretend backend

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
  }

  // AG Grid draws the table with divs, so find its parts by class
  function headings() {
    const found = page.querySelectorAll('.ag-header-cell-text');
    return Array.from(found, (heading) => heading.textContent!.trim());
  }

  function rows() {
    const found = Array.from(page.querySelectorAll('.ag-row'));
    // The order on the screen is in row-index, not in the page source
    found.sort((a, b) => Number(a.getAttribute('row-index')) - Number(b.getAttribute('row-index')));
    return found.map((row) =>
      Array.from(row.querySelectorAll('.ag-cell'), (cell) => cell.textContent!.trim()),
    );
  }

  // The dropdown under the Risk heading
  function riskFilter() {
    return page.querySelector<HTMLSelectElement>('select[aria-label="Filter by risk"]')!;
  }

  function riskChoices() {
    return Array.from(riskFilter().options, (choice) => choice.text.trim());
  }

  function pickRisk(value: string) {
    riskFilter().value = value;
    riskFilter().dispatchEvent(new Event('change'));
  }

  it('shows the admin every branch, with branch names', async () => {
    openAs('admin');
    backend.expectOne('/api/members?limit=500&offset=0').flush([asha, ravi]);
    await fixture.whenStable();
    expect(headings()).toEqual(['Name', 'Branch', 'Risk', 'Plan ends']);
    expect(rows()).toEqual([
      ['Asha', 'Velachery', 'High', '30 Dec 2026'],
      ['Ravi', 'Velachery', '–', '30 Dec 2026'],
    ]);
  });

  it('has every filter icon beside its heading, and a hint in the name box', async () => {
    openAs('admin');
    backend.expectOne('/api/members?limit=500&offset=0').flush([asha]);
    await fixture.whenStable();
    expect(page.querySelectorAll('.ag-header-cell-filter-button').length).toBe(4);
    expect(page.querySelectorAll('.ag-floating-filter-button:not(.ag-hidden)').length).toBe(0);
    expect(page.querySelector('input[placeholder="Search name"]')).not.toBeNull();
  });

  it('loads every page of members', async () => {
    openAs('manager');
    const fullPage = Array.from({ length: 500 }, (_, id) => ({ ...asha, id }));
    backend.expectOne('/api/members?branch_id=2&limit=500&offset=0').flush(fullPage);
    await vi.waitFor(() =>
      backend
        .expectOne('/api/members?branch_id=2&limit=500&offset=500')
        .flush([{ ...ravi, id: 500 }]),
    );
    await fixture.whenStable();
    // Ravi is on the second page, and his risk is in the list too
    expect(riskChoices()).toEqual(['Any risk', 'High', 'Not scored']);
  });

  it('filters by risk with a dropdown of the risks in the table', async () => {
    openAs('manager');
    const low = { ...asha, id: 9, full_name: 'Latha', churn_risk: 'low' };
    backend.expectOne('/api/members?branch_id=2&limit=500&offset=0').flush([low, asha, ravi]);
    await fixture.whenStable();
    expect(riskChoices()).toEqual(['Any risk', 'High', 'Low', 'Not scored']);

    const names = () => rows().map((row) => row[0]);
    pickRisk('high');
    await vi.waitFor(() => expect(names()).toEqual(['Asha']));
    pickRisk('none');
    await vi.waitFor(() => expect(names()).toEqual(['Ravi']));
    pickRisk('');
    await vi.waitFor(() => expect(names()).toEqual(['Latha', 'Asha', 'Ravi']));
  });

  it('filters by branch with a dropdown of the branches in the table', async () => {
    openAs('admin');
    const tara = { ...asha, id: 9, branch_id: 1, branch_name: 'Tambaram', full_name: 'Tara' };
    backend.expectOne('/api/members?limit=500&offset=0').flush([asha, tara]);
    await fixture.whenStable();

    const filter = page.querySelector<HTMLSelectElement>('select[aria-label="Filter by branch"]')!;
    const choices = Array.from(filter.options, (choice) => choice.text.trim());
    expect(choices).toEqual(['Any branch', 'Tambaram', 'Velachery']);

    filter.value = 'Tambaram';
    filter.dispatchEvent(new Event('change'));
    await vi.waitFor(() => expect(rows().map((row) => row[0])).toEqual(['Tara']));
  });

  it('sorts by how high the risk is, not by the alphabet', async () => {
    openAs('manager');
    const low = { ...asha, id: 9, full_name: 'Latha', churn_risk: 'low' };
    const medium = { ...asha, id: 10, full_name: 'Mani', churn_risk: 'medium' };
    backend
      .expectOne('/api/members?branch_id=2&limit=500&offset=0')
      .flush([medium, asha, ravi, low]);
    await fixture.whenStable();

    page.querySelectorAll<HTMLElement>('.ag-header-cell-label')[1].click(); // Risk
    await vi.waitFor(() =>
      expect(rows().map((row) => row[0])).toEqual(['Ravi', 'Latha', 'Mani', 'Asha']),
    );
  });

  it('shows a manager only their own branch, without the Branch column', async () => {
    openAs('manager');
    backend.expectOne('/api/members?branch_id=2&limit=500&offset=0').flush([asha]);
    await fixture.whenStable();
    expect(headings()).toEqual(['Name', 'Risk', 'Plan ends']);
    expect(rows()).toEqual([['Asha', 'High', '30 Dec 2026']]);
    backend.verify(); // nothing was asked for twice
  });

  it('opens and closes the upload part', async () => {
    openAs('manager');
    backend.expectOne('/api/members?branch_id=2&limit=500&offset=0').flush([asha]);
    await fixture.whenStable();
    const button = page.querySelector<HTMLElement>('.heading-container button')!;
    expect(page.querySelector('app-member-upload')).toBeNull();
    button.click();
    await fixture.whenStable();
    expect(page.querySelector('app-member-upload')).not.toBeNull();
    button.click();
    await fixture.whenStable();
    expect(page.querySelector('app-member-upload')).toBeNull();
  });

  it('loads the members again after an upload is saved', async () => {
    openAs('manager');
    backend.expectOne('/api/members?branch_id=2&limit=500&offset=0').flush([asha]);
    await fixture.whenStable();
    page.querySelector<HTMLElement>('.heading-container button')!.click();
    await fixture.whenStable();

    const upload = fixture.debugElement.query(By.directive(MemberUpload));
    upload.componentInstance.saved.emit();
    fixture.detectChanges();
    backend.expectOne('/api/members?branch_id=2&limit=500&offset=0').flush([asha, ravi]);
    await fixture.whenStable();
    await vi.waitFor(() => expect(rows().map((row) => row[0])).toEqual(['Asha', 'Ravi']));
  });

  it('shows an error, and can try again', async () => {
    openAs('admin');
    backend
      .expectOne('/api/members?limit=500&offset=0')
      .flush('', { status: 500, statusText: 'Error' });
    await fixture.whenStable();
    expect(page.textContent).toContain('Could not load the members');

    page.querySelector<HTMLElement>('app-member-list button')!.click();
    fixture.detectChanges();
    backend.expectOne('/api/members?limit=500&offset=0').flush([asha]);
    await fixture.whenStable();
    expect(page.textContent).toContain('Asha');
  });
});
