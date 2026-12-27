import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { RulesUpload } from './rules_upload.component';

const UPLOAD_URL = '/api/rules/upload';
const RULES_URL = '/api/rules';

describe('RulesUpload', () => {
  let fixture: ComponentFixture<RulesUpload>;
  let page: HTMLElement;
  let backend: HttpTestingController; // pretend backend

  beforeEach(() => {
    TestBed.configureTestingModule({ providers: [provideHttpClientTesting()] });
    fixture = TestBed.createComponent(RulesUpload);
    page = fixture.nativeElement;
    backend = TestBed.inject(HttpTestingController);
    fixture.detectChanges(); // show the page
    backend.expectOne(RULES_URL).flush(null); // no rules yet
  });

  // Tests cannot open the file window, so put the file in the box
  function choose(name: string) {
    const input = page.querySelector<HTMLInputElement>('input[type=file]')!;
    const files = [new File(['some text'], name)];
    Object.defineProperty(input, 'files', { value: files, configurable: true });
    input.dispatchEvent(new Event('change'));
    fixture.detectChanges();
  }

  function button(text: string) {
    const buttons = Array.from(page.querySelectorAll('button'));
    return buttons.find((item) => item.textContent!.includes(text));
  }

  it('sends the PDF only after the button is clicked', () => {
    expect(button('Replace the rules')).toBeUndefined(); // no file yet
    choose('rules.pdf');
    expect(page.textContent).toContain('rules.pdf');
    backend.expectNone(UPLOAD_URL);

    button('Replace the rules')!.click();
    const { request } = backend.expectOne(UPLOAD_URL);
    expect(request.method).toBe('POST');
    expect(request.body.get('file').name).toBe('rules.pdf');
    fixture.detectChanges();
    expect(button('Uploading...')!.disabled).toBe(true); // cannot send it twice
    expect(button('Choose a PDF')!.disabled).toBe(true);
  });

  it('shows the sections it found, until the next file', async () => {
    choose('rules.pdf');
    button('Replace the rules')!.click();
    const sections = ['1. Opening hours', '2. Freezing a membership'];
    backend.expectOne(UPLOAD_URL).flush({ chunks: 3, sections });
    await vi.waitFor(() => {
      fixture.detectChanges();
      expect(page.textContent).toContain('Sections found: 2');
    });
    const items = Array.from(page.querySelectorAll('li'), (item) => item.textContent);
    expect(items).toEqual(sections);
    expect(button('Replace the rules')).toBeUndefined(); // the file is gone

    choose('new.pdf');
    expect(page.querySelector('li')).toBeNull();
  });

  it.each([
    [{ detail: 'No text found in this PDF.' }, 'No text found in this PDF.'],
    ['', 'Could not upload the rules. Please try again.'],
  ])('shows why it failed, and keeps the file', async (reply, message) => {
    choose('scan.pdf');
    button('Replace the rules')!.click();
    backend.expectOne(UPLOAD_URL).flush(reply, { status: 422, statusText: 'Error' });
    await vi.waitFor(() => {
      fixture.detectChanges();
      expect(page.querySelector('[role=alert]')!.textContent).toBe(message);
    });
    button('Replace the rules')!.click();
    backend.expectOne(UPLOAD_URL); // sent again
  });

  it('shows the saved PDF, and deletes it after a second click', async () => {
    const saved = { file_name: 'rules.pdf', uploaded_at: '2026-12-27T10:00:00Z' };
    await fixture.whenStable();
    expect(page.textContent).toContain('No rules saved yet');
    fixture.componentInstance.savedFile.reload();
    fixture.detectChanges();
    backend.expectOne(RULES_URL).flush(saved);
    await fixture.whenStable();
    expect(page.textContent).toContain('rules.pdf');

    button('delete')!.click(); // the bin icon
    fixture.detectChanges();
    backend.expectNone(RULES_URL); // only asks
    button('Yes, delete')!.click();
    const { request } = backend.expectOne(RULES_URL);
    expect(request.method).toBe('DELETE');
    fixture.detectChanges();
    expect(button('Deleting...')!.disabled).toBe(true);
  });
});
