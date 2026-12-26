import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { GoalForm } from './goal_form.component';

describe('GoalForm', () => {
  let fixture: ComponentFixture<GoalForm>;
  let page: HTMLElement;
  let backend: HttpTestingController; // pretend backend
  let timesSaved: number;

  beforeEach(async () => {
    TestBed.configureTestingModule({ providers: [provideHttpClientTesting()] });
    fixture = TestBed.createComponent(GoalForm);
    fixture.componentRef.setInput('branchId', 1);
    timesSaved = 0;
    fixture.componentInstance.saved.subscribe(() => timesSaved++);
    page = fixture.nativeElement;
    backend = TestBed.inject(HttpTestingController);
    await fixture.whenStable();
  });

  function amountBox() {
    return page.querySelector('input')!;
  }

  function type(amount: string) {
    amountBox().value = amount;
    amountBox().dispatchEvent(new Event('input'));
  }

  function clickSave() {
    page.querySelector('button')!.click();
  }

  it('saves the goal, tells the planner and empties the box', async () => {
    type('1400000');
    clickSave();
    const request = backend.expectOne('/api/targets');
    expect(request.request.method).toBe('PUT');
    expect(request.request.body).toEqual({ branch_id: 1, target_amount: 1400000 });
    request.flush({});

    await vi.waitFor(() => expect(page.textContent).toContain('Goal saved'));
    expect(timesSaved).toBe(1);
    expect(amountBox().value).toBe('');
    expect(page.textContent).not.toContain('Enter the goal');
  });

  it.each([
    ['', 'Enter the goal'],
    ['0', 'must be more than 0'],
    ['100000000', 'too big'],
  ])('does not send "%s"', async (amount, message) => {
    type(amount);
    clickSave();
    await fixture.whenStable();
    expect(page.textContent).toContain(message);
    backend.expectNone('/api/targets');
  });

  it('keeps the amount when saving fails', async () => {
    type('1400000');
    clickSave();
    backend.expectOne('/api/targets').flush('', { status: 500, statusText: 'Error' });
    await vi.waitFor(() => expect(page.textContent).toContain('Could not save the goal'));
    expect(amountBox().value).toBe('1400000');
    expect(timesSaved).toBe(0);
  });

  it('empties the box when the branch changes', async () => {
    type('1400000');
    await fixture.whenStable();
    expect(amountBox().value).toBe('1400000');

    fixture.componentRef.setInput('branchId', 2);
    await fixture.whenStable();
    expect(amountBox().value).toBe('');
  });
});
