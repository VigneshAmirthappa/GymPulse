import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { PtPackageList } from './pt_package_list.component';

describe('PtPackageList', () => {
  let fixture: ComponentFixture<PtPackageList>;
  let page: HTMLElement;
  let backend: HttpTestingController; // pretend backend

  const listAddress = '/api/pt-packages?include_inactive=true';
  const packages = [
    { id: 1, name: 'PT 12', sessions: 12, price: '9000.00', is_active: true },
    { id: 2, name: 'PT 24', sessions: 24, price: '16000.00', is_active: true },
  ];

  beforeEach(() => {
    TestBed.configureTestingModule({ providers: [provideHttpClientTesting()] });
    fixture = TestBed.createComponent(PtPackageList);
    page = fixture.nativeElement;
    backend = TestBed.inject(HttpTestingController);
    fixture.detectChanges(); // show the page
  });

  // The text of each row, without the buttons
  function rows() {
    return Array.from(page.querySelectorAll('tbody tr'), (row) =>
      Array.from(row.children, (cell) => cell.textContent!.trim().replace(/\s+/g, ' ')).slice(0, 3),
    );
  }

  function button(label: string) {
    return page.querySelector<HTMLButtonElement>(`button[aria-label="${label}"]`)!;
  }

  // Answers the first request for the list
  async function show(list: object[]) {
    backend.expectOne(listAddress).flush(list);
    await fixture.whenStable();
  }

  // Answers the request that loads the list again
  async function showAgain(list: object[]) {
    await vi.waitFor(() => {
      fixture.detectChanges();
      backend.expectOne({ method: 'GET', url: listAddress }).flush(list);
    });
    await fixture.whenStable();
  }

  it('shows the sessions and price of each package', async () => {
    await show(packages);
    expect(rows()).toEqual([
      ['PT 12', '12', '₹9,000'],
      ['PT 24', '24', '₹16,000'],
    ]);
  });

  it('says so when there are no packages', async () => {
    await show([]);
    expect(page.textContent).toContain('No packages yet');
  });

  it('shows the new price after a change', async () => {
    await show(packages);
    button('Edit PT 24').click();
    await fixture.whenStable();
    expect(page.querySelectorAll('app-pt-package-form')).toHaveLength(1); // only one form at a time
    const priceBox = page.querySelectorAll('input')[2];
    priceBox.value = '15000';
    priceBox.dispatchEvent(new Event('input'));
    page.querySelector<HTMLButtonElement>('button[type=submit]')!.click();
    const changed = { ...packages[1], price: '15000.00' };
    backend.expectOne({ method: 'PATCH', url: '/api/pt-packages/2' }).flush(changed);

    await showAgain([packages[0], changed]);
    expect(rows()[1]).toEqual(['PT 24', '24', '₹15,000']);
  });

  it.each([
    [true, 'Switch off PT 24', 'Switch on PT 24', 'PT 24 Off'],
    [false, 'Switch on PT 24', 'Switch off PT 24', 'PT 24'],
  ])('switches a package (on sale: %s)', async (is_active, before, after, newName) => {
    await show([{ ...packages[1], is_active }]);
    button(before).click();
    const switched = { ...packages[1], is_active: !is_active };
    const request = backend.expectOne({ method: 'PATCH', url: '/api/pt-packages/2' });
    expect(request.request.body).toEqual({ is_active: !is_active });
    request.flush(switched);

    await showAgain([switched]);
    expect(rows()[0][0]).toBe(newName);
    expect(button(after).disabled).toBe(false);
  });

  it('says so when a package could not be switched', async () => {
    await show(packages);
    button('Switch off PT 24').click();
    backend.expectOne('/api/pt-packages/2').flush('', { status: 500, statusText: 'Server Error' });
    await vi.waitFor(() => {
      fixture.detectChanges();
      expect(page.querySelector('[role=alert]')!.textContent).toContain('Could not switch');
    });
    expect(button('Switch off PT 24').disabled).toBe(false); // can try again
  });

  it('shows an error, and loads again on "Try again"', async () => {
    backend.expectOne(listAddress).flush('', { status: 500, statusText: 'Server Error' });
    await fixture.whenStable();
    expect(page.textContent).toContain('Could not load the packages');
    page.querySelector('button')!.click();
    fixture.detectChanges();
    await show(packages);
    expect(rows()).toHaveLength(2);
  });
});
