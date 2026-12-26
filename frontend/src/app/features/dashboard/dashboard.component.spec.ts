import { registerLocaleData } from '@angular/common';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import indiaFormat from '@angular/common/locales/en-IN';
import { LOCALE_ID } from '@angular/core';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { provideRouter } from '@angular/router';
import { Auth } from '../../shared/services/auth.service';
import { Dashboard } from './dashboard.component';

registerLocaleData(indiaFormat);

describe('Dashboard', () => {
  let fixture: ComponentFixture<Dashboard>;
  let page: HTMLElement;
  let backend: HttpTestingController; // pretend backend

  function openAs(role: 'admin' | 'manager') {
    TestBed.configureTestingModule({
      providers: [
        provideHttpClientTesting(),
        provideRouter([]),
        { provide: LOCALE_ID, useValue: 'en-IN' },
      ],
    });
    const branch_id = role === 'admin' ? null : 1;
    TestBed.inject(Auth).user.set({ access_token: 'token', role, branch_id });
    fixture = TestBed.createComponent(Dashboard);
    page = fixture.nativeElement;
    backend = TestBed.inject(HttpTestingController);
    fixture.detectChanges(); // show the page
  }

  function title() {
    return page.querySelector('h2')!.textContent!.trim();
  }

  // The open list is outside the component, so search the whole document
  async function pick(name: string) {
    page.querySelector<HTMLElement>('.mat-mdc-select-trigger')!.click();
    fixture.detectChanges();
    const choices = Array.from(document.querySelectorAll<HTMLElement>('mat-option'));
    choices.find((choice) => choice.textContent!.trim() === name)!.click();
    fixture.detectChanges();
  }

  it('asks for the new numbers in every part when the admin picks a branch', async () => {
    openAs('admin');
    // All branches: no branch_id in the address
    backend.expectOne('/api/dashboard/kpis');
    backend.expectOne('/api/forecast/revenue');
    backend.expectOne('/api/members?expiring_in_days=7&sort=expiry_date&limit=5');
    backend.expectOne('/api/members?risk=high&active_only=true&sort=churn_score&limit=5');
    backend.expectOne('/api/branches').flush([
      { id: 1, name: 'Anna Nagar', city: 'Chennai' },
      { id: 2, name: 'Velachery', city: 'Chennai' },
    ]);
    await Promise.resolve();
    fixture.detectChanges();

    expect(title()).toBe('All branches');

    await pick('Velachery');
    expect(title()).toBe('Velachery');
    backend.expectOne('/api/dashboard/kpis?branch_id=2');
    backend.expectOne('/api/forecast/revenue?branch_id=2');
    backend.expectOne('/api/targets/plan?branch_id=2');
    backend.expectOne('/api/members?branch_id=2&expiring_in_days=7&sort=expiry_date&limit=5');
    backend.expectOne(
      '/api/members?branch_id=2&risk=high&active_only=true&sort=churn_score&limit=5',
    );

    // And back to all branches
    await pick('All branches');
    expect(page.querySelector('mat-select')!.textContent).toContain('All branches');
    backend.expectOne('/api/dashboard/kpis');
    backend.expectOne('/api/forecast/revenue');
    backend.expectOne('/api/members?expiring_in_days=7&sort=expiry_date&limit=5');
    backend.expectOne('/api/members?risk=high&active_only=true&sort=churn_score&limit=5');
  });

  it('shows a manager the name of their branch, and no branch picker', async () => {
    openAs('manager');
    expect(page.querySelector('mat-select')).toBeNull();
    backend.expectOne('/api/dashboard/kpis?branch_id=1');
    backend.expectOne('/api/forecast/revenue?branch_id=1');
    backend.expectOne('/api/targets/plan?branch_id=1');
    backend.expectOne('/api/members?branch_id=1&expiring_in_days=7&sort=expiry_date&limit=5');
    backend.expectOne(
      '/api/members?branch_id=1&risk=high&active_only=true&sort=churn_score&limit=5',
    );
    backend.expectOne('/api/branches').flush([
      { id: 1, name: 'Anna Nagar', city: 'Chennai' },
      { id: 2, name: 'Velachery', city: 'Chennai' },
    ]);
    await Promise.resolve();
    fixture.detectChanges();
    expect(title()).toBe('Anna Nagar');
    backend.verify(); // nothing was asked for twice
  });
});
