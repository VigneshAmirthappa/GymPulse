import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { Auth } from '../../../shared/services/auth.service';
import { MemberUpload } from './member_upload.component';

const CHECK_URL = '/api/members/import/preview';

describe('MemberUpload', () => {
  let fixture: ComponentFixture<MemberUpload>;
  let page: HTMLElement;
  let backend: HttpTestingController; // pretend backend

  const result = {
    branch_id: 2,
    file_name: 'members.xlsx',
    total_rows: 2,
    good_count: 1,
    bad_count: 1,
    ignored_columns: ['Shoe size'],
    good_rows: [
      {
        row: 2,
        full_name: 'Asha',
        phone: null,
        email: null,
        join_date: '2026-12-01',
        expiry_date: '2027-03-01',
        plan: 'Quarterly',
        last_visit_date: null,
      },
    ],
    bad_rows: [{ row: 3, problems: ['Full name is empty', 'Join date is empty'] }],
  };

  function openAs(role: 'admin' | 'manager') {
    TestBed.configureTestingModule({ providers: [provideHttpClientTesting()] });
    const branch_id = role === 'admin' ? null : 2;
    TestBed.inject(Auth).user.set({ access_token: 'token', role, branch_id });
    fixture = TestBed.createComponent(MemberUpload);
    page = fixture.nativeElement;
    backend = TestBed.inject(HttpTestingController);
    fixture.detectChanges(); // show the page
  }

  // Tests cannot open the file window, so put the file in the box
  function choose(name: string) {
    const input = page.querySelector<HTMLInputElement>('input[type=file]')!;
    const files = [new File(['some text'], name)];
    Object.defineProperty(input, 'files', { value: files, configurable: true });
    input.dispatchEvent(new Event('change'));
    fixture.detectChanges();
  }

  it('sends the file to be checked', () => {
    openAs('manager');
    backend.expectNone(CHECK_URL); // no file yet
    choose('members.xlsx');
    const { request } = backend.expectOne(CHECK_URL);
    expect(request.method).toBe('POST');
    expect(request.body.get('file').name).toBe('members.xlsx');
    expect(request.body.get('branch_id')).toBe('2');
  });

  it('shows the good and bad rows', async () => {
    openAs('manager');
    choose('members.xlsx');
    backend.expectOne(CHECK_URL).flush(result);
    await fixture.whenStable();
    expect(page.textContent).toContain('1 of 2 rows are ready to save');
    expect(page.textContent).toContain('Full name is empty. Join date is empty');
    expect(page.textContent).toContain('Columns not used: Shoe size');
    expect(page.textContent).toContain('1 Mar 2027');
  });

  it('shows what is wrong with the file, then checks the next file', async () => {
    openAs('manager');
    choose('notes.txt');
    backend
      .expectOne(CHECK_URL)
      .flush({ detail: 'Only .xlsx files' }, { status: 415, statusText: 'Error' });
    await fixture.whenStable();
    expect(page.querySelector('[role=alert]')!.textContent).toContain('Only .xlsx files');

    choose('members.xlsx');
    backend.expectOne(CHECK_URL).flush(result);
    await fixture.whenStable();
    expect(page.querySelector('[role=alert]')).toBeNull();
  });

  it('asks the admin to pick a branch first', async () => {
    openAs('admin');
    backend.expectOne('/api/branches').flush([{ id: 5, name: 'Velachery' }]);
    await fixture.whenStable();
    const button = page.querySelector<HTMLButtonElement>('.choices button')!;
    expect(page.textContent).toContain('Pick a branch first');
    expect(button.disabled).toBe(true);

    fixture.componentInstance.branchId.set(5);
    await fixture.whenStable();
    expect(button.disabled).toBe(false);
    choose('members.xlsx');
    expect(backend.expectOne(CHECK_URL).request.body.get('branch_id')).toBe('5');
  });
});
