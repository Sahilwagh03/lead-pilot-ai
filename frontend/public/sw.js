/* LeadFlow AI PWA Service Worker — Web Push & Deep-Link Navigation */

self.addEventListener("install", (event) => {
  event.waitUntil(self.skipWaiting());
});

self.addEventListener("activate", (event) => {
  event.waitUntil(self.clients.claim());
});

self.addEventListener("push", (event) => {
  if (!event.data) return;

  let payload = {};
  try {
    payload = event.data.json();
  } catch {
    payload = { title: "LeadFlow AI", body: event.data.text() };
  }

  const title = payload.title || "LeadFlow AI";
  const actionUrl = payload.action_url || "/dashboard";
  const options = {
    body: payload.body || "",
    icon: "/leadflow-logo.svg",
    badge: "/leadflow-logo.svg",
    tag: payload.tag || "leadflow-notification",
    renotify: true,
    data: {
      url: actionUrl,
      notificationId: payload.id || null,
      type: payload.type || null,
    },
  };

  event.waitUntil(self.registration.showNotification(title, options));
});

self.addEventListener("notificationclick", (event) => {
  event.notification.close();
  const targetPath = event.notification?.data?.url || "/dashboard";
  const targetUrl = new URL(targetPath, self.location.origin).href;

  event.waitUntil(
    self.clients
      .matchAll({ type: "window", includeUncontrolled: true })
      .then((windowClients) => {
        for (const client of windowClients) {
          if (client.url.startsWith(self.location.origin) && "focus" in client) {
            client.focus();
            if ("navigate" in client) {
              return client.navigate(targetUrl);
            }
            return client;
          }
        }
        if (self.clients.openWindow) {
          return self.clients.openWindow(targetUrl);
        }
        return null;
      })
  );
});
