import { NavLink, Outlet, useLocation, useNavigate } from "react-router-dom";
import {
  Activity,
  Bot,
  ChartNoAxesCombined,
  ClipboardCheck,
  FileBarChart,
  FlaskConical,
  LayoutDashboard,
  LogOut,
  Plug,
  Settings,
  Shield,
  Users,
  Waypoints,
} from "lucide-react";
import { useState, type ReactNode } from "react";
import { useAuth } from "../../app/auth";
import { cn } from "../../lib/utils";
import { Brand, Logo } from "../Logo";
import { SearchInput } from "../SearchInput";

const groups = [
  {
    label: "Overview",
    items: [{ to: "/", label: "Dashboard", icon: LayoutDashboard, end: true }],
  },
  {
    label: "Build & Manage",
    items: [
      { to: "/agents", label: "Agents", icon: Bot },
      { to: "/suites", label: "Test Suites", icon: FlaskConical },
      { to: "/evaluators", label: "Evaluators", icon: ClipboardCheck },
      { to: "/eval-plans", label: "Eval Plans", icon: ClipboardCheck },
    ],
  },
  {
    label: "Execution",
    items: [
      { to: "/evaluations", label: "Evaluations", icon: Activity },
      { to: "/hitl", label: "HITL Review", icon: Shield },
      { to: "/online", label: "Online Evaluations", icon: Activity },
    ],
  },
  {
    label: "Observability",
    items: [
      { to: "/experiments", label: "Experiments", icon: ChartNoAxesCombined },
      { to: "/traces", label: "Traces", icon: Waypoints },
      { to: "/annotations", label: "Annotations", icon: ClipboardCheck },
    ],
  },
  {
    label: "Analytics",
    items: [
      { to: "/reports", label: "Reports", icon: FileBarChart },
      { to: "/leaderboards", label: "Leaderboards", icon: ChartNoAxesCombined },
      { to: "/experiments", label: "Comparisons", icon: ChartNoAxesCombined },
    ],
  },
  {
    label: "Administration",
    items: [
      { to: "/members", label: "Team Members", icon: Users },
      { to: "/settings", label: "Team Settings", icon: Settings },
      { to: "/organization", label: "Organization Settings", icon: Settings, roles: ["organization_admin", "platform_admin"] },
      { to: "/integrations", label: "Integrations (export)", icon: Plug },
    ],
  },
];

export function AppShell() {
  const { me, team, teams, switchTeam, logout } = useAuth();
  const [open, setOpen] = useState(false);
  const [search, setSearch] = useState("");
  const navigate = useNavigate();
  const location = useLocation();
  const crumbs = location.pathname.split("/").filter(Boolean);

  return (
    <div className="min-h-screen bg-page text-ink">
      <aside className={cn("fixed inset-y-0 left-0 z-30 w-sidebar overflow-y-auto bg-navy text-white nav-scroll", open ? "block" : "hidden lg:block")}>
        <div className="px-5 py-6">
          <Brand tone="dark" markClassName="h-11 w-auto" nameClassName="text-lg" />
          <p className="mt-2 text-sm text-slate-300">Enterprise agent quality</p>
        </div>
        <nav className="space-y-5 px-3 pb-8" aria-label="Primary">
          {groups.map((group) => (
            <div key={group.label}>
              <p className="px-3 text-[11px] font-semibold uppercase tracking-wider text-slate-400">{group.label}</p>
              <div className="mt-2 space-y-1">
                {group.items
                  .filter((item) => !("roles" in item) || !item.roles || (team && item.roles.includes(team.role)))
                  .map((item) => (
                    <NavLink
                      key={item.to + item.label}
                      to={item.to}
                      end={"end" in item ? item.end : false}
                      onClick={() => setOpen(false)}
                      className={({ isActive }) =>
                        cn(
                          "flex items-center gap-3 rounded-xl px-3 py-2 text-sm text-slate-200 hover:bg-white/10",
                          isActive && "bg-brand text-white",
                        )
                      }
                    >
                      <item.icon size={16} />
                      {item.label}
                    </NavLink>
                  ))}
              </div>
            </div>
          ))}
        </nav>
      </aside>
      <div className="lg:pl-sidebar">
        <header className="sticky top-0 z-20 flex h-16 items-center gap-3 border-b border-line bg-white/90 px-4 backdrop-blur md:px-6">
          <button className="rounded-lg border border-line px-3 py-1.5 text-sm lg:hidden" onClick={() => setOpen((value) => !value)}>
            Menu
          </button>
          <Brand className="lg:hidden" markClassName="h-8 w-auto" nameClassName="text-sm" />
          <form
            className="w-full max-w-md"
            onSubmit={(event) => {
              event.preventDefault();
              navigate(`/agents?q=${encodeURIComponent(search)}`);
            }}
          >
            <SearchInput placeholder="Search agents" value={search} onChange={setSearch} />
          </form>
          <div className="ml-auto flex items-center gap-3">
            <label className="text-xs text-muted" htmlFor="team-switcher">
              Team
            </label>
            <select
              id="team-switcher"
              aria-label="Team switcher"
              className="rounded-lg border border-line bg-soft px-3 py-2 text-sm"
              value={team?.team_id ?? ""}
              onChange={(event) => switchTeam(event.target.value)}
            >
              {teams.map((item) => (
                <option key={item.team_id} value={item.team_id}>
                  {item.team_name} · {item.role.replace(/_/g, " ")}
                </option>
              ))}
            </select>
            <div className="hidden text-right sm:block">
              <p className="text-sm font-medium">{me?.full_name}</p>
              <p className="text-xs text-muted">{team?.organization_name}</p>
            </div>
            <button aria-label="Log out" className="rounded-lg p-2 hover:bg-soft" onClick={() => void logout()}>
              <LogOut size={16} />
            </button>
          </div>
        </header>
        <div className="px-4 py-3 text-xs text-muted md:px-6">
          <span className="inline-flex items-center gap-1.5 font-medium text-ink">
            <Logo variant="mark" alt="" className="h-4 w-auto" />
            Evalastra
          </span>
          {crumbs.map((crumb) => (
            <span key={crumb}> / {crumb}</span>
          ))}
        </div>
        <main className="px-4 pb-10 md:px-6">
          <Outlet />
        </main>
      </div>
    </div>
  );
}

export function PageHeader({ title, subtitle, action }: { title: string; subtitle?: string; action?: ReactNode }) {
  return (
    <div className="mb-6 flex flex-wrap items-end justify-between gap-3">
      <div>
        <h1 className="text-[30px] font-semibold tracking-tight text-ink">{title}</h1>
        {subtitle ? <p className="mt-1 text-sm text-muted">{subtitle}</p> : null}
      </div>
      {action}
    </div>
  );
}
