import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { BranchList } from './branch_list.component';

describe('BranchList', () => {
  let fixture: ComponentFixture<BranchList>;
  let page: HTMLElement;
  let backend: HttpTestingController; // pretend backend

  const branches = [
    { id: 1, name: 'Anna Nagar', city: 'Chennai' },
    { id: 2, name: 'Velachery', city: null },
  ];

  beforeEach(() => {
    TestBed.configureTestingModule({ providers: [provideHttpClientTesting()] });
    fixture = TestBed.createComponent(BranchList);
    page = fixture.nativeElement;
    backend = TestBed.inject(HttpTestingController);
    fixture.detectChanges(); // show the page
  });

  function rows() {
    return Array.from(page.querySelectorAll('tbody tr'), (row) =>
      Array.from(row.children, (cell) => cell.textContent!.trim()),
    );
  }

  it('shows the name and city of each branch', async () => {
    backend.expectOne('/api/branches').flush(branches);
    await fixture.whenStable();
    expect(rows()).toEqual([
      ['Anna Nagar', 'Chennai'],
      ['Velachery', '–'], // no city
    ]);
  });

  it('says so when there are no branches', async () => {
    backend.expectOne('/api/branches').flush([]);
    await fixture.whenStable();
    expect(page.textContent).toContain('No branches yet');
  });

  it('loads the list again after a branch was added', async () => {
    backend.expectOne('/api/branches').flush(branches.slice(0, 1));
    await fixture.whenStable();
    const name = page.querySelector('input')!;
    name.value = 'Velachery';
    name.dispatchEvent(new Event('input'));
    page.querySelector<HTMLButtonElement>('button[type=submit]')!.click();
    backend.expectOne({ method: 'POST', url: '/api/branches' }).flush(branches[1]);

    await vi.waitFor(() => {
      fixture.detectChanges();
      backend.expectOne({ method: 'GET', url: '/api/branches' }).flush(branches);
    });
    await fixture.whenStable();
    expect(rows()).toHaveLength(2);
    expect(page.textContent).toContain('Velachery was added.'); // still there
  });

  it('shows an error, and can try again', async () => {
    backend.expectOne('/api/branches').flush('', { status: 500, statusText: 'Error' });
    await fixture.whenStable();
    expect(page.textContent).toContain('Could not load the branches');

    page.querySelector('button')!.click();
    fixture.detectChanges();
    backend.expectOne('/api/branches').flush(branches);
    await fixture.whenStable();
    expect(rows()).toHaveLength(2);
  });
});
