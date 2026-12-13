import { createContext, useContext, useEffect, useRef, useState, type ReactNode } from "react";
import { api, getToken, setToken } from "./api";
import { Empty } from "./ui";

export interface Me { role: string; actor: string }
export interface Project { id: number; name: string; description: string; config: any }
export interface App { id: number; name: string; base_url: string; environment: string; is_synthetic: boolean; versions: any[]; routes: any[] }

interface Ctx {
  me: Me | null;
  login: (token: string) => Promise<void>;
  logout: () => void;
  projects: Project[];
  project: Project | null;
  setProjectId: (id: number) => void;
  apps: App[];
  app: App | null;
  refresh: () => Promise<void>;
  can: (role: "viewer" | "engineer" | "admin") => boolean;
}
const C = createContext<Ctx>(null as unknown as Ctx);
export const useApp = () => useContext(C);
const RANK: Record<string, number> = { viewer: 1, engineer: 2, admin: 3 };

export function Provider({ children }: { children: ReactNode }) {
  const [me, setMe] = useState<Me | null>(null);
  const [booting, setBooting] = useState(!!getToken());
  const [projects, setProjects] = useState<Project[]>([]);
  const [pid, setPid] = useState<number | null>(null);
  const [apps, setApps] = useState<App[]>([]);

  const seq = useRef(0); // only the newest refresh may write state (older responses can arrive late)
  const refresh = async () => {
    const mine = ++seq.current;
    const ps = await api<Project[]>("/projects");
    if (mine !== seq.current) return;
    setProjects(ps);
    const id = pid ?? ps[0]?.id ?? null;
    setPid(id);
    const list = id ? await api<App[]>(`/projects/${id}/applications`) : [];
    if (mine !== seq.current) return;
    setApps(list);
  };

  const login = async (token: string) => {
    setToken(token);
    try {
      setMe(await api<Me>("/me"));
    } catch (e) {
      setToken(null);
      throw e;
    }
  };

  useEffect(() => {
    if (!getToken()) return;
    api<Me>("/me").then(setMe).catch(() => setToken(null)).finally(() => setBooting(false));
  }, []);

  useEffect(() => {
    if (me) void refresh();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [me, pid]);

  if (booting) return <div className="boot">Loading…</div>;
  const value: Ctx = {
    me, login, logout: () => { setToken(null); setMe(null); setProjects([]); setApps([]); },
    projects, project: projects.find((p) => p.id === pid) ?? null, setProjectId: setPid,
    apps, app: apps[0] ?? null, refresh,
    can: (r) => !!me && RANK[me.role] >= RANK[r],
  };
  return <C.Provider value={value}>{children}</C.Provider>;
}

export function WithProject({ children }: { children: (p: Project, a: App | null) => ReactNode }) {
  const { project, app } = useApp();
  if (!project) return <Empty title="No project selected">Create or load a project first (Settings → Demo lab loads a labelled demo project).</Empty>;
  return <>{children(project, app)}</>;
}
