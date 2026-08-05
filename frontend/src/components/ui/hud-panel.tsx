import type { HTMLAttributes, ReactNode } from "react"
import { cva, type VariantProps } from "class-variance-authority"

import { cn } from "@/lib/utils"

/**
 * Shared chrome for the Dashboard's HUD panels — one primitive instead of
 * `.hud-panel p-6` / `.hud-panel p-3` hand-rolled slightly differently in
 * 10 places. See ~/.claude/plans/yeah-pull-up-the-iterative-flask.md.
 *
 * `tone="quiet"` and `tone="attention"` are CSS modifiers next to `.hud-panel`
 * in index.css, not inline styles — so the tone vocabulary stays discoverable
 * from the stylesheet the same way `.hud-panel` itself is.
 */
const hudPanelVariants = cva("hud-panel", {
  variants: {
    padding: {
      sm: "p-4",
      lg: "p-6",
    },
    tone: {
      default: "",
      quiet: "hud-panel--quiet",
      attention: "hud-panel--attention",
    },
  },
  defaultVariants: {
    padding: "lg",
    tone: "default",
  },
})

interface HudPanelProps
  extends HTMLAttributes<HTMLDivElement>,
    VariantProps<typeof hudPanelVariants> {
  /** Opts into the 4-corner bracket chrome — used exactly once, on the
   *  Mission ring, the one element meant to read as the hero. */
  bracketed?: boolean
}

function HudPanel({
  className,
  padding,
  tone,
  bracketed = false,
  children,
  ...props
}: HudPanelProps) {
  return (
    <div
      data-slot="hud-panel"
      className={cn(
        hudPanelVariants({ padding, tone }),
        bracketed && "hud-panel--bracketed",
        className
      )}
      {...props}
    >
      {bracketed && (
        <>
          {/* Only 2 native pseudo-elements exist per node (::before/::after),
           * not enough for 4 independent corners — rendered as real elements
           * here instead, styled by the .hud-panel__corner rules in
           * index.css next to .hud-panel--bracketed. */}
          <span className="hud-panel__corner hud-panel__corner--tl" aria-hidden="true" />
          <span className="hud-panel__corner hud-panel__corner--tr" aria-hidden="true" />
          <span className="hud-panel__corner hud-panel__corner--bl" aria-hidden="true" />
          <span className="hud-panel__corner hud-panel__corner--br" aria-hidden="true" />
        </>
      )}
      {children}
    </div>
  )
}

interface HudPanelHeaderProps {
  icon?: ReactNode
  title: ReactNode
  /** Trailing node — a count badge, a "MSN-xxxx · N agents · N%" stamp. */
  right?: ReactNode
  className?: string
}

function HudPanelHeader({ icon, title, right, className }: HudPanelHeaderProps) {
  return (
    // `.hud-panel-head` (not `.hud-panel > h3`) so the static hairline still
    // applies once a trailing `right` node means the label can no longer be
    // the panel's only direct-child header element — both selectors already
    // exist in index.css for exactly this pair of shapes.
    <div className={cn("hud-panel-head flex items-center justify-between gap-2 mb-4", className)}>
      <h3 className="hud-label flex items-center gap-2">
        {icon}
        {title}
      </h3>
      {right}
    </div>
  )
}

function HudPanelBody({ className, ...props }: HTMLAttributes<HTMLDivElement>) {
  return <div data-slot="hud-panel-body" className={cn("flex flex-col gap-3", className)} {...props} />
}

export { HudPanel, HudPanelHeader, HudPanelBody, hudPanelVariants }
