import React, { useEffect, useState } from 'react';
import { Layers } from 'lucide-react';

interface VaultCoverProps {
  workflowId: string;
  name: string;
  modelFamily: string;
  hasCover: boolean;
  lazy?: boolean;
}

/**
 * Renders a workflow's 2K WebP cover with an automatic fallback card if the cover
 * is unavailable or the local backend connection is offline, avoiding broken-image overlap.
 */
export const VaultCover: React.FC<VaultCoverProps> = ({
  workflowId,
  name,
  modelFamily,
  hasCover,
  lazy = true,
}) => {
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    setFailed(false);
  }, [workflowId, hasCover]);

  if (!hasCover || failed) {
    return (
      <div
        style={{
          width: '100%',
          height: '100%',
          display: 'flex',
          flexDirection: 'column',
          alignItems: 'center',
          justifyContent: 'center',
          gap: 6,
          padding: 12,
          textAlign: 'center',
          background:
            'radial-gradient(circle at 30% 25%, rgba(139, 110, 255, 0.16), transparent 65%), var(--panel-subtle)',
          color: 'var(--text-dim)',
        }}
      >
        <Layers size={20} style={{ color: 'var(--accent-bright)', opacity: 0.85 }} />
        <span className="mono" style={{ fontSize: 11, fontWeight: 700, color: 'var(--text-secondary)' }}>
          {modelFamily || 'ComfiO'}
        </span>
      </div>
    );
  }

  return (
    <img
      src={`/api/store/cover/${encodeURIComponent(workflowId)}`}
      alt={name}
      loading={lazy ? 'lazy' : undefined}
      onError={() => setFailed(true)}
      style={{ width: '100%', height: '100%', objectFit: 'cover', display: 'block' }}
    />
  );
};
