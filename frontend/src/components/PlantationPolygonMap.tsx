import { useCallback, useEffect, useRef, useState } from "react";
import L from "leaflet";
import { Check, Eraser, MousePointerClick, Plus, Trash2, Undo2 } from "lucide-react";

export type LatLngTuple = [number, number]; // [lat, lng]

export interface GeoJsonPolygonOutput {
  type: "Polygon";
  coordinates: [Array<[number, number]>];
}

interface PlantationPolygonMapProps {
  initialCenter?: LatLngTuple;
  value: GeoJsonPolygonOutput | null;
  onChange: (
    geojson: GeoJsonPolygonOutput | null,
    metrics: { areaSqMeters: number; areaHectares: number; centroid: [number, number] | null; pointCount: number }
  ) => void;
}

const EARTH_RADIUS_M = 6378137;

/** Compute WGS84 geodesic polygon area in square metres. */
export function computeGeodesicAreaSqMeters(latLngs: LatLngTuple[]): number {
  if (latLngs.length < 3) return 0;
  const toRad = (deg: number) => (deg * Math.PI) / 180;
  let area = 0;
  const len = latLngs.length;
  for (let i = 0; i < len; i += 1) {
    const [lat1, lon1] = latLngs[i];
    const [lat2, lon2] = latLngs[(i + 1) % len];
    area += toRad(lon2 - lon1) * (2 + Math.sin(toRad(lat1)) + Math.sin(toRad(lat2)));
  }
  return Math.abs((area * EARTH_RADIUS_M * EARTH_RADIUS_M) / 2);
}

export function computePolygonCentroid(latLngs: LatLngTuple[]): [number, number] | null {
  if (latLngs.length === 0) return null;
  let sumLat = 0;
  let sumLng = 0;
  for (const [lat, lng] of latLngs) {
    sumLat += lat;
    sumLng += lng;
  }
  return [
    Number((sumLng / latLngs.length).toFixed(6)),
    Number((sumLat / latLngs.length).toFixed(6)),
  ];
}

export function toClosedGeoJsonPolygon(latLngs: LatLngTuple[]): GeoJsonPolygonOutput | null {
  if (latLngs.length < 3) return null;
  const ring: Array<[number, number]> = latLngs.map(([lat, lng]) => [
    Number(lng.toFixed(6)),
    Number(lat.toFixed(6)),
  ]);
  const [firstLng, firstLat] = ring[0];
  const [lastLng, lastLat] = ring[ring.length - 1];
  if (firstLng !== lastLng || firstLat !== lastLat) {
    ring.push([firstLng, firstLat]);
  }
  return {
    type: "Polygon",
    coordinates: [ring],
  };
}

function pointsFromGeoJson(geojson: GeoJsonPolygonOutput | null): LatLngTuple[] {
  const ring = geojson?.coordinates?.[0];
  if (!ring || ring.length < 3) return [];
  const trimmed =
    ring.length >= 4 &&
    ring[0][0] === ring[ring.length - 1][0] &&
    ring[0][1] === ring[ring.length - 1][1]
      ? ring.slice(0, -1)
      : ring;
  return trimmed.map(([lng, lat]) => [Number(lat.toFixed(6)), Number(lng.toFixed(6))]);
}

export function PlantationPolygonMap({
  initialCenter = [11.4235, 79.7845],
  value,
  onChange,
}: PlantationPolygonMapProps) {
  const mapElRef = useRef<HTMLDivElement | null>(null);
  const mapRef = useRef<L.Map | null>(null);
  const overlayLayerRef = useRef<L.LayerGroup | null>(null);
  const livePolygonRef = useRef<L.Polygon | null>(null);
  const offlineFallbackRef = useRef<L.LayerGroup | null>(null);
  const lastEmittedRef = useRef<string>(JSON.stringify(value));

  const [points, setPoints] = useState<LatLngTuple[]>(() => pointsFromGeoJson(value));
  const [isClosed, setIsClosed] = useState<boolean>(() => pointsFromGeoJson(value).length >= 3);
  const [interactionMode, setInteractionMode] = useState<"draw" | "edit" | "delete">(() =>
    pointsFromGeoJson(value).length >= 3 ? "edit" : "draw"
  );
  const [liveAreaSqM, setLiveAreaSqM] = useState<number>(() =>
    computeGeodesicAreaSqMeters(pointsFromGeoJson(value))
  );
  const [tileNotice, setTileNotice] = useState<string | null>(null);

  const modeRef = useRef(interactionMode);
  modeRef.current = interactionMode;
  const isClosedRef = useRef(isClosed);
  isClosedRef.current = isClosed;
  const pointsRef = useRef(points);
  pointsRef.current = points;
  const onChangeRef = useRef(onChange);
  onChangeRef.current = onChange;

  const syncToParent = useCallback((nextPoints: LatLngTuple[], closed: boolean) => {
    const areaSqMeters = nextPoints.length >= 3 ? computeGeodesicAreaSqMeters(nextPoints) : 0;
    const areaHectares = areaSqMeters / 10000;
    const centroid = computePolygonCentroid(nextPoints);
    const geojson = closed && nextPoints.length >= 3 ? toClosedGeoJsonPolygon(nextPoints) : null;
    lastEmittedRef.current = JSON.stringify(geojson);
    setLiveAreaSqM(areaSqMeters);
    onChangeRef.current(geojson, {
      areaSqMeters,
      areaHectares,
      centroid,
      pointCount: nextPoints.length,
    });
  }, []);

  // Sync external GeoJSON changes (e.g., manual textarea edit or form reset)
  useEffect(() => {
    const serialized = JSON.stringify(value);
    if (serialized === lastEmittedRef.current) return;
    lastEmittedRef.current = serialized;
    const externalPts = pointsFromGeoJson(value);
    const closed = externalPts.length >= 3;
    setPoints(externalPts);
    setIsClosed(closed);
    setLiveAreaSqM(computeGeodesicAreaSqMeters(externalPts));
    setInteractionMode(closed ? "edit" : "draw");
  }, [value]);

  // Initialize Leaflet + OpenStreetMap (no API key required)
  useEffect(() => {
    if (!mapElRef.current || mapRef.current) return;

    const map = L.map(mapElRef.current, {
      center: initialCenter,
      zoom: 14,
      doubleClickZoom: false,
      tapTolerance: 15,
    });

    const osmLayer = L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
      attribution: "&copy; OpenStreetMap contributors",
      maxZoom: 19,
    });

    const offlineGroup = L.layerGroup();
    offlineFallbackRef.current = offlineGroup;

    let tileErrors = 0;
    osmLayer.on("tileerror", () => {
      tileErrors += 1;
      if (tileErrors >= 3) {
        setTileNotice("OpenStreetMap tiles unavailable offline — coastal GeoJSON guide active.");
        if (mapRef.current && offlineFallbackRef.current && !mapRef.current.hasLayer(offlineFallbackRef.current)) {
          offlineFallbackRef.current.addTo(mapRef.current);
        }
      }
    });
    osmLayer.addTo(map);

    fetch("/pichavaram_offline_basemap.geojson")
      .then((r) => (r.ok ? r.json() : null))
      .then((geo) => {
        if (!geo || !offlineFallbackRef.current) return;
        L.geoJSON(geo, {
          interactive: false,
          style: (feat) => {
            const kind = feat?.properties?.kind;
            if (kind === "waterway") {
              return { color: "#94A3B8", weight: 1, fillColor: "#E0F2FE", fillOpacity: 0.45 };
            }
            if (kind === "coastline") {
              return { color: "#94A3B8", weight: 1.5, opacity: 0.8 };
            }
            return { color: "#CBD5E1", weight: 1, fillColor: "#F1F5F9", fillOpacity: 0.4 };
          },
        }).addTo(offlineFallbackRef.current);
      })
      .catch(() => {
        // Optional offline guide
      });

    const overlayGroup = L.layerGroup().addTo(map);
    overlayLayerRef.current = overlayGroup;

    map.on("click", (ev: L.LeafletMouseEvent) => {
      if (modeRef.current !== "draw") return;
      const newPt: LatLngTuple = [
        Number(ev.latlng.lat.toFixed(6)),
        Number(ev.latlng.lng.toFixed(6)),
      ];
      const next = [...pointsRef.current, newPt];
      const nextClosed = isClosedRef.current;
      setPoints(next);
      syncToParent(next, nextClosed);
    });

    map.on("dblclick", () => {
      if (modeRef.current === "draw" && pointsRef.current.length >= 3 && !isClosedRef.current) {
        setIsClosed(true);
        setInteractionMode("edit");
        syncToParent(pointsRef.current, true);
      }
    });

    mapRef.current = map;
    return () => {
      map.remove();
      mapRef.current = null;
      overlayLayerRef.current = null;
      livePolygonRef.current = null;
      offlineFallbackRef.current = null;
    };
  }, []); // eslint-disable-line react-hooks/exhaustive-deps

  // Re-render polygon, edges, draggable vertices, and midpoint handles whenever points/mode change
  useEffect(() => {
    const group = overlayLayerRef.current;
    if (!group) return;
    group.clearLayers();
    livePolygonRef.current = null;

    if (points.length >= 3) {
      livePolygonRef.current = L.polygon(points, {
        color: "#0F766E",
        weight: 2.5,
        fillColor: "#0F766E",
        fillOpacity: isClosed ? 0.22 : 0.12,
        dashArray: isClosed ? undefined : "5, 5",
        interactive: false,
      }).addTo(group);
    } else if (points.length === 2) {
      L.polyline(points, {
        color: "#0F766E",
        weight: 2.5,
        dashArray: "5, 5",
        interactive: false,
      }).addTo(group);
    }

    // Midpoint insertion handles when closed & editing
    if (isClosed && points.length >= 3 && interactionMode === "edit") {
      for (let i = 0; i < points.length; i += 1) {
        const [lat1, lng1] = points[i];
        const [lat2, lng2] = points[(i + 1) % points.length];
        const midLat = Number(((lat1 + lat2) / 2).toFixed(6));
        const midLng = Number(((lng1 + lng2) / 2).toFixed(6));

        const midIcon = L.divIcon({
          className: "tideproof-midpoint-handle",
          html: `<div style="width:12px;height:12px;border-radius:9999px;background:#FFFFFF;border:2px solid #0F766E;opacity:0.85;cursor:pointer;" title="Click to insert vertex"></div>`,
          iconSize: [12, 12],
          iconAnchor: [6, 6],
        });

        const midMarker = L.marker([midLat, midLng], { icon: midIcon, draggable: false });
        midMarker.on("click", (e) => {
          L.DomEvent.stopPropagation(e);
          const next = [...points];
          next.splice(i + 1, 0, [midLat, midLng]);
          setPoints(next);
          syncToParent(next, true);
        });
        midMarker.addTo(group);
      }
    }

    // Vertex markers (draggable for mouse & touch editing; first vertex closes polygon while drawing)
    points.forEach(([lat, lng], idx) => {
      const isFirstCloseTarget = !isClosed && idx === 0 && points.length >= 3;
      const isDeleteMode = interactionMode === "delete";
      const bg = isDeleteMode ? "#FFF1F2" : isFirstCloseTarget ? "#0F766E" : "#FFFFFF";
      const border = isDeleteMode ? "#9F1239" : "#0F766E";
      const textColor = isDeleteMode ? "#9F1239" : isFirstCloseTarget ? "#FFFFFF" : "#0F172A";

      const vertexIcon = L.divIcon({
        className: "tideproof-vertex-handle",
        html: `<div style="width:20px;height:20px;border-radius:9999px;background:${bg};border:2px solid ${border};color:${textColor};font-size:10px;font-weight:600;display:flex;align-items:center;justify-content:center;touch-action:none;cursor:${
          isDeleteMode ? "pointer" : "grab"
        };">${idx + 1}</div>`,
        iconSize: [20, 20],
        iconAnchor: [10, 10],
      });

      const marker = L.marker([lat, lng], {
        icon: vertexIcon,
        draggable: !isDeleteMode,
      });

      marker.on("click", (e) => {
        L.DomEvent.stopPropagation(e);
        if (interactionMode === "delete") {
          const next = points.filter((_, pIdx) => pIdx !== idx);
          const nextClosed = isClosed && next.length >= 3;
          setPoints(next);
          setIsClosed(nextClosed);
          if (next.length < 3) setInteractionMode("draw");
          syncToParent(next, nextClosed);
          return;
        }
        if (isFirstCloseTarget && interactionMode === "draw") {
          setIsClosed(true);
          setInteractionMode("edit");
          syncToParent(points, true);
        }
      });

      marker.on("drag", (e) => {
        const ll = (e.target as L.Marker).getLatLng();
        const updated: LatLngTuple[] = points.map((p, pIdx) =>
          pIdx === idx ? [Number(ll.lat.toFixed(6)), Number(ll.lng.toFixed(6))] : p
        );
        if (livePolygonRef.current) {
          livePolygonRef.current.setLatLngs(updated);
        }
        setLiveAreaSqM(computeGeodesicAreaSqMeters(updated));
      });

      marker.on("dragend", (e) => {
        const ll = (e.target as L.Marker).getLatLng();
        const next: LatLngTuple[] = points.map((p, pIdx) =>
          pIdx === idx ? [Number(ll.lat.toFixed(6)), Number(ll.lng.toFixed(6))] : p
        );
        setPoints(next);
        syncToParent(next, isClosed);
      });

      marker.addTo(group);
    });
  }, [points, isClosed, interactionMode, syncToParent]);

  const areaHectares = liveAreaSqM / 10000;

  const handleFinishPolygon = () => {
    if (points.length < 3) return;
    setIsClosed(true);
    setInteractionMode("edit");
    syncToParent(points, true);
  };

  const handleUndo = () => {
    if (points.length === 0) return;
    const next = points.slice(0, -1);
    const nextClosed = isClosed && next.length >= 3;
    setPoints(next);
    setIsClosed(nextClosed);
    if (!nextClosed) setInteractionMode("draw");
    syncToParent(next, nextClosed);
  };

  const handleClear = () => {
    setPoints([]);
    setIsClosed(false);
    setInteractionMode("draw");
    syncToParent([], false);
  };

  const handleDeletePoint = (idx: number) => {
    const next = points.filter((_, pIdx) => pIdx !== idx);
    const nextClosed = isClosed && next.length >= 3;
    setPoints(next);
    setIsClosed(nextClosed);
    if (!nextClosed) setInteractionMode("draw");
    syncToParent(next, nextClosed);
  };

  return (
    <div className="space-y-3">
      {/* Toolbar */}
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-1.5">
          <button
            type="button"
            onClick={() => setInteractionMode("draw")}
            className={`inline-flex items-center gap-1 px-2.5 py-1 rounded text-xs font-medium border cursor-pointer ${
              interactionMode === "draw"
                ? "bg-[#F0FDFA] border-[#0F766E] text-[#0F766E]"
                : "bg-white border-[#CBD5E1] text-[#475569] hover:bg-[#F1F5F9]"
            }`}
          >
            <Plus className="w-3.5 h-3.5" />
            <span>{isClosed ? "Add Points" : "Draw Polygon"}</span>
          </button>

          {!isClosed && (
            <button
              type="button"
              disabled={points.length < 3}
              onClick={handleFinishPolygon}
              className="inline-flex items-center gap-1 px-2.5 py-1 rounded text-xs font-medium bg-[#0F766E] hover:bg-[#115E59] text-white cursor-pointer disabled:opacity-45 disabled:cursor-not-allowed"
            >
              <Check className="w-3.5 h-3.5" />
              <span>Finish Polygon</span>
            </button>
          )}

          {points.length > 0 && (
            <>
              <button
                type="button"
                onClick={() => setInteractionMode("edit")}
                className={`inline-flex items-center gap-1 px-2.5 py-1 rounded text-xs font-medium border cursor-pointer ${
                  interactionMode === "edit"
                    ? "bg-[#F0FDFA] border-[#0F766E] text-[#0F766E]"
                    : "bg-white border-[#CBD5E1] text-[#475569] hover:bg-[#F1F5F9]"
                }`}
              >
                <MousePointerClick className="w-3.5 h-3.5" />
                <span>Edit Boundary</span>
              </button>

              <button
                type="button"
                onClick={() =>
                  setInteractionMode((m) => (m === "delete" ? "edit" : "delete"))
                }
                className={`inline-flex items-center gap-1 px-2.5 py-1 rounded text-xs font-medium border cursor-pointer ${
                  interactionMode === "delete"
                    ? "bg-[#FFF1F2] border-[#FECDD3] text-[#9F1239]"
                    : "bg-white border-[#CBD5E1] text-[#475569] hover:bg-[#F1F5F9]"
                }`}
              >
                <Trash2 className="w-3.5 h-3.5" />
                <span>Delete Point</span>
              </button>

              <button
                type="button"
                onClick={handleUndo}
                className="inline-flex items-center gap-1 px-2.5 py-1 rounded text-xs font-medium border border-[#CBD5E1] bg-white text-[#475569] hover:bg-[#F1F5F9] cursor-pointer"
              >
                <Undo2 className="w-3.5 h-3.5" />
                <span>Undo</span>
              </button>

              <button
                type="button"
                onClick={handleClear}
                className="inline-flex items-center gap-1 px-2.5 py-1 rounded text-xs font-medium border border-[#CBD5E1] bg-white text-[#9F1239] hover:bg-[#FFF1F2] cursor-pointer"
              >
                <Eraser className="w-3.5 h-3.5" />
                <span>Clear</span>
              </button>
            </>
          )}
        </div>

        <span className="text-[11px] text-[#64748B]">
          {interactionMode === "draw"
            ? points.length < 3
              ? "Click or tap on the map to place polygon vertices (min 3)"
              : "Click to add more vertices, or click point #1 / Finish Polygon"
            : interactionMode === "delete"
            ? "Click any numbered vertex to remove it"
            : "Drag numbered vertices to move; click small edge handles to add points"}
        </span>
      </div>

      {/* Leaflet OpenStreetMap Canvas (keep ref element className static so Leaflet classes are never overwritten) */}
      <div
        className={`w-full h-72 rounded-md border border-[#CBD5E1] bg-[#F1F5F9] overflow-hidden relative z-0 ${
          interactionMode === "draw" ? "[&_.leaflet-container]:!cursor-crosshair" : ""
        }`}
      >
        <div ref={mapElRef} className="w-full h-full" />
      </div>

      {tileNotice && (
        <p className="text-[11px] text-[#92400E] bg-[#FFFBEB] border border-[#FDE68A] rounded px-2.5 py-1">
          {tileNotice}
        </p>
      )}

      {/* Live Area & Boundary Coordinate Readout */}
      <div className="grid grid-cols-1 sm:grid-cols-3 gap-2 text-xs">
        <div className="p-2.5 rounded bg-white border border-[#E2E8F0]">
          <span className="text-[11px] text-[#64748B] block">Enclosed Area (ha)</span>
          <span className="font-semibold text-[#0F172A] tabular-nums">
            {areaHectares.toFixed(4)} ha
          </span>
        </div>
        <div className="p-2.5 rounded bg-white border border-[#E2E8F0]">
          <span className="text-[11px] text-[#64748B] block">Enclosed Area (m²)</span>
          <span className="font-semibold text-[#0F172A] tabular-nums">
            {Math.round(liveAreaSqM).toLocaleString()} m²
          </span>
        </div>
        <div className="p-2.5 rounded bg-white border border-[#E2E8F0]">
          <span className="text-[11px] text-[#64748B] block">Boundary Status</span>
          <span className="font-semibold text-[#0F766E] tabular-nums">
            {points.length === 0
              ? "No points selected"
              : isClosed && points.length >= 3
              ? `Closed GeoJSON (${points.length} vertices)`
              : `Drawing (${points.length} ${points.length === 1 ? "point" : "points"})`}
          </span>
        </div>
      </div>

      {points.length > 0 && (
        <div className="max-h-32 overflow-y-auto rounded border border-[#E2E8F0] bg-white divide-y divide-[#E2E8F0] text-[11px]">
          {points.map(([lat, lng], idx) => (
            <div
              key={`${idx}-${lat}-${lng}`}
              className="px-2.5 py-1.5 flex items-center justify-between gap-2"
            >
              <span className="font-mono-code text-[#0F172A] tabular-nums">
                #{idx + 1}: {lat.toFixed(6)}°N, {lng.toFixed(6)}°E
              </span>
              <button
                type="button"
                onClick={() => handleDeletePoint(idx)}
                aria-label={`Delete boundary point ${idx + 1}`}
                className="text-[#9F1239] hover:underline cursor-pointer text-[11px]"
              >
                Remove
              </button>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
