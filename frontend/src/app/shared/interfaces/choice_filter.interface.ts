import { Signal } from '@angular/core';
import { FloatingFilterDisplayParams, TextFilterModel } from 'ag-grid-community';

// What each column tells the dropdown
export interface ChoiceFilterSettings {
  label: string; // read aloud by screen readers
  anyText: string; // first choice, which removes the filter
  values: Signal<(string | null)[]>; // every different value in the column
  textOf: (value: string | null) => string; // how a value is shown
}

// What AG Grid gives us, plus our own settings
export type ChoiceFilterParams = FloatingFilterDisplayParams<unknown, unknown, TextFilterModel> &
  ChoiceFilterSettings;
