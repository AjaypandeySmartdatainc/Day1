import { Component, ElementRef, ViewChild } from '@angular/core';
import { CommonModule } from '@angular/common';
import { FormsModule } from '@angular/forms';
import { WeatherAgentService } from './weather-agent.service';

interface Message {
  from: 'user' | 'agent';
  text: string;
}

@Component({
  selector: 'app-root',
  standalone: true,
  imports: [CommonModule, FormsModule],
  templateUrl: './app.component.html',
  styleUrls: ['./app.component.css']
})
export class AppComponent {
  @ViewChild('chatBox') chatBox?: ElementRef<HTMLDivElement>;

  messages: Message[] = [
    { from: 'agent', text: 'Hi! Ask me about the weather in any city. 🌤️' }
  ];
  input = '';
  loading = false;
  mode = '';

  suggestions = ['Weather in Pune', 'Forecast for London', 'Do I need an umbrella in Mumbai tomorrow?'];

  constructor(private agent: WeatherAgentService) {}

  send(text: string = this.input): void {
    const message = text.trim();
    if (!message || this.loading) return;

    this.messages.push({ from: 'user', text: message });
    this.input = '';
    this.loading = true;
    this.scrollDown();

    this.agent.ask(message).subscribe({
      next: res => {
        this.agent.rememberSession(res.sessionId);
        this.mode = res.mode;
        this.messages.push({ from: 'agent', text: res.reply });
        this.loading = false;
        this.scrollDown();
      },
      error: err => {
        const detail = err?.error?.detail ?? err?.message ?? 'Unknown error';
        this.messages.push({ from: 'agent', text: `⚠️ Could not reach the agent: ${detail}` });
        this.loading = false;
        this.scrollDown();
      }
    });
  }

  newChat(): void {
    this.agent.reset();
    this.messages = [this.messages[0]];
  }

  private scrollDown(): void {
    setTimeout(() => {
      const el = this.chatBox?.nativeElement;
      if (el) el.scrollTop = el.scrollHeight;
    });
  }
}
