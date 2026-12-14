import { Injectable, inject } from '@angular/core';
import { HttpClient } from '@angular/common/http';
import { Observable } from 'rxjs';
import { ChatMessage, ChatRequest, ChatResponse } from '../models/chat.model';

@Injectable({ providedIn: 'root' })
export class ChatService {
  private readonly http = inject(HttpClient);
  private readonly apiUrl = 'http://localhost:5000/api/chat';

  ask(message: string, history: ChatMessage[]): Observable<ChatResponse> {
    const body: ChatRequest = {
      message,
      history: history.map(({ role, content }) => ({ role, content })),
    };
    return this.http.post<ChatResponse>(this.apiUrl, body);
  }
}
