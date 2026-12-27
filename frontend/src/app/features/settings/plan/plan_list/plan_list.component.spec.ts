import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { PlanList } from './plan_list.component';

describe('PlanList', () => {
  let fixture: ComponentFixture<PlanList>;
  let page: HTMLElement;
  let backend: HttpTestingController; // pretend backend

  const listAddress = '/api/plans?include_inactive=true';
  const plans = [
    { id: 1, name: 'Monthly', duration_months: 1, price: '2000.00', freeze_days: 0 },
    { id: 2, name: 'Annual', duration_months: 12, price: '18000.00', freeze_days: 30 },
  ].map((plan) => ({ ...plan, is_active: true }));

  beforeEach(() => {
    TestBed.configureTestingModule({ providers: [provideHttpClientTesting()] });
    fixture = TestBed.createComponent(PlanList);
    page = fixture.nativeElement;
    backend = TestBed.inject(HttpTestingController);
    fixture.detectChanges(); // show the page
  });

  // The text of each row, without the buttons
  function rows() {
    return Array.from(page.querySelectorAll('tbody tr'), (row) =>
      Array.from(row.children, (cell) => cell.textContent!.trim()).slice(0, 4),
    );
  }

  it('shows the length, price and freeze days of each plan', async () => {
    backend.expectOne(listAddress).flush(plans);
    await fixture.whenStable();
    expect(rows()).toEqual([
      ['Monthly', '1 month', '₹2,000', '0'],
      ['Annual', '12 months', '₹18,000', '30'],
    ]);
  });

  it('says so when there are no plans', async () => {
    backend.expectOne(listAddress).flush([]);
    await fixture.whenStable();
    expect(page.textContent).toContain('No plans yet');
  });

  it('loads the list again after a plan was added', async () => {
    backend.expectOne(listAddress).flush(plans.slice(0, 1));
    await fixture.whenStable();
    ['Annual', '12', '18000', '30'].forEach((text, index) => {
      const box = page.querySelectorAll('input')[index];
      box.value = text;
      box.dispatchEvent(new Event('input'));
    });
    page.querySelector<HTMLButtonElement>('button[type=submit]')!.click();
    backend.expectOne({ method: 'POST', url: '/api/plans' }).flush(plans[1]);

    await vi.waitFor(() => {
      fixture.detectChanges();
      backend.expectOne({ method: 'GET', url: listAddress }).flush(plans);
    });
    await fixture.whenStable();
    expect(rows()).toHaveLength(2);
    expect(page.textContent).toContain('Annual was added.'); // still there
  });

  // Opens the form of Annual, in place of its row
  async function openEdit() {
    backend.expectOne(listAddress).flush(plans);
    await fixture.whenStable();
    page.querySelector<HTMLButtonElement>('button[aria-label="Edit Annual"]')!.click();
    await fixture.whenStable();
    expect(page.querySelectorAll('app-plan-form')).toHaveLength(1); // the add form is hidden
    expect(page.querySelector('.form-title')!.textContent).toBe('Change Annual');
  }

  it('changes a plan and loads the list again', async () => {
    await openEdit();
    const price = page.querySelectorAll('input')[2];
    price.value = '20000';
    price.dispatchEvent(new Event('input'));
    page.querySelector<HTMLButtonElement>('button[type=submit]')!.click();
    const changed = { ...plans[1], price: '20000.00' };
    backend.expectOne({ method: 'PATCH', url: '/api/plans/2' }).flush(changed);

    await vi.waitFor(() => {
      fixture.detectChanges();
      backend.expectOne({ method: 'GET', url: listAddress }).flush([plans[0], changed]);
    });
    await fixture.whenStable();
    expect(rows()[1]).toEqual(['Annual', '12 months', '₹20,000', '30']);
    expect(page.querySelector('.form-title')!.textContent).toBe('Add a plan');
  });

  it('closes the form on "Cancel" and changes nothing', async () => {
    await openEdit();
    const buttons = Array.from(page.querySelectorAll<HTMLButtonElement>('app-plan-form button'));
    buttons.find((button) => button.textContent!.trim() === 'Cancel')!.click();
    await fixture.whenStable();
    expect(rows()[1]).toEqual(['Annual', '12 months', '₹18,000', '30']);
    backend.verify(); // no request was sent
  });

  function button(label: string) {
    return page.querySelector<HTMLButtonElement>(`button[aria-label="${label}"]`)!;
  }

  it.each([
    [true, 'Switch off Annual', 'Switch on Annual', 'Annual Off'],
    [false, 'Switch on Annual', 'Switch off Annual', 'Annual'],
  ])('switches a plan (on sale: %s)', async (is_active, before, after, newName) => {
    backend.expectOne(listAddress).flush([{ ...plans[1], is_active }]);
    await fixture.whenStable();
    button(before).click();
    const switched = { ...plans[1], is_active: !is_active };
    const request = backend.expectOne({ method: 'PATCH', url: '/api/plans/2' });
    expect(request.request.body).toEqual({ is_active: !is_active });
    request.flush(switched);

    await vi.waitFor(() => {
      fixture.detectChanges();
      backend.expectOne({ method: 'GET', url: listAddress }).flush([switched]);
    });
    await fixture.whenStable();
    expect(rows()[0][0].replace(/\s+/g, ' ')).toBe(newName);
    expect(button(after).disabled).toBe(false);
  });

  it('says so when a plan could not be switched', async () => {
    backend.expectOne(listAddress).flush(plans);
    await fixture.whenStable();
    button('Switch off Annual').click();
    backend.expectOne('/api/plans/2').flush('', { status: 500, statusText: 'Server Error' });
    await vi.waitFor(() => {
      fixture.detectChanges();
      expect(page.querySelector('[role=alert]')!.textContent).toContain('Could not switch');
    });
    expect(button('Switch off Annual').disabled).toBe(false); // can try again
  });

  it('shows an error, and loads again on "Try again"', async () => {
    backend.expectOne(listAddress).flush('', { status: 500, statusText: 'Server Error' });
    await fixture.whenStable();
    expect(page.textContent).toContain('Could not load the plans');

    page.querySelector('button')!.click();
    fixture.detectChanges();
    backend.expectOne(listAddress).flush(plans);
    await fixture.whenStable();
    expect(rows()).toHaveLength(2);
    expect(page.textContent).not.toContain('Could not load the plans');
  });
});
