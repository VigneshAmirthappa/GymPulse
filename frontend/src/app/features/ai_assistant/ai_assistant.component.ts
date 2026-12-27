import { HttpClient } from '@angular/common/http';
import { Component, inject, signal } from '@angular/core';
import { form, FormField, FormRoot, maxLength, readonly } from '@angular/forms/signals';
import { MatButtonModule } from '@angular/material/button';
import { MatCardModule } from '@angular/material/card';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatInputModule } from '@angular/material/input';
import { firstValueFrom } from 'rxjs';
import { API_ENDPOINTS } from '../../shared/constants/api_endpoints.constant';
import { errorMessage } from '../../shared/helpers/error_message.helper';
import { ChatMessage } from '../../shared/interfaces/chat_message.interface';
import { ChatReply } from '../../shared/interfaces/chat_reply.interface';

// Chat with the AI assistant
@Component({
  imports: [
    FormField,
    FormRoot,
    MatButtonModule,
    MatCardModule,
    MatFormFieldModule,
    MatInputModule,
  ],
  selector: 'app-ai-assistant',
  styleUrl: './ai_assistant.component.scss',
  templateUrl: './ai_assistant.component.html',
})
export class AiAssistant {
  private http = inject(HttpClient);

  messages = signal<ChatMessage[]>([]); // the conversation, oldest first
  waiting = signal(false); // true until the answer arrives
  error = signal('');

  // What the user types
  question = signal({ message: '' });

  // Form rules and submit action
  chatForm = form(
    this.question,
    (field) => {
      maxLength(field.message, 500); // the backend stops longer messages
      readonly(field.message, { when: () => this.waiting() }); // one question at a time
    },
    { submission: { action: () => this.send() } },
  );

  private async send() {
    const text = this.question().message.trim();
    this.addMessage({ from: 'user', text });
    this.question.set({ message: '' });
    this.error.set('');
    this.waiting.set(true);
    try {
      const request = this.http.post<ChatReply>(API_ENDPOINTS.chat, { message: text });
      const reply = await firstValueFrom(request);
      this.addMessage({
        from: 'assistant',
        text: reply.answer,
        sources: reply.sources,
        steps: reply.steps,
      });
    } catch (error) {
      this.error.set(errorMessage(error, 'Could not get an answer. Please try again.'));
      this.messages.update((messages) => messages.slice(0, -1)); // take the question back
      this.question.set({ message: text }); // into the box, to send it again
    } finally {
      this.waiting.set(false);
    }
  }

  // A new message list each time added on top of old messages
  private addMessage(message: ChatMessage) {
    this.messages.update((messages) => [...messages, message]);
  }
}
