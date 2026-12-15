import { useQuery } from "@tanstack/react-query";
import { remissionTrackingService } from "@/services/remissionTracking";
import type { TrackingFilters } from "@/types/remission-tracking";

/** La clave cuelga de «dispatch-remissions»: lo que invalida las remisiones invalida también el seguimiento. */
export function useRemissionTracking(filters: TrackingFilters, enabled = true) {
  return useQuery({
    queryKey: ["dispatch-remissions", "tracking", filters],
    queryFn: () => remissionTrackingService.get(filters),
    enabled,
  });
}
