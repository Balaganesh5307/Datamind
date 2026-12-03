"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { Bell, Database, LogOut } from "lucide-react";
import { createClient } from "@/lib/supabase/client";
import { getUnreadAlertCount } from "@/lib/api";
import { Button } from "@/components/ui/button";

export function Navbar() {
  const router = useRouter();
  const [email, setEmail] = useState<string | null>(null);
  const [unreadCount, setUnreadCount] = useState<number>(0);
  const [signingOut, setSigningOut] = useState(false);

  useEffect(() => {
    const supabase = createClient();
    supabase.auth.getUser().then(({ data }) => {
      setEmail(data.user?.email ?? null);
    });

    const fetchUnread = () => {
      getUnreadAlertCount()
        .then((count) => setUnreadCount(count))
        .catch(() => {
          // Ignore polling error if unauthenticated or backend unavailable
        });
    };

    fetchUnread();
    const interval = setInterval(fetchUnread, 60000);
    return () => clearInterval(interval);
  }, []);

  async function handleLogout() {
    setSigningOut(true);
    try {
      const supabase = createClient();
      await supabase.auth.signOut();
      router.push("/login");
      router.refresh();
    } finally {
      setSigningOut(false);
    }
  }

  return (
    <header className="border-b border-slate-200 bg-white">
      <div className="mx-auto flex h-14 max-w-6xl items-center justify-between px-4 sm:px-6">
        <Link
          href="/datasets"
          className="flex items-center gap-2 font-semibold text-slate-900"
        >
          <Database className="h-5 w-5 text-slate-900" />
          <span>DataMind AI</span>
        </Link>

        <div className="flex items-center gap-4">
          <Link
            href="/alerts"
            className="relative inline-flex items-center gap-1.5 rounded-md px-2.5 py-1.5 text-sm text-slate-700 hover:bg-slate-100"
            title="Anomaly Monitor"
          >
            <Bell className="h-4 w-4" />
            <span className="hidden sm:inline">Alerts</span>
            {unreadCount > 0 && (
              <span className="inline-flex h-5 min-w-5 items-center justify-center rounded-full bg-red-600 px-1.5 text-[11px] font-semibold text-white">
                {unreadCount}
              </span>
            )}
          </Link>

          {email && (
            <span className="hidden text-sm text-slate-600 sm:inline">
              {email}
            </span>
          )}
          <Button
            variant="outline"
            size="sm"
            onClick={handleLogout}
            disabled={signingOut}
          >
            <LogOut className="h-4 w-4" />
            <span>{signingOut ? "Logging out..." : "Log out"}</span>
          </Button>
        </div>
      </div>
    </header>
  );
}
