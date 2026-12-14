import { Component, ElementRef, computed, effect, inject, signal, viewChild } from '@angular/core';
import { DatePipe } from '@angular/common';
import { FormsModule } from '@angular/forms';
import { HttpErrorResponse } from '@angular/common/http';
import { ChatService } from '../../services/chat.service';
import { Conversation, UiMessage } from '../../models/chat.model';
import { MarkdownPipe } from '../../pipes/markdown.pipe';

const USER_NAME = 'Himanshu';
const STORAGE_CHATS = 'askai.conversations';
const STORAGE_THEME = 'askai.theme';

type Panel = 'none' | 'settings' | 'about';

@Component({
  selector: 'app-chat',
  imports: [FormsModule, DatePipe, MarkdownPipe],
  templateUrl: './chat.component.html',
  styleUrl: './chat.component.scss',
  host: { '[class.dark]': 'darkMode()' },
})
export class ChatComponent {
  private readonly chatService = inject(ChatService);
  private readonly messageList = viewChild<ElementRef<HTMLElement>>('messageList');
  private readonly input = viewChild<ElementRef<HTMLTextAreaElement>>('input');

  readonly userName = USER_NAME;
  readonly userInitial = USER_NAME.charAt(0).toUpperCase();

  readonly conversations = signal<Conversation[]>(loadConversations());
  readonly activeId = signal<string | null>(null);
  readonly messages = signal<UiMessage[]>([]);
  readonly loading = signal(false);
  readonly error = signal<string | null>(null);
  readonly darkMode = signal(localStorage.getItem(STORAGE_THEME) === 'dark');
  readonly showHistory = signal(false);
  readonly panel = signal<Panel>('none');
  readonly copiedIndex = signal<number | null>(null);
  readonly sidebarOpen = signal(false);

  readonly sortedConversations = computed(() =>
    [...this.conversations()].sort((a, b) => b.updatedAt - a.updatedAt),
  );

  readonly suggestions = [
    'What is .NET?',
    'Give me 3 beginner tips for .NET',
    'Explain dependency injection simply',
    'Write a C# hello world',
  ];

  readonly draft = signal('');

  constructor() {
    effect(() => localStorage.setItem(STORAGE_THEME, this.darkMode() ? 'dark' : 'light'));
    effect(() => localStorage.setItem(STORAGE_CHATS, JSON.stringify(this.conversations())));
  }

  send(text = this.draft()): void {
    text = text.trim();
    if (!text || this.loading()) {
      return;
    }
    const history = this.messages();
    this.messages.set([...history, { role: 'user', content: text, timestamp: Date.now() }]);
    this.draft.set('');
    this.resizeInput();
    this.ask(text, history);
  }

  regenerate(index: number): void {
    if (this.loading()) {
      return;
    }
    const all = this.messages();
    const userIndex = index - 1;
    const userMsg = all[userIndex];
    if (!userMsg || userMsg.role !== 'user') {
      return;
    }
    this.messages.set(all.slice(0, index));
    this.ask(userMsg.content, all.slice(0, userIndex));
  }

  private ask(text: string, history: UiMessage[]): void {
    this.error.set(null);
    this.loading.set(true);
    this.persist();
    this.scrollToBottom();

    this.chatService.ask(text, history).subscribe({
      next: (res) => {
        this.messages.update((m) => [...m, { role: 'assistant', content: res.reply, timestamp: Date.now() }]);
        this.loading.set(false);
        this.persist();
        this.scrollToBottom();
      },
      error: (err: HttpErrorResponse) => {
        this.error.set(err.error?.error ?? 'Could not reach the AskAI API. Is it running?');
        this.loading.set(false);
      },
    });
  }

  setFeedback(index: number, value: 'up' | 'down'): void {
    this.messages.update((m) =>
      m.map((msg, i) => (i === index ? { ...msg, feedback: msg.feedback === value ? undefined : value } : msg)),
    );
    this.persist();
  }

  async copy(index: number): Promise<void> {
    try {
      await navigator.clipboard.writeText(this.messages()[index].content);
      this.copiedIndex.set(index);
      setTimeout(() => this.copiedIndex() === index && this.copiedIndex.set(null), 1500);
    } catch {
      this.error.set('Could not copy to the clipboard.');
    }
  }

  onKeydown(event: KeyboardEvent): void {
    if (event.key === 'Enter' && !event.shiftKey) {
      event.preventDefault();
      this.send();
    }
  }

  resizeInput(): void {
    setTimeout(() => {
      const el = this.input()?.nativeElement;
      if (el) {
        el.style.height = 'auto';
        el.style.height = Math.min(el.scrollHeight, 160) + 'px';
      }
    });
  }

  attach(event: Event): void {
    const file = (event.target as HTMLInputElement).files?.[0];
    (event.target as HTMLInputElement).value = '';
    if (!file) {
      return;
    }
    if (file.size > 100_000) {
      this.error.set('Please attach a text file under 100 KB.');
      return;
    }
    file.text().then((content) => {
      this.draft.update((d) => `${d ? d + '\n\n' : ''}File: ${file.name}\n\`\`\`\n${content}\n\`\`\``);
      this.resizeInput();
      this.input()?.nativeElement.focus();
    });
  }

  newChat(): void {
    if (this.loading()) {
      return;
    }
    this.activeId.set(null);
    this.messages.set([]);
    this.error.set(null);
    this.draft.set('');
    this.sidebarOpen.set(false);
    this.input()?.nativeElement.focus();
  }

  openConversation(c: Conversation): void {
    if (this.loading()) {
      return;
    }
    this.activeId.set(c.id);
    this.messages.set(c.messages);
    this.error.set(null);
    this.sidebarOpen.set(false);
    this.scrollToBottom();
  }

  deleteConversation(c: Conversation, event: Event): void {
    event.stopPropagation();
    this.conversations.update((list) => list.filter((x) => x.id !== c.id));
    if (this.activeId() === c.id) {
      this.newChat();
    }
  }

  clearHistory(): void {
    this.conversations.set([]);
    this.newChat();
    this.panel.set('none');
  }

  private persist(): void {
    const messages = this.messages();
    if (!messages.length) {
      return;
    }
    let id = this.activeId();
    if (!id) {
      id = crypto.randomUUID();
      this.activeId.set(id);
    }
    const first = messages.find((m) => m.role === 'user')?.content ?? 'New chat';
    const convo: Conversation = {
      id,
      title: first.length > 40 ? first.slice(0, 40) + '…' : first,
      updatedAt: Date.now(),
      messages,
    };
    this.conversations.update((list) => [convo, ...list.filter((x) => x.id !== id)]);
  }

  private scrollToBottom(): void {
    setTimeout(() => {
      const el = this.messageList()?.nativeElement;
      if (el) {
        el.scrollTo({ top: el.scrollHeight, behavior: 'smooth' });
      }
    });
  }
}

function loadConversations(): Conversation[] {
  try {
    const parsed = JSON.parse(localStorage.getItem(STORAGE_CHATS) ?? '[]');
    return Array.isArray(parsed) ? parsed : [];
  } catch {
    return [];
  }
}
