import { registerLocaleData } from '@angular/common';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import indiaFormat from '@angular/common/locales/en-IN';
import { LOCALE_ID } from '@angular/core';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { Auth } from '../../../shared/services/auth.service';
import { TargetPlanner } from './target_planner.component';

registerLocaleData(indiaFormat);

describe('TargetPlanner', () => {
  let fixture: ComponentFixture<TargetPlanner>;
  let page: HTMLElement;
  let backend: HttpTestingController; // pretend backend

  const address = '/api/targets/plan?branch_id=2';
  const answer = {
    branch_name: 'Velachery',
    quarter_start: '2027-01-01',
    target: 1400000,
    forecast: 1300000,
    gap: 100000,
    on_track: false,
    mix: { renewals: 40, new_members: 30, pt: 15, upgrades: 15 },
    actions: [
      { lever: 'renewals', count: 4, value: 10000, limit: 4, brings: 40000 },
      { lever: 'new_members', count: 5, value: 6000, limit: null, brings: 30000 },
    ],
    brings: 70000,
    still_short: 30000,
  };
  const noGoal = {
    ...answer,
    target: null,
    gap: null,
    on_track: null,
    actions: [],
    brings: 0,
    still_short: null,
  };

  function open(branchId: number | null, role: 'admin' | 'manager' = 'manager') {
    TestBed.configureTestingModule({
      providers: [provideHttpClientTesting(), { provide: LOCALE_ID, useValue: 'en-IN' }],
    });
    TestBed.inject(Auth).user.set({ access_token: 'token', role, branch_id: null });
    fixture = TestBed.createComponent(TargetPlanner);
    fixture.componentRef.setInput('branchId', branchId);
    page = fixture.nativeElement;
    backend = TestBed.inject(HttpTestingController);
    fixture.detectChanges(); // show the page
  }

  it('asks for nothing until a branch is picked', () => {
    open(null);
    backend.verify(); // no request was sent
    expect(page.textContent).toContain('Pick a branch');

    fixture.componentRef.setInput('branchId', 2);
    fixture.detectChanges();
    backend.expectOne(address);
    expect(page.textContent).not.toContain('Pick a branch');
  });

  it('shows the gap and how to close it', async () => {
    open(2);
    backend.expectOne(address).flush(answer);
    await fixture.whenStable();

    const numbers = Array.from(page.querySelectorAll('.number'), (n) => n.textContent!.trim());
    expect(numbers).toEqual(['₹14,00,000', '₹13,00,000', '₹1,00,000']);
    const rows = Array.from(page.querySelectorAll('tbody tr'), (row) =>
      Array.from(row.children, (cell) => cell.textContent!.trim()),
    );
    expect(rows).toEqual([
      ['Save renewals at risk', '4', '4', '₹10,000', '₹40,000'],
      ['Sign up new members', '5', 'No limit', '₹6,000', '₹30,000'],
    ]);
    expect(page.textContent).toContain('₹30,000 short of the goal');
  });

  it('shows no actions when the branch is on track', async () => {
    open(2);
    backend.expectOne(address).flush({ ...answer, gap: 0, on_track: true });
    await fixture.whenStable();
    expect(page.textContent).toContain('On track');
    expect(page.querySelector('table')).toBeNull();
  });

  it('shows only the forecast when there is no goal', async () => {
    open(2);
    backend.expectOne(address).flush(noGoal);
    await fixture.whenStable();

    const numbers = Array.from(page.querySelectorAll('.number'), (n) => n.textContent!.trim());
    expect(numbers).toEqual(['₹13,00,000']);
    expect(page.textContent).toContain('No goal set yet');
    expect(page.textContent).toContain('The admin has to set one');
    expect(page.querySelector('table')).toBeNull();
    expect(page.querySelector('app-mix-form')).toBeNull();
  });

  it('asks for a new plan when the mix changes, and forgets it for another branch', async () => {
    open(2);
    backend.expectOne(address).flush(answer);
    await fixture.whenStable();

    const mix = { renewals: 70, new_members: 30, pt: 0, upgrades: 0 };
    page.querySelectorAll('input').forEach((box, i) => {
      box.value = String(Object.values(mix)[i]);
      box.dispatchEvent(new Event('input'));
    });
    page.querySelector<HTMLElement>('app-mix-form button')!.click();
    await vi.waitFor(() => {
      fixture.detectChanges();
      backend
        .expectOne(`${address}&renewals=70&new_members=30&pt=0&upgrades=0`)
        .flush({ ...answer, mix });
    });
    await fixture.whenStable();
    expect(page.querySelector('input')!.value).toBe('70');

    fixture.componentRef.setInput('branchId', 3);
    fixture.detectChanges();
    backend.expectOne('/api/targets/plan?branch_id=3');
  });

  it('loads the plan again after the admin saves a goal', async () => {
    open(2, 'admin');
    backend.expectOne(address).flush(noGoal);
    await fixture.whenStable();
    expect(page.textContent).toContain('Set one below');

    const box = page.querySelector('input')!;
    box.value = '1400000';
    box.dispatchEvent(new Event('input'));
    page.querySelector<HTMLElement>('app-goal-form button')!.click();
    backend.expectOne('/api/targets').flush({});
    await vi.waitFor(() => {
      fixture.detectChanges();
      backend.expectOne(address).flush(answer);
    });
    await fixture.whenStable();
    expect(page.textContent).toContain('₹14,00,000');
  });

  it('shows no goal form to a manager, or for all branches', () => {
    open(2, 'manager');
    expect(page.querySelector('app-goal-form')).toBeNull();
    TestBed.inject(Auth).user.set({ access_token: 'token', role: 'admin', branch_id: null });
    fixture.componentRef.setInput('branchId', null);
    fixture.detectChanges();
    expect(page.querySelector('app-goal-form')).toBeNull();
  });

  it.each([
    [404, 'No forecast has been made'],
    [409, 'older quarter'],
    [500, 'Could not load the target plan'],
  ])('explains error %i', async (status, message) => {
    open(2);
    backend.expectOne(address).flush('', { status, statusText: 'Error' });
    await fixture.whenStable();
    expect(page.textContent).toContain(message);
    expect(page.querySelector('button')!.textContent).toContain('Try again');
  });
});
