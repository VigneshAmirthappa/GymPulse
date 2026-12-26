import { registerLocaleData } from '@angular/common';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import indiaFormat from '@angular/common/locales/en-IN';
import { LOCALE_ID } from '@angular/core';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { KeyNumbers } from './key_numbers.component';

registerLocaleData(indiaFormat);

describe('KeyNumbers', () => {
  let fixture: ComponentFixture<KeyNumbers>;
  let page: HTMLElement;
  let backend: HttpTestingController; // a pretend backend: we decide what it answers

  const answer = {
    active_members: 661,
    revenue_this_month: '1530000.00',
    expiring_in_7_days: 44,
    high_risk_members: 15,
  };

  beforeEach(() => {
    TestBed.configureTestingModule({
      providers: [provideHttpClientTesting(), { provide: LOCALE_ID, useValue: 'en-IN' }],
    });
    fixture = TestBed.createComponent(KeyNumbers);
    page = fixture.nativeElement;
    backend = TestBed.inject(HttpTestingController);
    fixture.detectChanges(); // show the page, which asks the backend
  });

  it('shows the 4 numbers', async () => {
    expect(page.querySelector('mat-progress-bar')).not.toBeNull(); // still waiting
    backend.expectOne('/api/dashboard/kpis').flush(answer);
    await fixture.whenStable();

    const numbers = Array.from(page.querySelectorAll('.number'), (n) => n.textContent!.trim());
    expect(numbers).toEqual(['661', '₹15,30,000', '44', '15']);
    expect(page.querySelector('mat-progress-bar')).toBeNull();
  });

  it('shows an error, and can try again', async () => {
    backend.expectOne('/api/dashboard/kpis').flush('', { status: 500, statusText: 'Error' });
    await fixture.whenStable();
    expect(page.textContent).toContain('Could not load the key numbers');

    page.querySelector('button')!.click();
    fixture.detectChanges();
    backend.expectOne('/api/dashboard/kpis').flush(answer);
    await fixture.whenStable();
    expect(page.textContent).toContain('661');
    expect(page.textContent).not.toContain('Could not load');
  });
});
