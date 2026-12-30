import type { SavedAnalysisOut } from "@/types/analytics";

export type TileWidth = "half" | "full";

export interface DashboardSummaryOut {
  id: string;
  name: string;
  description: string;
  created_by_user_id: string;
  created_by_name: string | null;
  created_at: string;
  updated_at: string;
  tile_count: number;
  /** Whoever made it, or an admin, may change it. */
  can_edit: boolean;
}

export interface DashboardTileOut {
  id: string;
  position: number;
  width: TileWidth;
  analysis: SavedAnalysisOut;
}

export interface DashboardOut extends DashboardSummaryOut {
  tiles: DashboardTileOut[];
}
