import { HttpEventType } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { ChatReply } from '../../shared/interfaces/chat.interface';
import { AiAssistant } from './ai_assistant.component';

const CHAT_URL = '/api/chat/stream';

describe('AiAssistant', () => {
  let fixture: ComponentFixture<AiAssistant>;
  let page: HTMLElement;
  let box: HTMLInputElement;
  let sendButton: HTMLButtonElement;
  let backend: HttpTestingController; // pretend backend, so no AI is called

  const reply: ChatReply = {
    path: 'rules',
    answer: 'Yes, for 30 days.',
    sources: [],
    campaign_id: null,
    steps: ['Checked your message', 'Searched the gym rules'],
  };

  // The lines the backend sends: every step, then the answer
  function linesOf(answer: ChatReply) {
    const steps = answer.steps.map((step) => ({ type: 'step', step }));
    return toText([...steps, { type: 'reply', reply: answer }]);
  }

  function toText(lines: object[]) {
    return lines.map((line) => JSON.stringify(line) + '\n').join('');
  }

  beforeEach(() => {
    TestBed.configureTestingModule({ providers: [provideHttpClientTesting()] });
    fixture = TestBed.createComponent(AiAssistant);
    page = fixture.nativeElement;
    backend = TestBed.inject(HttpTestingController);
    fixture.detectChanges(); // show the page
    box = page.querySelector('input')!;
    sendButton = page.querySelector('button[type=submit]')!;
  });

  function type(text: string) {
    box.value = text;
    box.dispatchEvent(new Event('input'));
    fixture.detectChanges();
  }

  function ask(text: string) {
    type(text);
    sendButton.click();
    fixture.detectChanges();
  }

  function shownMessages() {
    return Array.from(page.querySelectorAll('.message')).map((message) => message.textContent);
  }

  it('cannot send an empty question', () => {
    expect(sendButton.disabled).toBe(true);
    type('   ');
    expect(sendButton.disabled).toBe(true);
    type('Hello');
    expect(sendButton.disabled).toBe(false);
    expect(box.maxLength).toBe(500);
  });

  it('asks an example question with one click', () => {
    const examples = page.querySelectorAll<HTMLButtonElement>('.examples-sub-container button');
    expect(examples.length).toBe(4);
    examples[0].click();
    fixture.detectChanges();
    const question = 'Can I freeze my membership while I travel?';
    expect(backend.expectOne(CHAT_URL).request.body).toEqual({ message: question });
    expect(shownMessages()).toEqual([question]);
    expect(page.querySelector('.examples-sub-container')).toBeNull(); // the chat has started
  });

  it('shows the question at once, then the answer', async () => {
    ask(' Can I freeze my plan? ');
    const request = backend.expectOne(CHAT_URL);
    expect(request.request.body).toEqual({ message: 'Can I freeze my plan?' });
    expect(shownMessages()).toEqual(['Can I freeze my plan?']);
    expect(page.textContent).toContain('Thinking...');
    expect(box.value).toBe('');
    expect(box.readOnly).toBe(true);

    request.flush(linesOf(reply));
    await vi.waitFor(() =>
      expect(shownMessages()).toEqual(['Can I freeze my plan?', 'Yes, for 30 days.']),
    );
    await fixture.whenStable();
    expect(page.textContent).not.toContain('Thinking...');
    expect(box.readOnly).toBe(false);
  });

  it('shows the gym rules behind the answer', async () => {
    ask('Can I freeze my plan?');
    const sources = [
      { rule: '4.2', section: 'Freezing a membership', page: 3, text: 'Up to 30 days a year.' },
      { rule: '', section: '', page: 5, text: 'Ask at the front desk.' }, // a PDF without numbers
    ];
    backend.expectOne(CHAT_URL).flush(linesOf({ ...reply, sources }));
    await vi.waitFor(() => expect(page.querySelectorAll('.source').length).toBe(2));

    const names = Array.from(page.querySelectorAll('.source-name')).map((name) =>
      name.textContent!.replace(/\s+/g, ' ').trim(),
    );
    expect(names).toEqual(['Rule 4.2 · Freezing a membership · page 3', 'page 5']);
    expect(page.querySelector('.source-text')!.textContent).toBe('Up to 30 days a year.');
  });

  it('shows no rules part when the answer has no rules', async () => {
    ask('How many members do I have?');
    backend.expectOne(CHAT_URL).flush(linesOf({ ...reply, path: 'data', answer: '120 members.' }));
    await vi.waitFor(() => expect(shownMessages().length).toBe(2));
    expect(page.querySelector('.sources-sub-container')).toBeNull();
  });

  it('lists what the assistant did, closed until clicked', async () => {
    ask('Can I freeze my plan?');
    expect(page.querySelector('.steps-sub-container')).toBeNull(); // no steps under the question
    backend.expectOne(CHAT_URL).flush(linesOf(reply));
    await vi.waitFor(() => expect(page.querySelector('.steps-sub-container')).not.toBeNull());

    const list = page.querySelector<HTMLDetailsElement>('.steps-sub-container')!;
    expect(list.open).toBe(false);
    const steps = Array.from(list.querySelectorAll('.step')).map((step) => step.textContent);
    expect(steps).toEqual(reply.steps);
  });

  it('shows each step while waiting', async () => {
    ask('Can I freeze my plan?');
    const request = backend.expectOne(CHAT_URL);
    const liveSteps = () =>
      Array.from(page.querySelectorAll('.live-step')).map((step) => step.textContent);
    const receive = (partialText: string) => {
      request.event({ type: HttpEventType.DownloadProgress, loaded: 1, partialText });
      fixture.detectChanges();
    };
    const text = linesOf(reply);
    const firstLine = text.indexOf('\n') + 1;

    receive(text.slice(0, firstLine));
    expect(liveSteps()).toEqual(['✓ Checked your message']);
    receive(text.slice(0, firstLine + 10)); // half of the next line: wait for the rest
    expect(liveSteps()).toEqual(['✓ Checked your message']);
    expect(page.textContent).toContain('Thinking...');

    request.flush(text);
    await vi.waitFor(() => expect(shownMessages().length).toBe(2));
    await fixture.whenStable();
    expect(liveSteps()).toEqual([]); // now they are in the closed list
  });

  it('shows the reason when a later step fails', async () => {
    ask('Can I freeze my plan?');
    const step = { type: 'step', step: 'Checked your message' };
    const error = { type: 'error', detail: 'The AI could not answer' };
    backend.expectOne(CHAT_URL).flush(toText([step, error]));
    await vi.waitFor(() =>
      expect(page.querySelector('[role=alert]')!.textContent).toBe('The AI could not answer'),
    );
    await fixture.whenStable();
    expect(box.value).toBe('Can I freeze my plan?');
    expect(page.querySelector('.live-step')).toBeNull();
  });

  it('puts the question back in the box when it fails', async () => {
    ask('Can I freeze my plan?');
    const error = { status: 503, statusText: 'Error' };
    backend.expectOne(CHAT_URL).flush('{"detail": "The AI is not set up yet"}', error);
    await vi.waitFor(() =>
      expect(page.querySelector('[role=alert]')!.textContent).toContain('not set up yet'),
    );
    await fixture.whenStable();
    expect(shownMessages()).toEqual([]);
    expect(box.value).toBe('Can I freeze my plan?');

    sendButton.click();
    fixture.detectChanges();
    backend.expectOne(CHAT_URL); // sent again
    expect(page.querySelector('[role=alert]')).toBeNull();
  });
});
