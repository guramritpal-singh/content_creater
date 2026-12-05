"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { Suspense, useState } from "react";
import { logoutAction } from "@/app/login/actions";

const NAV_ITEMS = [
  { href: "/", label: "Dashboard", icon: "M3 12l9-9 9 9M5 10v10h5v-6h4v6h5V10" },
  { href: "/jobs", label: "Jobs", icon: "M4 6h16M4 12h16M4 18h10" },
  {
    href: "/pipeline",
    label: "Pipeline",
    icon: "M6 3v12M6 15a3 3 0 100 6 3 3 0 000-6zM18 9a3 3 0 100-6 3 3 0 000 6zM18 9a9 9 0 01-9 9",
  },
  {
    href: "/publish",
    label: "Publish",
    icon: "M22 2L11 13M22 2l-7 20-4-9-9-4 20-7z",
  },
  {
    href: "/settings",
    label: "Settings",
    icon: "M12 15a3 3 0 100-6 3 3 0 000 6zM19.4 15a1.7 1.7 0 00.3 1.8l.1.1a2 2 0 11-2.8 2.8l-.1-.1a1.7 1.7 0 00-1.8-.3 1.7 1.7 0 00-1 1.5V21a2 2 0 11-4 0v-.1a1.7 1.7 0 00-1.1-1.5 1.7 1.7 0 00-1.8.3l-.1.1a2 2 0 11-2.8-2.8l.1-.1a1.7 1.7 0 00.3-1.8 1.7 1.7 0 00-1.5-1H3a2 2 0 110-4h.1a1.7 1.7 0 001.5-1.1 1.7 1.7 0 00-.3-1.8l-.1-.1a2 2 0 112.8-2.8l.1.1a1.7 1.7 0 001.8.3H9a1.7 1.7 0 001-1.5V3a2 2 0 114 0v.1a1.7 1.7 0 001 1.5 1.7 1.7 0 001.8-.3l.1-.1a2 2 0 112.8 2.8l-.1.1a1.7 1.7 0 00-.3 1.8V9a1.7 1.7 0 001.5 1H21a2 2 0 110 4h-.1a1.7 1.7 0 00-1.5 1z",
  },
];

function Icon({ path }: { path: string }) {
  return (
    <svg
      viewBox="0 0 24 24"
      className="h-5 w-5 shrink-0"
      fill="none"
      stroke="currentColor"
      strokeWidth={1.8}
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
    >
      <path d={path} />
    </svg>
  );
}

function NavLinks({
  pathname,
  onNavigate,
}: {
  pathname: string;
  onNavigate: () => void;
}) {
  return (
    <nav aria-label="Main" className="flex flex-col gap-1">
      {NAV_ITEMS.map((item) => {
        const active = item.href === "/" ? pathname === "/" : pathname.startsWith(item.href);
        return (
          <Link
            key={item.href}
            href={item.href}
            onClick={onNavigate}
            aria-current={active ? "page" : undefined}
            className={`flex items-center gap-3 rounded-md px-3 py-2 text-sm font-medium ${
              active
                ? "bg-red-50 text-red-700 dark:bg-red-950 dark:text-red-300"
                : "text-slate-600 hover:bg-slate-100 dark:text-slate-300 dark:hover:bg-slate-800"
            }`}
          >
            <Icon path={item.icon} />
            {item.label}
          </Link>
        );
      })}
    </nav>
  );
}

/** Reads the current path; must sit inside <Suspense> because dynamic routes resolve it at request time. */
function ActiveNav({ onNavigate }: { onNavigate: () => void }) {
  return <NavLinks pathname={usePathname()} onNavigate={onNavigate} />;
}

/** The logon page has no navigation: there is nothing to open until you are signed in. */
function SignedOutShell({ children }: { children: React.ReactNode }) {
  return <main className="min-h-screen bg-slate-50 p-4 dark:bg-slate-950">{children}</main>;
}

export default function AppShell({ children }: { children: React.ReactNode }) {
  return (
    <Suspense fallback={null}>
      <Shell>{children}</Shell>
    </Suspense>
  );
}

function Shell({ children }: { children: React.ReactNode }) {
  const [open, setOpen] = useState(false);
  if (usePathname() === "/login") return <SignedOutShell>{children}</SignedOutShell>;

  return (
    <div className="flex h-screen flex-col">
      <header className="sticky top-0 z-30 flex h-14 items-center gap-3 border-b border-slate-200 bg-white px-4 dark:border-slate-800 dark:bg-slate-900">
        <button
          type="button"
          onClick={() => setOpen((v) => !v)}
          className="rounded-md p-2 text-slate-600 hover:bg-slate-100 md:hidden dark:text-slate-300 dark:hover:bg-slate-800"
          aria-label="Toggle navigation"
          aria-expanded={open}
        >
          <Icon path="M4 6h16M4 12h16M4 18h16" />
        </button>
        <Link href="/" className="flex items-center gap-2 font-semibold whitespace-nowrap">
          <span className="flex h-7 w-7 items-center justify-center rounded-md bg-red-600 text-white">
            ▶
          </span>
          Content Studio
        </Link>
        <div className="ml-auto hidden text-sm text-slate-500 sm:block dark:text-slate-400">
          YouTube content pipeline
        </div>
        <form action={logoutAction} className="max-sm:ml-auto">
          <button
            type="submit"
            className="rounded-md px-3 py-1.5 text-sm font-medium text-slate-600 hover:bg-slate-100 dark:text-slate-300 dark:hover:bg-slate-800"
          >
            Sign out
          </button>
        </form>
      </header>

      <div className="flex min-h-0 flex-1">
        <aside
          className={`${open ? "block" : "hidden"} fixed top-14 bottom-0 left-0 z-20 w-60 border-r border-slate-200 bg-white p-3 md:static md:block md:shrink-0 md:overflow-y-auto dark:border-slate-800 dark:bg-slate-900`}
        >
          <Suspense fallback={<NavLinks pathname="" onNavigate={() => {}} />}>
            <ActiveNav onNavigate={() => setOpen(false)} />
          </Suspense>
        </aside>

        <main className="min-w-0 flex-1 overflow-y-auto bg-slate-50 p-4 sm:p-6 lg:px-12 lg:py-8 dark:bg-slate-950">
          {children}
        </main>
      </div>

      <footer className="shrink-0 border-t border-slate-200 bg-white px-4 py-3 text-center text-xs text-slate-500 dark:border-slate-800 dark:bg-slate-900 dark:text-slate-400">
        © Content Studio · Built with Next.js
      </footer>
    </div>
  );
}
