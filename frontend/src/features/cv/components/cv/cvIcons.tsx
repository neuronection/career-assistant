import {
  Award,
  BookOpen,
  Briefcase,
  Coins,
  Flag,
  Globe,
  GraduationCap,
  Hammer,
  Heart,
  Link,
  Linkedin,
  Mail,
  MapPin,
  Medal,
  MessageCircle,
  Phone,
  Star,
  Trophy,
  User,
  Wrench,
  Github,
  type LucideIcon,
} from "lucide-react";

/** One app-side registry for the icon values the CV editor exposes. */
export const HEADING_ICONS: Record<string, LucideIcon> = {
  briefcase: Briefcase,
  gradcap: GraduationCap,
  wrench: Wrench,
  globe: Globe,
  award: Award,
  heart: Heart,
  chat: MessageCircle,
  flag: Flag,
  user: User,
  link: Link,
  github: Github,
  linkedin: Linkedin,
  mail: Mail,
  phone: Phone,
  location: MapPin,
};

export function headingIconOf(value: string): LucideIcon | null {
  return HEADING_ICONS[value] ?? null;
}

export const ITEM_SOURCE_ICONS: Record<string, LucideIcon> = {
  experience: Briefcase,
  education: GraduationCap,
  certifications: Award,
  projects: Hammer,
  volunteer: Heart,
};

export const EXPERIENCE_KIND_ICONS: Record<string, LucideIcon> = {
  job: Briefcase,
  internship: GraduationCap,
  freelance: Coins,
};

export const ACHIEVEMENT_KIND_ICONS: Record<string, LucideIcon> = {
  award: Trophy,
  honor: Medal,
  publication: BookOpen,
  extracurricular: Star,
};
