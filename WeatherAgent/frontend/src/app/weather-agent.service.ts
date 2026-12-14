import { Injectable } from '@angular/core';
import { HttpClient } from '@angular/common/http';
import { Observable } from 'rxjs';
import { environment } from '../environments/environment';

export interface ChatReply {
  reply: string;
  sessionId: string;
  mode: 'agent' | 'demo';
}

@Injectable({ providedIn: 'root' })
export class WeatherAgentService {
  private sessionId: string | null = null;

  constructor(private http: HttpClient) {}

  ask(message: string): Observable<ChatReply> {
    return this.http.post<ChatReply>(`${environment.apiUrl}/api/chat`, {
      message,
      sessionId: this.sessionId
    });
  }

  rememberSession(id: string): void {
    this.sessionId = id;
  }

  reset(): void {
    this.sessionId = null;
  }
}
