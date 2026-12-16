import { readFileSync } from "node:fs";
import { createRealtimeClient } from "@neon/realtime/client";

const { subscription, cookie, noticesUrl } = JSON.parse(readFileSync(0, "utf8"));
const client = createRealtimeClient({ url: subscription.url });
const watch = client.subscribe(subscription.query);
let stop;
try {
  await new Promise((resolve, reject) => {
    let posted = false;
    stop = setTimeout(() => reject(new Error("Timed out waiting for the Neon live update.")), 30000);
    watch.onStateChange(state => {
      if (state.status === "error") reject(new Error("Neon Realtime rejected the test subscription: " + state.error.code));
    });
    watch.onChange(async snapshot => {
      if (posted) {
        if (snapshot.data?.length) resolve();
        return;
      }
      if (!snapshot.data) return;
      posted = true;
      try {
        const response = await fetch(noticesUrl, {
          method: "POST",
          headers: { "Content-Type": "application/json", "X-School-Request": "1", Cookie: cookie },
          body: JSON.stringify({ title: "Realtime smoke", details: "Test notice", tag: "General", audience: "all" }),
        });
        if (!response.ok) reject(new Error("Flask notice write failed: HTTP " + response.status));
      } catch (error) {
        reject(error);
      }
    });
  });
  console.log("Flask + Neon Realtime: committed notice delivered over WebSocket");
} finally {
  clearTimeout(stop);
  client.close();
}
