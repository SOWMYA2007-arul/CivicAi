import { CircleMarker, MapContainer, Popup, TileLayer } from "react-leaflet";
import type { ReactNode } from "react";

export interface MapPoint {
  lat: number;
  lng: number;
  color?: string;
  radius?: number;
  popup?: ReactNode;
}

// OpenStreetMap tiles: free, no API key. Respect the OSM tile usage policy for production use.
export default function MapView({ points, center, zoom = 12, height = 360 }: { points: MapPoint[]; center?: [number, number]; zoom?: number; height?: number }) {
  const c: [number, number] = center ?? (points.length ? [points[0].lat, points[0].lng] : [13.05, 80.23]);
  return (
    <MapContainer center={c} zoom={zoom} style={{ height }} scrollWheelZoom>
      <TileLayer attribution='&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors' url="https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png" />
      {points.map((p, i) => (
        <CircleMarker
          key={i}
          center={[p.lat, p.lng]}
          radius={p.radius ?? 7}
          pathOptions={{ color: p.color ?? "#0f766e", fillColor: p.color ?? "#0f766e", fillOpacity: 0.55, weight: 1 }}
        >
          {p.popup && <Popup>{p.popup}</Popup>}
        </CircleMarker>
      ))}
    </MapContainer>
  );
}
