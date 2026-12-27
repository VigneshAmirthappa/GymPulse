import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { By } from '@angular/platform-browser';
import { Campaign } from '../../shared/interfaces/campaign.interface';
import { Campaigns } from './campaigns.component';
import { RunTeam } from './run_team/run_team.component';

describe('Campaigns', () => {
  let fixture: ComponentFixture<Campaigns>;
  let page: HTMLElement;
  let backend: HttpTestingController; // pretend backend

  const campaign: Campaign = {
    id: 2,
    branch_id: 2,
    branch_name: 'Velachery',
    campaign_type: 'pt',
    status: 'draft',
    created_at: '2026-12-26T10:00:00Z',
    sent_at: null,
    drafts: [
      {
        id: 5,
        member_id: 7,
        member_name: 'Asha',
        message: 'Hi Asha',
        status: 'draft',
        approved_by: null,
      },
      {
        id: 6,
        member_id: 8,
        member_name: 'Ravi',
        message: 'Hi Ravi',
        status: 'rejected',
        approved_by: null,
      },
    ],
  };

  beforeEach(() => {
    TestBed.configureTestingModule({ providers: [provideHttpClientTesting()] });
    fixture = TestBed.createComponent(Campaigns);
    page = fixture.nativeElement;
    backend = TestBed.inject(HttpTestingController);
    fixture.detectChanges(); // show the page
    backend.expectOne('/api/branches').flush([]);
  });

  function texts(selector: string) {
    return Array.from(page.querySelectorAll(selector), (element) => element.textContent!.trim());
  }

  it('shows each campaign with its messages', async () => {
    backend.expectOne('/api/campaigns').flush([campaign]);
    await fixture.whenStable();
    expect(texts('.campaign-sub-container .card-title')).toEqual(['Personal training · Velachery']);
    expect(texts('.created')).toEqual(['Written on 26 Dec 2026']);
    expect(texts('.member-name')).toEqual(['Asha', 'Ravi']);
    expect(texts('.message')).toEqual(['Hi Asha', 'Hi Ravi']);
    expect(texts('.status')).toEqual(['To check', 'To check', 'Rejected']); // campaign first
  });

  it('loads again when another branch is picked', async () => {
    backend.expectOne('/api/campaigns').flush([campaign]);
    await fixture.whenStable();
    fixture.componentInstance.branch.set({ id: 3, name: 'Tambaram' });
    fixture.detectChanges();
    backend.expectOne('/api/campaigns?branch_id=3').flush([]);
    await fixture.whenStable();
    expect(page.textContent).toContain('No messages yet');
  });

  it('loads again when the AI team saved new messages', async () => {
    backend.expectOne('/api/campaigns').flush([]);
    await fixture.whenStable();
    fixture.debugElement.query(By.directive(RunTeam)).componentInstance.saved.emit();
    fixture.detectChanges();
    backend.expectOne('/api/campaigns').flush([campaign]);
    await fixture.whenStable();
    expect(texts('.member-name')).toEqual(['Asha', 'Ravi']);
  });

  it('shows an error, and can try again', async () => {
    backend.expectOne('/api/campaigns').flush('', { status: 500, statusText: 'Error' });
    await fixture.whenStable();
    expect(page.textContent).toContain('Could not load the campaigns');

    page.querySelector<HTMLButtonElement>('.error + button')!.click();
    fixture.detectChanges();
    backend.expectOne('/api/campaigns').flush([campaign]);
    await fixture.whenStable();
    expect(texts('.member-name')).toEqual(['Asha', 'Ravi']);
  });

  // The Approve or Reject button of one member
  function button(action: string, member: string) {
    return page.querySelector<HTMLButtonElement>(
      `button[aria-label="${action} the message to ${member}"]`,
    );
  }

  async function open(shown: Campaign) {
    backend.expectOne('/api/campaigns').flush([shown]);
    await fixture.whenStable();
  }

  it('approves a message, without loading the list again', async () => {
    await open(campaign);
    expect(button('Reject', 'Ravi')).toBeNull(); // already rejected
    button('Approve', 'Asha')!.click();
    fixture.detectChanges();
    expect(button('Approve', 'Ravi')!.disabled).toBe(true); // one at a time

    const saved = backend.expectOne('/api/campaigns/2/drafts/5');
    expect(saved.request.method).toBe('PATCH');
    expect(saved.request.body).toEqual({ decision: 'approved' });
    const [asha, ravi] = campaign.drafts;
    saved.flush({
      ...campaign,
      status: 'approved',
      drafts: [{ ...asha, status: 'approved', approved_by: 1 }, ravi],
    });
    await vi.waitFor(() => {
      fixture.detectChanges();
      expect(texts('.status')).toEqual(['To check', 'Approved', 'Rejected']); // Ravi is not approved
      expect(button('Reject', 'Asha')!.disabled).toBe(false); // the user can change their mind
    });
    expect(button('Approve', 'Asha')).toBeNull();
    backend.verify(); // no other request
  });

  it('says all approved, with a tick, only when every message is approved', async () => {
    const drafts = campaign.drafts.map((draft) => ({ ...draft, status: 'approved' as const }));
    await open({ ...campaign, status: 'approved', drafts });
    expect(texts('.all-approved')).toEqual(['All approved']);
    expect(texts('.tick')).toEqual(['check']); // the name of the tick icon
  });

  it('shows under the message why a decision was not saved', async () => {
    await open(campaign);
    button('Reject', 'Asha')!.click();
    const reason = 'This campaign was already sent';
    backend
      .expectOne('/api/campaigns/2/drafts/5')
      .flush({ detail: reason }, { status: 409, statusText: 'Error' });
    await vi.waitFor(() => {
      fixture.detectChanges();
      expect(texts('.draft-sub-container [role=alert]')).toEqual([reason]);
      expect(button('Reject', 'Asha')!.disabled).toBe(false);
    });
    expect(texts('.status')).toEqual(['To check', 'To check', 'Rejected']); // nothing changed
  });

  // The text box of the message being edited
  function textBox() {
    return page.querySelector('textarea');
  }

  // The Save or Cancel button under the text box
  function editButton(name: string) {
    const buttons = page.querySelectorAll<HTMLButtonElement>('.edit-sub-container button');
    return Array.from(buttons).find((each) => each.textContent!.trim() === name)!;
  }

  function type(text: string) {
    textBox()!.value = text;
    textBox()!.dispatchEvent(new Event('input'));
    fixture.detectChanges();
  }

  it('saves a changed text, which has to be approved again', async () => {
    const [asha, ravi] = campaign.drafts;
    const approved = { ...asha, status: 'approved' as const, approved_by: 1 };
    await open({ ...campaign, status: 'approved', drafts: [approved, ravi] });
    button('Edit', 'Asha')!.click();
    fixture.detectChanges();
    expect(textBox()!.value).toBe('Hi Asha');
    expect(button('Approve', 'Asha')).toBeNull(); // save or cancel first

    type('   ');
    expect(editButton('Save').disabled).toBe(true); // an empty message is not allowed
    type(' Hello Asha ');
    editButton('Save').click();
    await vi.waitFor(() => {
      const saved = backend.expectOne('/api/campaigns/2/drafts/5');
      expect(saved.request.body).toEqual({ message: 'Hello Asha' });
      saved.flush({ ...campaign, drafts: [{ ...asha, message: 'Hello Asha' }, ravi] });
    });
    await vi.waitFor(() => {
      fixture.detectChanges();
      expect(textBox()).toBeNull();
    });
    expect(texts('.message')).toEqual(['Hello Asha', 'Hi Ravi']);
    expect(texts('.status')).toEqual(['To check', 'To check', 'Rejected']);
  });

  it('keeps the text in the box when it could not be saved', async () => {
    await open(campaign);
    button('Edit', 'Asha')!.click();
    fixture.detectChanges();
    type('Hello Asha');
    editButton('Save').click();
    await vi.waitFor(() =>
      backend
        .expectOne('/api/campaigns/2/drafts/5')
        .flush('', { status: 500, statusText: 'Error' }),
    );
    await vi.waitFor(() => {
      fixture.detectChanges();
      expect(texts('.draft-sub-container [role=alert]')).toHaveLength(1);
    });
    expect(textBox()!.value).toBe('Hello Asha');
  });

  it('cancel closes the box and changes nothing', async () => {
    await open(campaign);
    button('Edit', 'Asha')!.click();
    fixture.detectChanges();
    type('Hello Asha');
    editButton('Cancel').click();
    fixture.detectChanges();
    expect(textBox()).toBeNull();
    expect(texts('.message')).toEqual(['Hi Asha', 'Hi Ravi']);
    backend.verify(); // no request
  });

  // Asha is approved and Ravi is rejected, so nothing is left to check
  const [asha, ravi] = campaign.drafts;
  const checked: Campaign = {
    ...campaign,
    status: 'approved',
    drafts: [{ ...asha, status: 'approved', approved_by: 1 }, ravi],
  };

  // Clicks a button under the last message
  function clickSent(name: string) {
    const buttons = page.querySelectorAll<HTMLButtonElement>('.sent-sub-container button');
    Array.from(buttons)
      .find((each) => each.textContent!.trim() === name)!
      .click();
    fixture.detectChanges();
  }

  it('cannot be marked as sent while a message is not checked', async () => {
    await open(campaign);
    expect(page.querySelector('.sent-sub-container')).toBeNull();
  });

  it('cannot be marked as sent while a message is edited', async () => {
    await open(checked);
    expect(page.querySelector('.sent-sub-container')).not.toBeNull();
    button('Edit', 'Asha')!.click();
    fixture.detectChanges();
    expect(page.querySelector('.sent-sub-container')).toBeNull();
  });

  it('asks first, then marks the campaign as sent', async () => {
    await open(checked);
    clickSent('Mark as sent');
    expect(texts('.sent-text')[0]).toContain('Did you send the approved message?');
    clickSent('Cancel');
    backend.expectNone('/api/campaigns/2/sent'); // cancel sends nothing

    clickSent('Mark as sent');
    clickSent('Yes, mark as sent');
    const saved = backend.expectOne('/api/campaigns/2/sent');
    expect(saved.request.method).toBe('POST');
    saved.flush({
      ...checked,
      status: 'sent',
      sent_at: '2026-12-27T10:00:00Z',
      drafts: [{ ...checked.drafts[0], status: 'sent' }, ravi],
    });
    await vi.waitFor(() => {
      fixture.detectChanges();
      expect(texts('.status')).toEqual(['Sent', 'Sent', 'Rejected']);
    });
    expect(texts('.sent-date')).toEqual(['Sent on 27 Dec 2026']);
    // Nothing can be changed now; the Run AI team button is not part of a campaign
    expect(page.querySelector('.card-container:not(app-run-team *) button')).toBeNull();
  });

  it('shows why the campaign was not marked as sent', async () => {
    await open(checked);
    clickSent('Mark as sent');
    clickSent('Yes, mark as sent');
    const reason = 'This campaign was already sent';
    backend
      .expectOne('/api/campaigns/2/sent')
      .flush({ detail: reason }, { status: 409, statusText: 'Error' });
    await vi.waitFor(() => {
      fixture.detectChanges();
      expect(texts('.sent-sub-container [role=alert]')).toEqual([reason]);
    });
  });

  it('has no buttons when the campaign was sent', async () => {
    await open({ ...campaign, status: 'sent' });
    expect(page.querySelector('.draft-sub-container button')).toBeNull();
    expect(texts('.campaign-sub-container .status')).toEqual(['Sent']);
  });
});
