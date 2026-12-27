import { Component, computed, signal } from '@angular/core';
import { IFloatingFilterDisplayAngularComp } from 'ag-grid-angular';
import { TextFilterModel } from 'ag-grid-community';
import { ChoiceFilterParams } from '../../interfaces/choice_filter.interface';

// Dropdown under a heading; the free AG Grid has only text boxes
@Component({
  selector: 'app-choice-filter',
  styleUrl: './choice_filter.component.scss',
  templateUrl: './choice_filter.component.html',
})
export class ChoiceFilter implements IFloatingFilterDisplayAngularComp<
  unknown,
  unknown,
  TextFilterModel
> {
  params = signal<ChoiceFilterParams | null>(null);

  // Selected value; '' means any, 'none' means rows without a value
  picked = computed(() => {
    const model = this.params()?.model;
    if (!model) return '';
    return model.type === 'blank' ? 'none' : (model.filter ?? '');
  });

  // Values found in the table
  choices = computed(() => (this.params()?.values() ?? []).map((value) => value ?? 'none'));

  // AG Grid calls this once at the start
  agInit(params: ChoiceFilterParams) {
    this.params.set(params);
  }

  // AG Grid calls this when the filter changes
  refresh(params: ChoiceFilterParams) {
    this.params.set(params);
  }

  textOf(choice: string) {
    return this.params()?.textOf(choice === 'none' ? null : choice) ?? '';
  }

  // Tells AG Grid which rows to keep; null removes the filter
  pick(event: Event) {
    const choice = (event.target as HTMLSelectElement).value;
    let model: TextFilterModel | null = null;
    if (choice === 'none') model = { filterType: 'text', type: 'blank' };
    else if (choice !== '') model = { filterType: 'text', type: 'equals', filter: choice };
    this.params()?.onModelChange(model);
  }
}
