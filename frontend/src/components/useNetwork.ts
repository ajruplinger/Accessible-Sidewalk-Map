/** Hook that loads the accessibility network for the part of the map being viewed. */
import { useEffect, useState } from "react";
import { getNetwork } from "../api/client";
import type { NetworkCollection, Profile } from "../api/types";
import { errorMessage } from "./errorMessage";
import { type Bbox, clipToStudyArea } from "./mapData";

export interface NetworkState {
  network: NetworkCollection | null;
  loading: boolean;
  error: string | null;
}

/** Load network lines while enabled, and reload when the map moves or the profile changes. */
export function useNetwork(enabled: boolean, viewBox: Bbox | null, profile: Profile): NetworkState {
  // Remember which profile the lines were colored for. See the return statement.
  const [loaded, setLoaded] = useState<{ profile: Profile; network: NetworkCollection } | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    const bbox = viewBox && clipToStudyArea(viewBox);
    setError(null);
    if (!enabled || !bbox) {
      setLoading(false);
      return;
    }
    let current = true; // Same outdated-response guard as useRoute.
    setLoading(true);
    getNetwork(bbox, profile)
      .then((network) => {
        if (current) setLoaded({ profile, network });
      })
      .catch((reason: unknown) => {
        if (current) setError(errorMessage(reason));
      })
      .finally(() => {
        if (current) setLoading(false);
      });
    return () => {
      current = false;
    };
  }, [enabled, viewBox, profile]);

  // While panning, the old lines stay until new ones arrive, so the map does not flash. After a
  // profile change they are hidden at once, because their colors would be wrong.
  const network = enabled && loaded?.profile === profile ? loaded.network : null;
  return { network, loading, error };
}
