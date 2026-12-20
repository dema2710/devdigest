import {
  ListTree,
  Megaphone,
  PenLine,
  Scale,
  Search,
  ShieldCheck,
  Sparkles,
  UserCheck,
  type LucideIcon,
} from 'lucide-react';

const ICONS: Record<string, LucideIcon> = {
  researcher: Search,
  critical_analysis: Scale,
  outliner: ListTree,
  writer: PenLine,
  fact_checker: ShieldCheck,
  editor: Sparkles,
  seo_agent: Megaphone,
  human_approval: UserCheck,
};

export function AgentIcon({ name, className = 'h-4 w-4' }: { name: string; className?: string }) {
  const Icon = ICONS[name] ?? Sparkles;
  return <Icon className={className} />;
}
