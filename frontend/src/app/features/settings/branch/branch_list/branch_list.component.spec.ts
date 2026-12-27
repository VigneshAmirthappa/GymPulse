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

  // Name and city of each row, without the buttons
  function rows() {
    return Array.from(page.querySelectorAll('tbody tr'), (row) =>
      Array.from(row.children, (cell) => cell.textContent!.trim()).slice(0, 2),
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

  // Opens the form of Velachery, in place of its row
  async function openEdit() {
    backend.expectOne('/api/branches').flush(branches);
    await fixture.whenStable();
    page.querySelector<HTMLButtonElement>('button[aria-label="Edit Velachery"]')!.click();
    await fixture.whenStable();
    expect(page.querySelectorAll('app-branch-form')).toHaveLength(1); // the add form is hidden
  }

  it('changes a branch, then loads the list again', async () => {
    await openEdit();
    const name = page.querySelector('input')!;
    expect(name.value).toBe('Velachery');
    name.value = 'Velachery West';
    name.dispatchEvent(new Event('input'));
    page.querySelector<HTMLButtonElement>('button[type=submit]')!.click();
    const changed = { ...branches[1], name: 'Velachery West' };
    backend.expectOne({ method: 'PATCH', url: '/api/branches/2' }).flush(changed);

    await vi.waitFor(() => {
      fixture.detectChanges();
      backend.expectOne({ method: 'GET', url: '/api/branches' }).flush([branches[0], changed]);
    });
    await fixture.whenStable();
    expect(rows()[1]).toEqual(['Velachery West', '–']);
  });

  it('cancel closes the form and changes nothing', async () => {
    await openEdit();
    page.querySelector<HTMLButtonElement>('tbody button[type=button]:not([aria-label])')!.click();
    await fixture.whenStable();
    expect(rows()[1]).toEqual(['Velachery', '–']);
    backend.verify(); // no request
  });

  // Clicks Delete in the row of Velachery
  async function askToDelete() {
    backend.expectOne('/api/branches').flush(branches);
    await fixture.whenStable();
    page.querySelector<HTMLButtonElement>('button[aria-label="Delete Velachery"]')!.click();
    await fixture.whenStable();
  }

  // Clicks a button under the question
  function answer(name: string) {
    const buttons = page.querySelectorAll<HTMLButtonElement>('.confirm-sub-container button');
    Array.from(buttons)
      .find((each) => each.textContent!.trim() === name)!
      .click();
  }

  it('asks first, then deletes the branch', async () => {
    await askToDelete();
    expect(page.textContent).toContain('Delete Velachery? This cannot be undone.');
    answer('Yes, delete');
    backend
      .expectOne({ method: 'DELETE', url: '/api/branches/2' })
      .flush(null, { status: 204, statusText: 'No Content' });

    await vi.waitFor(() => {
      fixture.detectChanges();
      backend.expectOne({ method: 'GET', url: '/api/branches' }).flush([branches[0]]);
    });
    await fixture.whenStable();
    expect(rows()).toEqual([['Anna Nagar', 'Chennai']]);
  });

  it('cancel deletes nothing', async () => {
    await askToDelete();
    answer('Cancel');
    await fixture.whenStable();
    expect(rows()).toHaveLength(2);
    expect(page.querySelector('.confirm-sub-container')).toBeNull();
    backend.verify(); // no request
  });

  it('shows why a branch cannot be deleted', async () => {
    await askToDelete();
    answer('Yes, delete');
    const reason = "Branch 'Velachery' still has 40 members: it can only be deleted when empty";
    backend
      .expectOne('/api/branches/2')
      .flush({ detail: reason }, { status: 409, statusText: 'Error' });
    await vi.waitFor(() => {
      fixture.detectChanges();
      expect(page.querySelector('[role=alert]')!.textContent).toBe(reason);
    });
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
