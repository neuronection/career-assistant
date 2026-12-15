import { createContext } from "react";

/** Last non-settings route seen by the layout, used for the focused settings
 * shell's history-aware Back-to-app target (plan 251 / ADR-0086). */
export const SettingsReturnContext = createContext<string | null>(null);
