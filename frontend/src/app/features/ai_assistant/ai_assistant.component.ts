import { HttpClient, HttpErrorResponse, HttpEventType } from '@angular/common/http';
import { Component, inject, signal } from '@angular/core';
import { form, FormField, FormRoot, maxLength, readonly } from '@angular/forms/signals';
import { MatButtonModule } from '@angular/material/button';
import { MatCardModule } from '@angular/material/card';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatInputModule } from '@angular/material/input';
import { lastValueFrom, tap } from 'rxjs';
import { API_ENDPOINTS } from '../../shared/constants/api_endpoints.constant';
import { errorMessage, readChatLines } from '../../shared/helpers/http.helper';
import { ChatLine, ChatMessage, ChatReply } from '../../shared/interfaces/chat.interface';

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
  liveSteps = signal<string[]>([]); // what the assistant did so far, while waiting
  error = signal('');

  // Shown before the first question; a click asks it
  examples = [
    'Can I freeze my membership while I travel?',
    'How many active members do we have?',
    'Which members are likely to leave?',
    'What revenue do you expect next quarter?',
  ];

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

  askExample(text: string) {
    this.question.set({ message: text });
    this.send();
  }

  private async send() {
    const text = this.question().message.trim();
    this.addMessage({ from: 'user', text });
    this.question.set({ message: '' });
    this.error.set('');
    this.liveSteps.set([]);
    this.waiting.set(true);
    try {
      const reply = await this.askAssistant(text);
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

  // Shows each step as it arrives, and returns the answer at the end
  private async askAssistant(message: string): Promise<ChatReply> {
    let lines: ChatLine[] = [];
    const httpRequest = this.http.post(
      API_ENDPOINTS.chatStream,
      { message },
      { observe: 'events', reportProgress: true, responseType: 'text' }, // tell us about each new part
    );
    await lastValueFrom(
      httpRequest.pipe(
        tap((event) => {
          // A new part arrived: partialText is all the text so far
          if (event.type === HttpEventType.DownloadProgress) {
            lines = readChatLines(event.partialText ?? '');
          }
          // Everything arrived
          if (event.type === HttpEventType.Response) lines = readChatLines(event.body ?? '');
          this.liveSteps.set(lines.filter((line) => line.type === 'step').map((line) => line.step));
        }),
      ),
    );

    const last = lines.at(-1);
    if (last?.type === 'reply') return last.reply;
    throw new HttpErrorResponse({ error: last }); // an error line has the reason in detail
  }

  // A new message list each time added on top of old messages
  private addMessage(message: ChatMessage) {
    this.messages.update((messages) => [...messages, message]);
  }
}
