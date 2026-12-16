import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { createBrowserRouter, Link, RouterProvider } from "react-router";
import { ApiError } from "./lib/api";
import { Analyzing } from "./pages/Analyzing";
import { AppLayout, RequireGitHub } from "./pages/AppLayout";
import { Landing } from "./pages/Landing";
import { Learn } from "./pages/Learn";
import { Matches } from "./pages/Matches";
import { Outreach, OutreachNew } from "./pages/Outreach";
import { Overview } from "./pages/Overview";
import { Proof } from "./pages/Proof";
import { Resume } from "./pages/Resume";
import { SearchJobs } from "./pages/SearchJobs";
import "./styles.css";

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      staleTime: 30_000,
      refetchOnWindowFocus: false,
      // Client errors (404, 422) won't fix themselves; retry only network and server errors.
      retry: (count, error) => count < 2 && !(error instanceof ApiError && error.status >= 400 && error.status < 500),
    },
  },
});

function NotFound() {
  return (
    <div className="grid min-h-dvh place-items-center px-6 text-center">
      <div>
        <p className="eyebrow">404</p>
        <h1 className="mt-3 font-display text-6xl text-ink">Nothing here.</h1>
        <Link to="/" className="mt-6 inline-block text-sm text-ink-2 underline underline-offset-4 hover:text-ink">
          Back to the start
        </Link>
      </div>
    </div>
  );
}

const router = createBrowserRouter([
  { path: "/", element: <Landing /> },
  { path: "/analyze/:runId", element: <Analyzing /> },
  {
    path: "/app",
    element: <AppLayout />,
    children: [
      { index: true, element: <RequireGitHub><Overview /></RequireGitHub> },
      { path: "matches", element: <RequireGitHub><Matches /></RequireGitHub> },
      { path: "learn", element: <RequireGitHub><Learn /></RequireGitHub> },
      { path: "proof", element: <RequireGitHub><Proof /></RequireGitHub> },
      { path: "resume", element: <Resume /> },
      { path: "outreach", element: <Outreach /> },
      { path: "outreach/new", element: <OutreachNew /> },
      { path: "search", element: <SearchJobs /> },
      // The agent page pulls in the markdown renderer; load it on first visit.
      {
        path: "ask",
        lazy: async () => {
          const { Ask } = await import("./pages/Ask");
          return { Component: () => <RequireGitHub><Ask /></RequireGitHub> };
        },
      },
    ],
  },
  { path: "*", element: <NotFound /> },
]);

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <QueryClientProvider client={queryClient}>
      <RouterProvider router={router} />
    </QueryClientProvider>
  </StrictMode>,
);
