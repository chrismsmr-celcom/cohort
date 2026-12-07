import React from "react";
import ReactDOM from "react-dom/client";
import "@fontsource-variable/manrope";
import "@fontsource/roboto/400.css";
import "@fontsource/roboto/500.css";
import App from "./App";
import LandingPage from "./LandingPage";
import ErrorBoundary from "./ErrorBoundary";
import InfoPage from "./InfoPage";
import DocsPage from "./DocsPage";

try {
  const saved = localStorage.getItem("cohort-theme");
  document.documentElement.dataset.theme = saved === "light" ? "light" : "dark";
} catch { document.documentElement.dataset.theme = "light"; }

const path = window.location.pathname;
const Page = path === "/" ? LandingPage
  : path === "/docs" ? DocsPage
  : path === "/terms" ? () => <InfoPage kind="terms" />
  : path === "/privacy" ? () => <InfoPage kind="privacy" />
  : path === "/blog" ? () => <InfoPage kind="blog" />
  : App;

ReactDOM.createRoot(document.getElementById("root")!).render(
  <React.StrictMode><ErrorBoundary><Page /></ErrorBoundary></React.StrictMode>
);
