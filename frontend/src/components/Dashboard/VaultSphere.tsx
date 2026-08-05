// frontend/src/components/Dashboard/VaultSphere.tsx
import { Orbit } from 'lucide-react';
import { SphereCanvas, particleCountFor } from '../Mission/SphereCanvas';
import { useAppStore } from '../../lib/store';
import { HudPanel, HudPanelHeader } from '@/components/ui/hud-panel';

/**
 * Vault stats beside the particle sphere.
 *
 * The renderer now lives in SphereCanvas so the mission ring can put the same
 * sphere at its centre — one sphere, two homes, rather than a second copy.
 */
export function VaultSphere() {
  const vaultStats = useAppStore((s) => s.vaultStats);
  const nodeCount = vaultStats?.node_count ?? 0;

  return (
    <HudPanel tone="quiet">
      <HudPanelHeader icon={<Orbit size={12} style={{ color: 'var(--color-accent)' }} />} title="Vault" />
      <div className="flex items-center gap-8">
        <SphereCanvas count={particleCountFor(nodeCount)} />
        <div className="flex flex-col gap-4">
          <div>
            <div className="hud-label mb-1">Notes</div>
            <div className="text-lg font-semibold hud-mono" style={{ color: 'var(--color-text)' }}>
              {vaultStats ? vaultStats.node_count.toLocaleString() : '—'}
            </div>
          </div>
          <div>
            <div className="hud-label mb-1">Domains</div>
            <div className="text-lg font-semibold hud-mono" style={{ color: 'var(--color-text)' }}>
              {vaultStats ? vaultStats.domain_count.toLocaleString() : '—'}
            </div>
          </div>
          <div>
            <div className="hud-label mb-1">Last updated</div>
            <div className="text-sm hud-mono" style={{ color: 'var(--color-text-secondary)' }}>
              {vaultStats?.last_updated
                ? new Date(vaultStats.last_updated).toLocaleString()
                : '—'}
            </div>
          </div>
        </div>
      </div>
    </HudPanel>
  );
}
