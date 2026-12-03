import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import maplibregl from "maplibre-gl";
import { AlertCircle, Layers, Maximize2, RefreshCw } from "lucide-react";
import { fetchClaims, fetchGmwLayer } from "../api/client";
import type { ClaimSummary, GmwFeatureCollection, Verdict } from "../types/tideproof";
import { VERDICT_STYLES } from "../components/VerdictPill";
import { ClaimInspectorDrawer } from "../components/ClaimInspectorDrawer";

interface IntelligenceMapPageProps {
  onOpenVerification: (claimId: string) => void;
}

const VERDICT_FILTERS: Array<{ value: "ALL" | Verdict; label: string }> = [
  { value: "ALL", label: "All" },
  { value: "CONSISTENT", label: "Consistent" },
  { value: "CONTRADICTED", label: "Contradicted" },
  { value: "NOT YET VERIFIABLE", label: "Not Yet Verifiable" },
  { value: "DISPUTED", label: "Disputed" },
];

const DEFAULT_CENTER: [number, number] = [79.787, 11.428];
const DEFAULT_ZOOM = 13.1;

function resolveBasemapTiles(): {
  tiles: string[];
  attribution: string;
  providerLabel: string;
} {
  const customTileUrl = (import.meta.env.VITE_MAP_TILE_URL as string | undefined)?.trim();
  const maptilerKey = (import.meta.env.VITE_MAPTILER_KEY as string | undefined)?.trim();
  const customAttribution = (import.meta.env.VITE_MAP_ATTRIBUTION as string | undefined)?.trim();

  if (customTileUrl) {
    return {
      tiles: [customTileUrl],
      attribution: customAttribution || "&copy; OpenStreetMap contributors",
      providerLabel: "Configured Tile Provider",
    };
  }
  if (maptilerKey) {
    return {
      tiles: [
        `https://api.maptiler.com/maps/dataviz-light/256/{z}/{x}/{y}.png?key=${encodeURIComponent(
          maptilerKey
        )}`,
      ],
      attribution: "&copy; MapTiler &copy; OpenStreetMap contributors",
      providerLabel: "MapTiler Light",
    };
  }
  return {
    tiles: [
      "https://a.basemaps.cartocdn.com/light_all/{z}/{x}/{y}.png",
      "https://b.basemaps.cartocdn.com/light_all/{z}/{x}/{y}.png",
      "https://c.basemaps.cartocdn.com/light_all/{z}/{x}/{y}.png",
      "https://d.basemaps.cartocdn.com/light_all/{z}/{x}/{y}.png",
    ],
    attribution: "&copy; OpenStreetMap contributors &copy; CARTO",
    providerLabel: "CARTO Positron Light",
  };
}

function buildBasemapStyle(): maplibregl.StyleSpecification {
  const { tiles, attribution } = resolveBasemapTiles();
  return {
    version: 8,
    sources: {
      "carto-light": {
        type: "raster",
        tiles,
        tileSize: 256,
        attribution,
      },
    },
    layers: [
      {
        id: "basemap-background",
        type: "background",
        paint: {
          "background-color": "#F8FAFC",
        },
      },
      {
        id: "basemap-raster-layer",
        type: "raster",
        source: "carto-light",
        minzoom: 0,
        maxzoom: 19,
        paint: {
          "raster-saturation": -0.3,
          "raster-contrast": -0.05,
        },
      },
    ],
  };
}

function computeGeoJsonBounds(features: Array<{ geometry: { coordinates: unknown } }>): maplibregl.LngLatBounds | null {
  const bounds = new maplibregl.LngLatBounds();
  let hasPoint = false;

  const visitCoords = (node: unknown) => {
    if (!Array.isArray(node)) return;
    if (
      node.length >= 2 &&
      typeof node[0] === "number" &&
      typeof node[1] === "number"
    ) {
      bounds.extend([node[0], node[1]]);
      hasPoint = true;
      return;
    }
    for (const child of node) {
      visitCoords(child);
    }
  };

  for (const feat of features) {
    visitCoords(feat.geometry.coordinates);
  }
  return hasPoint ? bounds : null;
}

export function IntelligenceMapPage({ onOpenVerification }: IntelligenceMapPageProps) {
  const mapContainerRef = useRef<HTMLDivElement | null>(null);
  const mapRef = useRef<maplibregl.Map | null>(null);
  const basemapInfo = useMemo(() => resolveBasemapTiles(), []);

  const [claims, setClaims] = useState<ClaimSummary[]>([]);
  const [gmwData, setGmwData] = useState<GmwFeatureCollection | null>(null);
  const [offlineGeoJson, setOfflineGeoJson] = useState<GeoJSON.FeatureCollection | null>(null);

  const [selectedClaim, setSelectedClaim] = useState<ClaimSummary | null>(null);
  const [activeFilter, setActiveFilter] = useState<"ALL" | Verdict>("ALL");
  const [showGmw, setShowGmw] = useState<boolean>(true);
  const [highlightOverlaps, setHighlightOverlaps] = useState<boolean>(true);
  const [offlineBasemap, setOfflineBasemap] = useState<boolean>(false);
  const [tileFallbackReason, setTileFallbackReason] = useState<string | null>(null);
  const [mapReady, setMapReady] = useState<boolean>(false);

  const [loadingClaims, setLoadingClaims] = useState<boolean>(true);
  const [loadingGmw, setLoadingGmw] = useState<boolean>(true);
  const [claimsError, setClaimsError] = useState<string | null>(null);
  const [gmwError, setGmwError] = useState<string | null>(null);
  const [offlineError, setOfflineError] = useState<string | null>(null);

  // 1. Load offline coastal GeoJSON completely independently of backend APIs
  useEffect(() => {
    const controller = new AbortController();
    fetch("/pichavaram_offline_basemap.geojson", { signal: controller.signal })
      .then((res) => {
        if (!res.ok) throw new Error(`Offline basemap HTTP ${res.status}`);
        return res.json();
      })
      .then((data) => {
        setOfflineGeoJson(data as GeoJSON.FeatureCollection);
        setOfflineError(null);
      })
      .catch((err) => {
        if (err instanceof Error && err.name === "AbortError") return;
        setOfflineError("Local coastal GeoJSON fallback could not be loaded.");
      });
    return () => controller.abort();
  }, []);

  // 2. Load claims and GMW layer independently so one failure never blocks the other
  const loadBackendLayers = useCallback(() => {
    const claimsController = new AbortController();
    const gmwController = new AbortController();

    setLoadingClaims(true);
    setClaimsError(null);
    fetchClaims(undefined, claimsController.signal)
      .then((res) => {
        setClaims(res.claims);
        setClaimsError(null);
      })
      .catch((err) => {
        if (err instanceof Error && err.name === "AbortError") return;
        setClaimsError(
          err instanceof Error ? err.message : "Failed to load plantation claims from backend."
        );
      })
      .finally(() => {
        if (!claimsController.signal.aborted) setLoadingClaims(false);
      });

    setLoadingGmw(true);
    setGmwError(null);
    fetchGmwLayer(undefined, gmwController.signal)
      .then((res) => {
        setGmwData(res);
        setGmwError(null);
      })
      .catch((err) => {
        if (err instanceof Error && err.name === "AbortError") return;
        setGmwError(
          err instanceof Error ? err.message : "Failed to load historical GMW baseline layer."
        );
      })
      .finally(() => {
        if (!gmwController.signal.aborted) setLoadingGmw(false);
      });

    return () => {
      claimsController.abort();
      gmwController.abort();
    };
  }, []);

  useEffect(() => {
    const cancel = loadBackendLayers();
    return cancel;
  }, [loadBackendLayers]);

  const filteredClaims = useMemo(() => {
    if (activeFilter === "ALL") return claims;
    return claims.filter((c) => c.verdict === activeFilter);
  }, [claims, activeFilter]);

  useEffect(() => {
    if (selectedClaim && !filteredClaims.some((c) => c.claim_id === selectedClaim.claim_id)) {
      setSelectedClaim(null);
    }
  }, [filteredClaims, selectedClaim]);

  const countsByVerdict = useMemo(() => {
    const counts: Record<string, number> = {
      ALL: claims.length,
      CONSISTENT: 0,
      CONTRADICTED: 0,
      "NOT YET VERIFIABLE": 0,
      DISPUTED: 0,
    };
    for (const c of claims) {
      counts[c.verdict] = (counts[c.verdict] ?? 0) + 1;
    }
    return counts;
  }, [claims]);

  const totalAreaHa = useMemo(
    () => filteredClaims.reduce((acc, c) => acc + c.claimed_area_ha, 0),
    [filteredClaims]
  );

  const claimsGeoJson = useMemo(
    () => ({
      type: "FeatureCollection" as const,
      features: filteredClaims.map((c) => ({
        type: "Feature" as const,
        properties: {
          claim_id: c.claim_id,
          verdict: c.verdict,
          has_overlap: c.overlap_ids.length > 0,
          is_selected: selectedClaim?.claim_id === c.claim_id,
          fill_color: VERDICT_STYLES[c.verdict].mapFill,
          stroke_color: VERDICT_STYLES[c.verdict].mapStroke,
        },
        geometry: c.geometry,
      })),
    }),
    [filteredClaims, selectedClaim]
  );

  // Initialize MapLibre GL JS
  useEffect(() => {
    if (!mapContainerRef.current || mapRef.current) return;

    const map = new maplibregl.Map({
      container: mapContainerRef.current,
      style: buildBasemapStyle(),
      center: DEFAULT_CENTER,
      zoom: DEFAULT_ZOOM,
      attributionControl: false,
    });

    map.addControl(new maplibregl.NavigationControl({ showCompass: false }), "bottom-right");
    map.addControl(new maplibregl.AttributionControl({ compact: true }), "bottom-right");

    map.on("load", () => {
      map.addSource("offline-basemap", {
        type: "geojson",
        data: { type: "FeatureCollection", features: [] },
      });
      map.addLayer({
        id: "offline-land-fill",
        type: "fill",
        source: "offline-basemap",
        filter: ["==", ["get", "kind"], "land"],
        paint: { "fill-color": "#F1F5F9" },
        layout: { visibility: "none" },
      });
      map.addLayer({
        id: "offline-water-fill",
        type: "fill",
        source: "offline-basemap",
        filter: ["==", ["get", "kind"], "waterway"],
        paint: { "fill-color": "#E0F2FE" },
        layout: { visibility: "none" },
      });
      map.addLayer({
        id: "offline-coast-line",
        type: "line",
        source: "offline-basemap",
        filter: ["==", ["get", "kind"], "coastline"],
        paint: { "line-color": "#94A3B8", "line-width": 1.5 },
        layout: { visibility: "none" },
      });

      // Historical GMW baseline source & layers
      map.addSource("gmw-baseline", {
        type: "geojson",
        data: { type: "FeatureCollection", features: [] },
      });
      map.addLayer({
        id: "gmw-fill",
        type: "fill",
        source: "gmw-baseline",
        paint: {
          "fill-color": "#0F766E",
          "fill-opacity": 0.12,
        },
      });
      map.addLayer({
        id: "gmw-outline",
        type: "line",
        source: "gmw-baseline",
        paint: {
          "line-color": "#0F766E",
          "line-width": 1,
          "line-dasharray": [3, 2],
        },
      });

      // Claims source & layers
      map.addSource("claims", {
        type: "geojson",
        data: { type: "FeatureCollection", features: [] },
      });
      map.addLayer({
        id: "claims-fill",
        type: "fill",
        source: "claims",
        paint: {
          "fill-color": ["get", "fill_color"],
          "fill-opacity": 0.3,
        },
      });
      map.addLayer({
        id: "claims-outline",
        type: "line",
        source: "claims",
        paint: {
          "line-color": ["get", "stroke_color"],
          "line-width": 1.5,
        },
      });
      map.addLayer({
        id: "claims-overlap-highlight",
        type: "line",
        source: "claims",
        filter: ["==", ["get", "has_overlap"], true],
        paint: {
          "line-color": "#5B21B6",
          "line-width": 2.5,
          "line-dasharray": [4, 2],
        },
      });
      map.addLayer({
        id: "claims-selected-outline",
        type: "line",
        source: "claims",
        filter: ["==", ["get", "is_selected"], true],
        paint: {
          "line-color": "#0F172A",
          "line-width": 2.75,
        },
      });

      map.on("mouseenter", "claims-fill", () => {
        map.getCanvas().style.cursor = "pointer";
      });
      map.on("mouseleave", "claims-fill", () => {
        map.getCanvas().style.cursor = "";
      });

      setMapReady(true);
    });

    map.on("error", (ev) => {
      const sourceId = (ev as { sourceId?: string }).sourceId;
      if (sourceId === "carto-light") {
        setOfflineBasemap(true);
        setTileFallbackReason(
          "Online basemap tiles could not be loaded; switched automatically to offline coastal GeoJSON."
        );
      }
    });

    mapRef.current = map;

    return () => {
      map.remove();
      mapRef.current = null;
      setMapReady(false);
    };
  }, []);

  // Wire polygon click handler with latest claims list
  useEffect(() => {
    const map = mapRef.current;
    if (!map || !mapReady) return;

    const handleClick = (e: maplibregl.MapLayerMouseEvent) => {
      const feature = e.features?.[0];
      const claimId = feature?.properties?.claim_id as string | undefined;
      if (!claimId) return;
      const found = claims.find((c) => c.claim_id === claimId) ?? null;
      setSelectedClaim(found);
    };

    map.on("click", "claims-fill", handleClick);
    return () => {
      map.off("click", "claims-fill", handleClick);
    };
  }, [claims, mapReady]);

  // Sync GeoJSON data & layer visibility independently
  useEffect(() => {
    const map = mapRef.current;
    if (!map || !mapReady) return;

    const claimsSrc = map.getSource("claims") as maplibregl.GeoJSONSource | undefined;
    if (claimsSrc) {
      claimsSrc.setData(claimsGeoJson as unknown as GeoJSON.FeatureCollection);
    }

    const gmwSrc = map.getSource("gmw-baseline") as maplibregl.GeoJSONSource | undefined;
    if (gmwSrc && gmwData) {
      gmwSrc.setData(gmwData as unknown as GeoJSON.FeatureCollection);
    }

    const offlineSrc = map.getSource("offline-basemap") as maplibregl.GeoJSONSource | undefined;
    if (offlineSrc && offlineGeoJson) {
      offlineSrc.setData(offlineGeoJson);
    }

    map.setLayoutProperty("basemap-raster-layer", "visibility", offlineBasemap ? "none" : "visible");
    map.setLayoutProperty("offline-land-fill", "visibility", offlineBasemap ? "visible" : "none");
    map.setLayoutProperty("offline-water-fill", "visibility", offlineBasemap ? "visible" : "none");
    map.setLayoutProperty("offline-coast-line", "visibility", offlineBasemap ? "visible" : "none");

    map.setLayoutProperty("gmw-fill", "visibility", showGmw ? "visible" : "none");
    map.setLayoutProperty("gmw-outline", "visibility", showGmw ? "visible" : "none");
    map.setLayoutProperty(
      "claims-overlap-highlight",
      "visibility",
      highlightOverlaps ? "visible" : "none"
    );
  }, [claimsGeoJson, gmwData, offlineGeoJson, offlineBasemap, showGmw, highlightOverlaps, mapReady]);

  const handleFitBounds = () => {
    const map = mapRef.current;
    if (!map) return;
    const bounds = computeGeoJsonBounds(filteredClaims);
    if (bounds) {
      map.fitBounds(bounds, { padding: 70, maxZoom: 14.5, duration: 500 });
    } else {
      map.flyTo({ center: DEFAULT_CENTER, zoom: DEFAULT_ZOOM, duration: 500 });
    }
  };

  const layerErrors = [claimsError, gmwError, offlineError].filter(Boolean) as string[];
  const isLoading = loadingClaims || loadingGmw;

  return (
    <div className="relative w-full h-[calc(100vh-56px)] bg-[#F8FAFC] overflow-hidden">
      {/* Map Canvas */}
      <div ref={mapContainerRef} className="w-full h-full" />

      {/* Top-Left Floating Layer & Filter Panel */}
      <section
        aria-label="Layers and Filters"
        className="absolute top-4 left-4 w-80 max-w-[calc(100vw-2rem)] bg-white border border-[#E2E8F0] rounded-lg p-4 z-10 space-y-4"
      >
        <div className="flex items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <Layers className="w-4 h-4 text-[#0F766E]" />
            <h1 className="text-sm font-semibold text-[#0F172A]">
              Pichavaram Corridor
            </h1>
          </div>
          <div className="flex items-center gap-2">
            <span className="text-[11px] font-medium text-[#64748B] tabular-nums">
              {loadingClaims ? "Loading..." : `${filteredClaims.length} plots`}
            </span>
            <button
              type="button"
              onClick={handleFitBounds}
              title="Fit map to visible plots"
              className="p-1 rounded border border-[#E2E8F0] text-[#475569] hover:bg-[#F1F5F9] cursor-pointer"
            >
              <Maximize2 className="w-3 h-3" />
            </button>
          </div>
        </div>

        {/* Layer Toggles */}
        <div className="space-y-2 pt-1 border-t border-[#E2E8F0]">
          <label className="flex items-center justify-between text-xs text-[#475569] cursor-pointer select-none py-1">
            <span>Historical GMW Baseline (2020)</span>
            <input
              type="checkbox"
              checked={showGmw}
              onChange={(e) => setShowGmw(e.target.checked)}
              className="accent-[#0F766E] w-3.5 h-3.5 cursor-pointer"
            />
          </label>
          <label className="flex items-center justify-between text-xs text-[#475569] cursor-pointer select-none py-1">
            <span>Highlight Overlapping Claims</span>
            <input
              type="checkbox"
              checked={highlightOverlaps}
              onChange={(e) => setHighlightOverlaps(e.target.checked)}
              className="accent-[#0F766E] w-3.5 h-3.5 cursor-pointer"
            />
          </label>
          <label className="flex items-center justify-between text-xs text-[#475569] cursor-pointer select-none py-1">
            <span>Offline Coastal GeoJSON</span>
            <input
              type="checkbox"
              checked={offlineBasemap}
              onChange={(e) => {
                setOfflineBasemap(e.target.checked);
                if (!e.target.checked) setTileFallbackReason(null);
              }}
              className="accent-[#0F766E] w-3.5 h-3.5 cursor-pointer"
            />
          </label>
          <p className="text-[10px] text-[#64748B]">
            Basemap: {offlineBasemap ? "Offline Coastal GeoJSON" : basemapInfo.providerLabel}
          </p>
        </div>

        {/* Verdict Filter Pills */}
        <div className="pt-2 border-t border-[#E2E8F0]">
          <p className="text-[11px] font-medium text-[#64748B] uppercase tracking-wider mb-2">
            Filter by Verdict
          </p>
          <div className="flex flex-wrap gap-1.5">
            {VERDICT_FILTERS.map((f) => {
              const isActive = activeFilter === f.value;
              return (
                <button
                  key={f.value}
                  type="button"
                  onClick={() => setActiveFilter(f.value)}
                  className={`px-2.5 py-1 rounded-full text-xs font-medium border transition-colors cursor-pointer tabular-nums ${
                    isActive
                      ? "bg-[#F0FDFA] border-[#0F766E] text-[#0F766E]"
                      : "bg-white border-[#E2E8F0] text-[#475569] hover:bg-[#F1F5F9]"
                  }`}
                >
                  {f.label} ({countsByVerdict[f.value] ?? 0})
                </button>
              );
            })}
          </div>
        </div>

        {tileFallbackReason && (
          <div className="p-2.5 rounded-md bg-[#FFFBEB] border border-[#FDE68A] text-[11px] text-[#92400E]">
            {tileFallbackReason}
          </div>
        )}

        {layerErrors.length > 0 && (
          <div className="p-2.5 rounded-md bg-[#FFF1F2] border border-[#FECDD3] text-xs text-[#9F1239] space-y-2">
            {layerErrors.map((msg, i) => (
              <div key={i} className="flex items-start gap-2">
                <AlertCircle className="w-4 h-4 shrink-0 mt-0.5" />
                <span>{msg}</span>
              </div>
            ))}
            <button
              type="button"
              disabled={isLoading}
              onClick={() => loadBackendLayers()}
              className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded bg-white border border-[#FECDD3] text-[11px] font-medium text-[#9F1239] hover:bg-[#FFE4E6] cursor-pointer"
            >
              <RefreshCw className={`w-3 h-3 ${isLoading ? "animate-spin" : ""}`} />
              <span>Retry Data Fetch</span>
            </button>
          </div>
        )}
      </section>

      {/* Bottom-Left Compact Legend & Summary */}
      <div className="absolute bottom-4 left-4 bg-white border border-[#E2E8F0] rounded-lg px-3.5 py-2.5 z-10 flex flex-wrap items-center gap-x-4 gap-y-1.5 text-xs text-[#475569]">
        {(["CONSISTENT", "CONTRADICTED", "NOT YET VERIFIABLE", "DISPUTED"] as Verdict[]).map(
          (v) => (
            <span key={v} className="inline-flex items-center gap-1.5">
              <span
                className="w-2.5 h-2.5 rounded-xs border"
                style={{
                  backgroundColor: VERDICT_STYLES[v].mapFill,
                  borderColor: VERDICT_STYLES[v].mapStroke,
                  opacity: 0.75,
                }}
              />
              <span>{VERDICT_STYLES[v].label}</span>
            </span>
          )
        )}
        <span className="text-[#CBD5E1]">|</span>
        <span className="tabular-nums font-medium text-[#0F172A]">
          {totalAreaHa.toFixed(1)} ha visible
        </span>
      </div>

      {/* Right-Side Inspector Drawer */}
      <ClaimInspectorDrawer
        claim={selectedClaim}
        onClose={() => setSelectedClaim(null)}
        onOpenVerification={onOpenVerification}
      />
    </div>
  );
}
