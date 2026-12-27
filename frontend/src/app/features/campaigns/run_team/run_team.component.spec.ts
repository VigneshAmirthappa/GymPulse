import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { RunTeam } from './run_team.component';

describe('RunTeam', () => {
  let fixture: ComponentFixture<RunTeam>;
  let page: HTMLElement;
  let backend: HttpTestingController; // pretend backend
  let savedCount: number; // how often the list was told to load again

  beforeEach(() => {
    TestBed.configureTestingModule({ providers: [provideHttpClientTesting()] });
    fixture = TestBed.createComponent(RunTeam);
    fixture.componentRef.setInput('branch', { id: 2, name: 'Velachery' });
    page = fixture.nativeElement;
    backend = TestBed.inject(HttpTestingController);
    savedCount = 0;
    fixture.componentInstance.saved.subscribe(() => savedCount++);
    fixture.detectChanges(); // show the page
  });

  function button() {
    return page.querySelector('button');
  }

  // Clicks the button, and returns the request that was sent
  function run() {
    button()!.click();
    fixture.detectChanges();
    return backend.expectOne('/api/campaigns/run');
  }

  async function waitForText(selector: string, text: string) {
    await vi.waitFor(() => {
      fixture.detectChanges();
      expect(page.querySelector(selector)?.textContent).toContain(text);
    });
  }

  it('asks for a branch first', () => {
    fixture.componentRef.setInput('branch', { id: null, name: 'All branches' });
    fixture.detectChanges();
    expect(button()!.disabled).toBe(true);
    expect(page.textContent).toContain('Pick one branch');
  });

  it('runs the team once, then says the messages are ready', async () => {
    fixture.componentInstance.type.set('pt');
    const sent = run();
    expect(sent.request.method).toBe('POST');
    expect(sent.request.body).toEqual({ branch_id: 2, campaign_type: 'pt' });
    expect(button()!.disabled).toBe(true); // no second run while waiting
    expect(page.querySelector('mat-progress-bar')).not.toBeNull();

    sent.flush({ campaign_id: 9, answer: 'Done' });
    await waitForText('.result', 'New messages for Velachery are ready to check.');
    expect(savedCount).toBe(1);
    expect(button()!.disabled).toBe(false);
  });

  it('shows why the team wrote nothing', async () => {
    run().flush({ campaign_id: null, answer: 'No members found.' });
    await waitForText('.result', 'No members found.');
    expect(savedCount).toBe(0);
  });

  it('shows why the team could not run', async () => {
    const reason = 'The AI is not set up yet';
    run().flush({ detail: reason }, { status: 503, statusText: 'Error' });
    await waitForText('[role=alert]', reason);
    expect(savedCount).toBe(0);
    expect(button()!.disabled).toBe(false); // can try again
  });
});
