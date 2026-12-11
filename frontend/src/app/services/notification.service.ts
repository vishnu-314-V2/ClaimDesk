import { Injectable, NgZone, inject, signal } from '@angular/core';

@Injectable({
  providedIn: 'root'
})
export class NotificationService {
  private readonly zone = inject(NgZone);

  private abortController: AbortController | null = null;
  private connectionId = 0;

  readonly notifications = signal<string[]>([]);
  readonly unreadCount = signal(0);
  readonly connected = signal(false);

  connect(token: string): void {
    this.disconnect();

    if (!token) {
      return;
    }

    const currentConnection = ++this.connectionId;

    void this.startStream(token, currentConnection);
  }

  private async startStream(
    token: string,
    connectionId: number
  ): Promise<void> {
    while (connectionId === this.connectionId) {
      const controller = new AbortController();

      this.abortController = controller;

      try {
        const response = await fetch('/notifications/stream', {
          method: 'GET',
          headers: {
            Authorization: `Bearer ${token}`,
            Accept: 'text/event-stream'
          },
          signal: controller.signal
        });

        if (!response.ok) {
          throw new Error(`SSE error: ${response.status}`);
        }

        if (!response.body) {
          throw new Error('SSE response body is unavailable.');
        }

        this.zone.run(() => {
          this.connected.set(true);
        });

        const reader = response.body.getReader();
        const decoder = new TextDecoder();

        let buffer = '';

        while (connectionId === this.connectionId) {
          const { value, done } = await reader.read();

          if (done) {
            break;
          }

          buffer += decoder.decode(value, {
            stream: true
          });

          buffer = buffer.replace(/\r\n/g, '\n');

          const events = buffer.split('\n\n');

          buffer = events.pop() ?? '';

          for (const event of events) {
            const message = event
              .split('\n')
              .filter(line => line.startsWith('data:'))
              .map(line => line.slice(5).trimStart())
              .join('\n');

            if (message) {
              this.zone.run(() => {
                this.notifications.update(items => [
                  message,
                  ...items
                ]);

                this.unreadCount.update(count => count + 1);
              });
            }
          }
        }

        await reader.cancel().catch(() => undefined);

      } catch (error) {
        if (controller.signal.aborted) {
          break;
        }

        console.error('Notification connection failed:', error);

      } finally {
        if (connectionId === this.connectionId) {
          this.zone.run(() => {
            this.connected.set(false);
          });
        }
      }

      if (connectionId !== this.connectionId) {
        break;
      }

      // Reconnect after three seconds.
      await new Promise(resolve => setTimeout(resolve, 3000));
    }
  }

  markAllRead(): void {
    this.unreadCount.set(0);
  }

  clearNotifications(): void {
    this.notifications.set([]);
    this.unreadCount.set(0);
  }

  disconnect(): void {
    this.connectionId++;

    this.abortController?.abort();
    this.abortController = null;

    this.connected.set(false);
    this.clearNotifications();
  }
}