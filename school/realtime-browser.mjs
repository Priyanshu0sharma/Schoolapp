import { createRealtimeClient } from "@neon/realtime/client";

export function watchNotifications(getSubscription, onChange) {
  let client;
  let subscription;
  let timer;
  let stopped = false;
  let currentUrl;
  let fingerprint;

  function close() {
    subscription?.unsubscribe();
    client?.close();
    subscription = client = currentUrl = fingerprint = undefined;
  }

  function schedule(delay) {
    clearTimeout(timer);
    if (!stopped) timer = setTimeout(connect, delay);
  }

  async function connect() {
    try {
      const next = await getSubscription();
      if (stopped) return;
      if (!next) {
        close();
        schedule(30000);
        return;
      }
      if (!subscription || currentUrl !== next.url || fingerprint !== next.query.queryFingerprint) {
        close();
        currentUrl = next.url;
        fingerprint = next.query.queryFingerprint;
        client = createRealtimeClient({ url: next.url });
        subscription = client.subscribe(next.query);
        subscription.onChange(onChange);
        subscription.onStateChange(state => {
          if (state.status === "error") {
            close();
            schedule(15000);
          }
        });
      } else {
        await subscription.renew(next.query);
      }
      schedule(Math.max(1000, next.query.expiresAt - Date.now() - 10000));
    } catch (error) {
      if (stopped) return;
      close();
      if (error.status !== 401 && error.status !== 403) schedule(15000);
    }
  }

  connect();
  return () => {
    stopped = true;
    clearTimeout(timer);
    close();
  };
}
