import { HttpClient } from '@angular/common/http';
import { Component, inject, input, linkedSignal, output, signal } from '@angular/core';
import {
  form,
  FormField,
  FormRoot,
  max,
  maxLength,
  min,
  pattern,
  required,
  validate,
} from '@angular/forms/signals';
import { MatButtonModule } from '@angular/material/button';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatInputModule } from '@angular/material/input';
import { firstValueFrom } from 'rxjs';
import { API_ENDPOINTS } from '../../../../shared/constants/api_endpoints.constant';
import { errorMessage } from '../../../../shared/helpers/http.helper';
import { NewPtPackage, PtPackage } from '../../../../shared/interfaces/pt_package.interface';

// An empty form
const EMPTY_PACKAGE: NewPtPackage = { name: '', sessions: null, price: null };

// Admin adds a PT (personal training) package, or changes one
@Component({
  imports: [FormField, FormRoot, MatButtonModule, MatFormFieldModule, MatInputModule],
  selector: 'app-pt-package-form',
  styleUrl: './pt_package_form.component.scss',
  templateUrl: './pt_package_form.component.html',
})
export class PtPackageForm {
  private http = inject(HttpClient);

  // The package to change; null adds a new one
  oldPackage = input<PtPackage | null>(null);

  saved = output<void>(); // tells the list to load again
  cancelled = output<void>(); // tells the list to close this form

  // What the admin types; starts with the old values
  packageData = linkedSignal<NewPtPackage>(() => {
    const oldPackage = this.oldPackage();
    if (!oldPackage) return EMPTY_PACKAGE;
    const { name, sessions, price } = oldPackage;
    return { name, sessions, price: Number(price) }; // "8000.00" becomes 8000
  });

  message = signal(''); // shown after a package was added
  error = signal(''); // why the package was not saved

  // Form rules and submit action
  packageForm = form(
    this.packageData,
    (field) => {
      required(field.name, { message: 'Enter the name' });
      pattern(field.name, /\S/, { message: 'Enter the name' }); // not only spaces
      maxLength(field.name, 100);

      required(field.sessions, { message: 'Enter the sessions' });
      min(field.sessions, 1, { message: 'At least 1 session' });
      max(field.sessions, 500, { message: 'At most 500 sessions' });

      required(field.price, { message: 'Enter the price' });
      min(field.price, 0, { message: 'At least ₹0' });
      max(field.price, 99999999, { message: 'The price is too big' });

      // Our own rule: no decimals, such as 1.5 sessions
      for (const box of [field.sessions, field.price]) {
        validate(box, ({ value }) =>
          Number.isInteger(value() ?? 0)
            ? undefined
            : { kind: 'whole', message: 'Use a whole number' },
        );
      }
    },
    { submission: { action: () => this.save() } },
  );

  private async save() {
    const newPackage = { ...this.packageData(), name: this.packageData().name.trim() };
    const oldPackage = this.oldPackage();
    this.message.set('');
    this.error.set('');
    try {
      const httpRequest = oldPackage
        ? this.http.patch<PtPackage>(API_ENDPOINTS.ptPackage(oldPackage.id), newPackage)
        : this.http.post<PtPackage>(API_ENDPOINTS.ptPackages, newPackage);
      const result = await firstValueFrom(httpRequest);
      if (!oldPackage) {
        this.message.set(`${result.name} was added.`);
        this.packageForm().reset(EMPTY_PACKAGE); // ready for the next one
      }
      this.saved.emit();
    } catch (error) {
      this.error.set(errorMessage(error, 'Could not save the package. Please try again.'));
    }
  }
}
