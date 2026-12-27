import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { UploadedFiles } from './uploaded_files.component';

const FILES_URL = '/api/uploads?kind=payments';

describe('UploadedFiles', () => {
  let fixture: ComponentFixture<UploadedFiles>;
  let page: HTMLElement;
  let backend: HttpTestingController; // pretend backend

  const file = {
    id: 7,
    kind: 'payments',
    branch_id: 2,
    branch_name: 'Velachery',
    file_name: 'payments.xlsx',
    row_count: 6,
    created_at: '2026-12-27T10:00:00Z',
  };

  beforeEach(async () => {
    TestBed.configureTestingModule({ providers: [provideHttpClientTesting()] });
    fixture = TestBed.createComponent(UploadedFiles);
    fixture.componentRef.setInput('kind', 'payments');
    page = fixture.nativeElement;
    backend = TestBed.inject(HttpTestingController);
    fixture.detectChanges(); // show the page
    backend.expectOne(FILES_URL).flush([file]);
    await fixture.whenStable();
  });

  function click(text: string) {
    const buttons = Array.from(page.querySelectorAll('button'));
    buttons.find((button) => button.textContent!.includes(text))!.click();
    fixture.detectChanges();
  }

  it('shows the saved files', () => {
    const cells = Array.from(page.querySelectorAll('tbody .cell'), (cell) =>
      cell.textContent!.trim(),
    );
    expect(cells[0]).toBe('payments.xlsx');
    expect(cells[1]).toBe('Velachery');
    expect(cells[3]).toBe('6');
  });

  it('asks first, and Cancel deletes nothing', () => {
    click('delete'); // the bin icon
    expect(page.textContent).toContain('undo the end dates');
    click('Cancel');
    expect(page.textContent).not.toContain('undo the end dates');
    backend.expectNone('/api/uploads/7');
  });

  it('deletes the file and loads the list again', async () => {
    const deleted = vi.fn();
    fixture.componentInstance.deleted.subscribe(deleted);
    click('delete'); // the bin icon
    click('Yes, delete');
    const request = backend.expectOne('/api/uploads/7');
    expect(request.request.method).toBe('DELETE');
    request.flush(null);
    await vi.waitFor(() => {
      fixture.detectChanges();
      backend.expectOne(FILES_URL).flush([]);
    });
    await fixture.whenStable();
    expect(deleted).toHaveBeenCalledOnce();
    expect(page.textContent).toContain('payments.xlsx and its payments were deleted');
    expect(page.textContent).toContain('No files yet');
  });

  it('shows why a file was not deleted', async () => {
    click('delete'); // the bin icon
    click('Yes, delete');
    const detail = 'Delete the payments file first: paid.xlsx';
    backend.expectOne('/api/uploads/7').flush({ detail }, { status: 409, statusText: 'Error' });
    await vi.waitFor(() => {
      fixture.detectChanges();
      expect(page.querySelector('[role=alert]')!.textContent).toBe(detail);
    });
  });
});
