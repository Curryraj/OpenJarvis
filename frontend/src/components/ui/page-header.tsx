import type { ReactNode } from "react"

import { cn } from "@/lib/utils"

/**
 * Captures the `text-lg font-semibold` header + `text-sm` description pair
 * that was copy-pasted across SettingsPage, LogsPage, DataSourcesPage and
 * AgentsPage. GetStartedPage's onboarding headers are a deliberately
 * different treatment and do not use this.
 */
interface PageHeaderProps {
  title: ReactNode
  description?: ReactNode
  /** Trailing node beside the title — a "Saved" badge, a New Agent button. */
  right?: ReactNode
  className?: string
}

function PageHeader({ title, description, right, className }: PageHeaderProps) {
  return (
    <header className={cn("mb-6", className)}>
      <div className="flex items-center justify-between gap-3">
        <h1 className="text-lg font-semibold" style={{ color: "var(--color-text)" }}>
          {title}
        </h1>
        {right}
      </div>
      {description ? (
        <p className="text-sm mt-2 max-w-2xl" style={{ color: "var(--color-text-secondary)" }}>
          {description}
        </p>
      ) : null}
    </header>
  )
}

export { PageHeader }
