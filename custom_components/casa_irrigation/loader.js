// Re-read the installed UI once per browser session reload.
await import("./panel.js?ui=" + Date.now());
