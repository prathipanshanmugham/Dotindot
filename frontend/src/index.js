import React from "react";
import ReactDOM from "react-dom/client";
import "@/index.css";
import App from "@/App";
import ErrorBoundary from "@/components/ErrorBoundary";

// v4.0 installable app: Android offers "Install" through this event, which can fire before the app has drawn
window.addEventListener("beforeinstallprompt", (e) => {
  e.preventDefault();
  window.__dotInstall = e;
  window.dispatchEvent(new Event("dot-install-ready"));
});
// a tiny service worker: only an offline page is kept on the phone; everything else always comes from the network
if ("serviceWorker" in navigator && process.env.NODE_ENV === "production") {
  window.addEventListener("load", () => {
    navigator.serviceWorker.register(`${process.env.PUBLIC_URL}/sw.js`, { scope: `${process.env.PUBLIC_URL}/` }).catch(() => {});
  });
}

const root = ReactDOM.createRoot(document.getElementById("root"));
root.render(
  <React.StrictMode>
    <ErrorBoundary full>
      <App />
    </ErrorBoundary>
  </React.StrictMode>,
);
