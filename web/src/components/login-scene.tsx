"use client";

import { Canvas, useFrame } from "@react-three/fiber";
import { Float, Line, Stars } from "@react-three/drei";
import { Bloom, EffectComposer } from "@react-three/postprocessing";
import { useMemo, useRef } from "react";
import * as THREE from "three";

const CITIES: [number, number][] = [
  [40.7, -74.0],
  [51.5, -0.1],
  [25.2, 55.3],
  [1.3, 103.8],
  [-33.9, 151.2],
  [35.7, 139.7],
  [37.8, -122.4],
  [19.1, 72.9],
];

function latLon(lat: number, lon: number, radius: number) {
  const phi = ((90 - lat) * Math.PI) / 180;
  const theta = ((lon + 180) * Math.PI) / 180;
  return new THREE.Vector3(
    -radius * Math.sin(phi) * Math.cos(theta),
    radius * Math.cos(phi),
    radius * Math.sin(phi) * Math.sin(theta),
  );
}

function Arc({ from, to }: { from: THREE.Vector3; to: THREE.Vector3 }) {
  const curve = useMemo(() => {
    const mid = from.clone().add(to).multiplyScalar(0.5).normalize().multiplyScalar(2.15);
    return new THREE.QuadraticBezierCurve3(from, mid, to);
  }, [from, to]);
  const points = useMemo(() => curve.getPoints(32), [curve]);
  return <Line points={points} color="#f9a8d4" transparent opacity={0.9} lineWidth={1.5} />;
}

function Globe() {
  const group = useRef<THREE.Group>(null);
  const cities = useMemo(() => CITIES.map(([lat, lon]) => latLon(lat, lon, 1.42)), []);
  useFrame((state) => {
    if (!group.current) return;
    group.current.rotation.y = state.clock.elapsedTime * 0.08 + state.pointer.x * 0.25;
    group.current.rotation.x = state.pointer.y * 0.12;
  });
  return (
    <group ref={group}>
      <mesh>
        <sphereGeometry args={[1.35, 64, 64]} />
        <meshStandardMaterial color="#4c1d95" roughness={0.28} metalness={0.4} emissive="#7c3aed" emissiveIntensity={0.45} />
      </mesh>
      <mesh>
        <sphereGeometry args={[1.38, 32, 32]} />
        <meshBasicMaterial color="#fb7185" wireframe transparent opacity={0.22} />
      </mesh>
      {cities.map((position, index) => (
        <mesh key={index} position={position}>
          <sphereGeometry args={[0.035, 12, 12]} />
          <meshStandardMaterial color={index % 2 ? "#fb923c" : "#22d3ee"} emissive={index % 2 ? "#f97316" : "#06b6d4"} emissiveIntensity={2} />
        </mesh>
      ))}
      {cities.slice(0, 5).map((from, index) => (
        <Arc key={`arc-${index}`} from={from} to={cities[(index + 3) % cities.length]} />
      ))}
    </group>
  );
}

export default function LoginScene() {
  return (
    <Canvas camera={{ position: [0, 0.2, 4.4], fov: 42 }} dpr={[1, 1.5]} gl={{ antialias: true, alpha: true }}>
      <ambientLight intensity={0.45} />
      <pointLight position={[4, 3, 5]} intensity={18} color="#f9a8d4" />
      <pointLight position={[-4, -2, 2]} intensity={10} color="#38bdf8" />
      <Stars radius={50} depth={24} count={1200} factor={2.4} fade />
      <Float speed={1.1} rotationIntensity={0.15} floatIntensity={0.35}>
        <Globe />
      </Float>
      <EffectComposer>
        <Bloom intensity={0.85} luminanceThreshold={0.15} luminanceSmoothing={0.4} mipmapBlur />
      </EffectComposer>
    </Canvas>
  );
}
