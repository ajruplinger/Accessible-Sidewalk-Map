/**
 * The bridge between React and the ArcGIS map. This is the only file that imports ArcGIS.
 *
 * React describes what the screen should look like, while ArcGIS is a set of long-lived objects you
 * change by calling methods. So one effect creates the map once, and one small effect per kind of
 * data updates it when that data's prop changes.
 */
import { useEffect, useRef, useState } from "react";
import ArcGisMap from "@arcgis/core/Map";
import ArcGisMapView from "@arcgis/core/views/MapView";
import Graphic from "@arcgis/core/Graphic";
import Point from "@arcgis/core/geometry/Point";
import Polyline from "@arcgis/core/geometry/Polyline";
import { webMercatorToGeographic } from "@arcgis/core/geometry/support/webMercatorUtils";
import GeoJSONLayer from "@arcgis/core/layers/GeoJSONLayer";
import GraphicsLayer from "@arcgis/core/layers/GraphicsLayer";
import * as reactiveUtils from "@arcgis/core/core/reactiveUtils";
import "@arcgis/core/assets/esri/themes/light/main.css";
import type { NetworkCollection, RouteFeature } from "../api/types";
import { type Bbox, type Endpoint, STATUS_ORDER, STATUS_STYLES, STUDY_AREA, toLayerGeoJson } from "./mapData";

const NETWORK_LAYER_ID = "network";
const WGS84 = { wkid: 4326 }; // Plain longitude/latitude, the system the API uses.

interface MapViewProps {
  start: Endpoint | null;
  end: Endpoint | null;
  route: RouteFeature | null;
  network: NetworkCollection | null;
  onMapClick: (lat: number, lon: number) => void;
  onViewChange: (bbox: Bbox) => void;
}

/** The ArcGIS objects that later effects need to reach. */
interface MapHandles {
  map: ArcGisMap;
  view: ArcGisMapView;
  routeLayer: GraphicsLayer;
  markerLayer: GraphicsLayer;
}

/** Draw an end of the route as a dark circle with a letter, matching the labels in the panel. */
function markerGraphics(endpoint: Endpoint, letter: string): Graphic[] {
  const geometry = new Point({ longitude: endpoint.lon, latitude: endpoint.lat, spatialReference: WGS84 });
  return [
    new Graphic({
      geometry,
      symbol: { type: "simple-marker", style: "circle", size: 24, color: "#14324f", outline: { color: "white", width: 2 } },
    }),
    new Graphic({
      geometry,
      symbol: { type: "text", text: letter, color: "white", verticalAlignment: "middle", font: { size: 12, weight: "bold" } },
    }),
  ];
}

/** Build the colored network layer from data that was already downloaded by the API client. */
function createNetworkLayer(url: string): GeoJSONLayer {
  return new GeoJSONLayer({
    id: NETWORK_LAYER_ID,
    title: "Sidewalk network",
    url,
    // Stated explicitly because ArcGIS cannot work them out from an empty collection.
    geometryType: "polyline",
    fields: ["status", "statusLabel", "highway", "footway", "surface", "notes"].map((name) => ({ name, type: "string" as const })),
    outFields: ["*"],
    renderer: {
      type: "unique-value",
      field: "status",
      uniqueValueInfos: STATUS_ORDER.map((status) => ({
        value: status,
        label: STATUS_STYLES[status].label,
        symbol: { type: "simple-line", color: STATUS_STYLES[status].color, style: STATUS_STYLES[status].pattern, width: 3 },
      })),
    },
    popupTemplate: {
      title: "Status: {statusLabel}",
      content: [
        {
          type: "fields",
          fieldInfos: [
            { fieldName: "notes", label: "Notes" },
            { fieldName: "highway", label: "Path type" },
            { fieldName: "footway", label: "Footway type" },
            { fieldName: "surface", label: "Surface" },
          ],
        },
      ],
    },
  });
}

/** Show the map, the chosen points, the route and, when asked for, the accessibility network. */
export default function MapView({ start, end, route, network, onMapClick, onViewChange }: MapViewProps) {
  const containerRef = useRef<HTMLDivElement>(null);
  const handlesRef = useRef<MapHandles | null>(null);
  const [failed, setFailed] = useState(false);

  // ArcGIS listeners are attached once, but the callback props can change on any render. Reading
  // them through a ref means the listeners always call the latest version.
  const callbacksRef = useRef({ onMapClick, onViewChange });
  useEffect(() => {
    callbacksRef.current = { onMapClick, onViewChange };
  }, [onMapClick, onViewChange]);

  // Create the map once, and destroy it when the component goes away.
  useEffect(() => {
    const routeLayer = new GraphicsLayer({ title: "Route" });
    const markerLayer = new GraphicsLayer({ title: "Start and end" });
    const map = new ArcGisMap({ basemap: "osm", layers: [routeLayer, markerLayer] });
    const [minLon, minLat, maxLon, maxLat] = STUDY_AREA;
    const view = new ArcGisMapView({
      container: containerRef.current,
      map,
      center: [(minLon + maxLon) / 2, (minLat + maxLat) / 2],
      zoom: 15,
      constraints: { rotationEnabled: false },
      popupEnabled: false, // The click handler below decides when a popup opens.
    });
    handlesRef.current = { map, view, routeLayer, markerLayer };

    let active = true;
    view.when(undefined, () => {
      if (active) setFailed(true);
    });

    const clickHandle = view.on("click", async (event) => {
      const networkLayer = map.findLayerById(NETWORK_LAYER_ID);
      if (networkLayer) {
        const { results } = await view.hitTest(event, { include: [networkLayer] });
        if (!active) return;
        const hit = results.find((result) => result.type === "graphic");
        if (hit) {
          void view.openPopup({ features: [hit.graphic], location: event.mapPoint });
          return;
        }
      }
      const { latitude, longitude } = event.mapPoint;
      if (latitude != null && longitude != null) callbacksRef.current.onMapClick(latitude, longitude);
    });

    // "stationary" becomes true when a pan or zoom ends, which avoids a request per animation frame.
    const extentHandle = reactiveUtils.when(
      () => view.ready && view.stationary && view.extent,
      () => {
        // The map works in Web Mercator meters; the API wants degrees.
        const degrees = webMercatorToGeographic(view.extent) as __esri.Extent;
        callbacksRef.current.onViewChange([degrees.xmin, degrees.ymin, degrees.xmax, degrees.ymax]);
      },
      { initial: true },
    );

    return () => {
      active = false;
      clickHandle.remove();
      extentHandle.remove();
      handlesRef.current = null;
      view.destroy(); // Also destroys the map and its layers.
    };
  }, []);

  useEffect(() => {
    const markerLayer = handlesRef.current?.markerLayer;
    markerLayer?.removeAll();
    if (start) markerLayer?.addMany(markerGraphics(start, "A"));
    if (end) markerLayer?.addMany(markerGraphics(end, "B"));
  }, [start, end]);

  useEffect(() => {
    const handles = handlesRef.current;
    if (!handles) return;
    const { view, routeLayer } = handles;
    routeLayer.removeAll();
    // When start and end are the same spot, the API returns one coordinate: nothing to draw.
    if (!route || route.geometry.coordinates.length < 2) return;
    const line = new Polyline({ paths: [route.geometry.coordinates], spatialReference: WGS84 });
    // A wide white line underneath keeps the route visible on top of the colored network.
    routeLayer.addMany([
      new Graphic({ geometry: line, symbol: { type: "simple-line", color: "white", width: 10, cap: "round", join: "round" } }),
      new Graphic({ geometry: line, symbol: { type: "simple-line", color: "#1457c8", width: 6, cap: "round", join: "round" } }),
    ]);
    const animate = !window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    view
      .when(() => view.goTo(line.extent?.clone().expand(1.4), { animate }))
      .catch(() => {
        // goTo rejects when the user moves the map mid-animation or it closes. Neither is a problem.
      });
  }, [route]);

  useEffect(() => {
    const handles = handlesRef.current;
    if (!handles) return;
    const { map, view } = handles;
    if (!network) {
      // Hidden, or waiting for a new profile's statuses: an open popup would show outdated details.
      view.closePopup();
      return;
    }
    // GeoJSONLayer only reads from a URL. A blob URL points at data already in the browser's
    // memory, so src/api/client.ts stays the only code that talks to our API.
    const blob = new Blob([JSON.stringify(toLayerGeoJson(network))], { type: "application/json" });
    const url = URL.createObjectURL(blob);
    const layer = createNetworkLayer(url);
    map.add(layer, 0); // Position 0 is the bottom, under the route and markers.
    return () => {
      map.remove(layer);
      layer.destroy();
      URL.revokeObjectURL(url);
    };
  }, [network]);

  return (
    <div className="map-view">
      <div ref={containerRef} className="map-canvas" role="region" aria-label="Map of UW–Madison and downtown" />
      {failed && (
        <p className="map-message error" role="alert">
          The map could not be displayed. You can still plan a route with the search boxes.
        </p>
      )}
    </div>
  );
}
