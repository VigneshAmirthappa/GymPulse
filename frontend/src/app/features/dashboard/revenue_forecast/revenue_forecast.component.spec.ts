import { registerLocaleData } from '@angular/common';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import indiaFormat from '@angular/common/locales/en-IN';
import { LOCALE_ID } from '@angular/core';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { provideEchartsCore } from 'ngx-echarts';
import { RevenueForecast } from './revenue_forecast.component';

registerLocaleData(indiaFormat);

describe('RevenueForecast', () => {
  let fixture: ComponentFixture<RevenueForecast>;
  let page: HTMLElement;
  let backend: HttpTestingController; // a pretend backend: we decide what it answers

  // The tests have no real screen to draw on, so we use a pretend chart and check what it is given
  const setOption = vi.fn();
  const pretendChart = {
    setOption,
    on: () => {},
    off: () => {},
    resize: () => {},
    dispose: () => {},
    isDisposed: () => false,
  };

  const answer = {
    branch_name: 'All branches',
    range_chance: 0.8,
    months: [
      { month: '2026-12', guess: 1602216, low: 1145882, high: 2058551 },
      { month: '2027-01', guess: 1630024, low: 1170214, high: 2089833 },
      { month: '2027-02', guess: 1657275, low: 1194016, high: 2120533 },
      { month: '2027-03', guess: 1683981, low: 1217298, high: 2150663 },
    ],
    next_quarter: { start: '2027-01', guess: 4971280, low: 3581528, high: 6361029 },
  };

  beforeEach(() => {
    setOption.mockClear();
    vi.stubGlobal(
      'ResizeObserver',
      class {
        observe() {}
        unobserve() {}
        disconnect() {}
      },
    );
    TestBed.configureTestingModule({
      providers: [
        provideHttpClientTesting(),
        provideEchartsCore({ echarts: { init: () => pretendChart } }),
        { provide: LOCALE_ID, useValue: 'en-IN' },
      ],
    });
    fixture = TestBed.createComponent(RevenueForecast);
    page = fixture.nativeElement;
    backend = TestBed.inject(HttpTestingController);
    fixture.detectChanges(); // show the page, which asks the backend
  });

  afterEach(() => vi.unstubAllGlobals());

  it('shows the quarter total, the chart and the table', async () => {
    expect(page.querySelector('mat-progress-bar')).not.toBeNull(); // still waiting
    backend.expectOne('/api/forecast/revenue').flush(answer);
    await fixture.whenStable();

    expect(page.querySelector('mat-progress-bar')).toBeNull();
    expect(page.querySelector('.number')!.textContent).toBe('₹49,71,280');
    expect(page.querySelector('.quarter')!.textContent).toContain('Jan 2027');
    expect(page.querySelector('.quarter')!.textContent).toContain('Mar 2027');

    const firstRow = page.querySelector('tbody tr')!;
    const cells = Array.from(firstRow.children, (cell) => cell.textContent);
    expect(cells).toEqual(['Dec 2026', '₹11,45,882', '₹16,02,216', '₹20,58,551']);

    await vi.waitFor(() => expect(setOption).toHaveBeenCalled());
    const [low, range, line] = setOption.mock.calls[0][0].series;
    expect(line.data).toEqual([1602216, 1630024, 1657275, 1683981]);
    expect(low.data[0] + range.data[0]).toBe(2058551); // the band ends at the high amount
  });

  it('explains when no forecast has been made yet', async () => {
    backend.expectOne('/api/forecast/revenue').flush('', { status: 404, statusText: 'Not Found' });
    await fixture.whenStable();
    expect(page.textContent).toContain('No forecast has been made yet');
    expect(page.textContent).not.toContain('Could not load');
  });

  it('shows an error, and can try again', async () => {
    backend.expectOne('/api/forecast/revenue').flush('', { status: 500, statusText: 'Error' });
    await fixture.whenStable();
    expect(page.textContent).toContain('Could not load the revenue forecast');

    page.querySelector('button')!.click();
    fixture.detectChanges();
    backend.expectOne('/api/forecast/revenue').flush(answer);
    await fixture.whenStable();
    expect(page.textContent).toContain('₹49,71,280');
    expect(page.textContent).not.toContain('Could not load');
  });
});
