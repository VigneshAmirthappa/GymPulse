import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { PlanForm } from './plan_form.component';

describe('PlanForm', () => {
  let fixture: ComponentFixture<PlanForm>;
  let page: HTMLElement;
  let backend: HttpTestingController; // pretend backend
  let timesSaved: number;

  beforeEach(async () => {
    TestBed.configureTestingModule({ providers: [provideHttpClientTesting()] });
    fixture = TestBed.createComponent(PlanForm);
    timesSaved = 0;
    fixture.componentInstance.saved.subscribe(() => timesSaved++);
    page = fixture.nativeElement;
    backend = TestBed.inject(HttpTestingController);
    await fixture.whenStable();
  });

  // Name, length, price and freeze days
  function boxes() {
    return Array.from(page.querySelectorAll('input'));
  }

  function type(...texts: string[]) {
    texts.forEach((text, index) => {
      boxes()[index].value = text;
      boxes()[index].dispatchEvent(new Event('input'));
    });
  }

  function clickAdd() {
    page.querySelector('button')!.click();
  }

  it('adds the plan, tells the list and empties the boxes', async () => {
    type(' Two months ', '2', '3800', '5');
    clickAdd();
    const request = backend.expectOne('/api/plans');
    const newPlan = { name: 'Two months', duration_months: 2, price: 3800, freeze_days: 5 };
    expect(request.request.method).toBe('POST');
    expect(request.request.body).toEqual(newPlan);
    request.flush({ ...newPlan, id: 5, price: '3800.00', is_active: true });

    await vi.waitFor(() => expect(page.textContent).toContain('Two months was added.'));
    expect(timesSaved).toBe(1);
    expect(boxes().map((box) => box.value)).toEqual(['', '', '', '0']);
    expect(page.querySelector('mat-error')).toBeNull();
  });

  it.each([
    [['  ', '2', '3800', '5'], 'Enter the name'],
    [['Two months', '', '3800', '5'], 'Enter the length'],
    [['Two months', '0', '3800', '5'], 'At least 1 month'],
    [['Two months', '61', '3800', '5'], 'At most 60 months'],
    [['Two months', '1.5', '3800', '5'], 'Use a whole number'],
    [['Two months', '2', '', '5'], 'Enter the price'],
    [['Two months', '2', '-1', '5'], 'At least ₹0'],
    [['Two months', '2', '3800', ''], 'Enter the days, or 0'],
    [['Two months', '2', '3800', '366'], 'At most 365 days'],
  ])('does not send %j', async (texts, message) => {
    type(...texts);
    clickAdd();
    await fixture.whenStable();
    const errors = Array.from(page.querySelectorAll('mat-error'), (error) => error.textContent);
    expect(errors).toEqual([message]);
    backend.expectNone('/api/plans');
  });

  it('changes a plan, starting with its old values', async () => {
    const oldPlan = { id: 2, name: 'Quarterly', duration_months: 3, price: '5500.00' };
    fixture.componentRef.setInput('oldPlan', { ...oldPlan, freeze_days: 7, is_active: true });
    await fixture.whenStable();
    expect(page.querySelector('.form-title')!.textContent).toBe('Change Quarterly');
    expect(boxes().map((box) => box.value)).toEqual(['Quarterly', '3', '5500', '7']);

    type('Quarterly', '3', '6000', '7');
    clickAdd();
    const request = backend.expectOne('/api/plans/2');
    const newPlan = { name: 'Quarterly', duration_months: 3, price: 6000, freeze_days: 7 };
    expect(request.request.method).toBe('PATCH');
    expect(request.request.body).toEqual(newPlan);
    request.flush({ ...newPlan, id: 2, price: '6000.00', is_active: true });
    await vi.waitFor(() => expect(timesSaved).toBe(1));
  });

  it('shows why the plan was not added, and keeps the text', async () => {
    type('Monthly', '1', '2000', '0');
    clickAdd();
    const reason = "The name 'Monthly' is already used";
    backend.expectOne('/api/plans').flush({ detail: reason }, { status: 409, statusText: 'Error' });
    await vi.waitFor(() => expect(page.querySelector('[role=alert]')!.textContent).toBe(reason));
    expect(boxes()[0].value).toBe('Monthly');
    expect(timesSaved).toBe(0);
  });
});
